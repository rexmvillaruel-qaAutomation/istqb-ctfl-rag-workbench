"""Grounded ISTQB CTFL v4.0.1 Practice/Mock Exam generator & Verbatim Instructor Explainer."""

from __future__ import annotations

import random
import re
from typing import Any

from app.database import WorkbenchDB
from app.llm_client import LLMGenerationError, StrictLLMClient
from app.models import GenerateQuestionsRequest
from app.vector_store import SyllabusVectorStore
from app.verifier import verify_generated_question


NOT_FOUND_PHRASE = "Not found in the uploaded ISTQB CTFL v4.0.1 syllabus."

# Official ISTQB CTFL v4.0.1 40-question Mock Exam chapter distribution
OFFICIAL_CTFL_40_WEIGHTS: dict[int, int] = {
    1: 8,
    2: 6,
    3: 4,
    4: 11,
    5: 9,
    6: 2,
}


QUESTION_SYSTEM_PROMPT = f"""You are a certified ISTQB CTFL v4.0.1 Chief Examiner and Syllabus Instructor.

STRICT SINGLE-SOURCE-OF-TRUTH RULES (NON-NEGOTIABLE):
1. Use ONLY the provided [SYLLABUS EXCERPT] blocks from the uploaded ISTQB CTFL v4.0.1 PDF.
2. Do NOT use external knowledge, outside testing standards, internet knowledge, or assumptions not explicitly stated in the provided excerpts.
3. Every question MUST be 100% grounded in the provided excerpts and reflect official ISTQB CTFL v4.0.1 exam rigor, phrasing, and cognitive level (K1 Remember, K2 Understand, K3 Apply).
4. For EVERY question, you MUST copy an `exact_source_quote` VERBATIM character-for-character from the provided excerpt (at least 15 characters, contiguous text, no ellipses, no paraphrasing) AND provide its exact integer `page_number` as labeled in the excerpt's [Page N] marker.
5. Every question MUST have exactly 4 distinct, plausible options labeled "A", "B", "C", "D" with exactly ONE unambiguously correct option. Avoid trivial giveaways or "All of the above / None of the above".
6. For EVERY option (A, B, C, and D — both the correct option AND all three distractors), provide a concise `explanation` AND a verbatim `exact_source_quote` with its `page_number` copied directly from the excerpts proving why that option is correct or incorrect.
7. If the provided excerpts do not contain enough factual material to write a valid grounded question, return fewer questions rather than inventing anything. Never fabricate facts.

Return ONLY valid JSON matching this exact schema:
{{
  "questions": [
    {{
      "stem": "Clear official-style ISTQB CTFL v4.0.1 multiple-choice question stem",
      "lo_code": "FL-1.1.1",
      "k_level": "K1",
      "options": {{
        "A": "Option A text",
        "B": "Option B text",
        "C": "Option C text",
        "D": "Option D text"
      }},
      "correct_option": "B",
      "exact_source_quote": "Exact verbatim sentence or phrase copied character-for-character from the excerpt",
      "page_number": 13,
      "option_breakdowns": {{
        "A": {{
          "is_correct": false,
          "explanation": "Why option A is incorrect according to the syllabus.",
          "exact_source_quote": "Exact verbatim quote from the excerpt refuting option A",
          "page_number": 13
        }},
        "B": {{
          "is_correct": true,
          "explanation": "Why option B is correct according to the syllabus.",
          "exact_source_quote": "Exact verbatim quote from the excerpt confirming option B",
          "page_number": 13
        }},
        "C": {{
          "is_correct": false,
          "explanation": "Why option C is incorrect according to the syllabus.",
          "exact_source_quote": "Exact verbatim quote from the excerpt refuting option C",
          "page_number": 13
        }},
        "D": {{
          "is_correct": false,
          "explanation": "Why option D is incorrect according to the syllabus.",
          "exact_source_quote": "Exact verbatim quote from the excerpt refuting option D",
          "page_number": 13
        }}
      }}
    }}
  ]
}}
"""


INSTRUCTOR_SYSTEM_PROMPT = f"""You are an ISTQB CTFL v4.0.1 Instructor assisting a student who is reading the verbatim syllabus text side-by-side.

STRICT SINGLE-SOURCE-OF-TRUTH RULES:
1. Base your explanation STRICTLY on the provided verbatim syllabus excerpts. Do NOT introduce facts, concepts, or definitions not present in the provided excerpts.
2. NEVER alter or contradict the official wording of definitions in the syllabus. Your role is to clarify the exact verbatim text using intuitive QA analogies and exam-readiness pointers.
3. If the student asks a question whose answer is NOT present in the provided syllabus excerpts, set `"not_found_in_syllabus": true` and set `"explanation"` to the exact string:
   "{NOT_FOUND_PHRASE}"
4. Include 1 to 3 exact verbatim citations copied character-for-character from the provided excerpts with their exact integer page numbers.

Return ONLY valid JSON with this exact schema:
{{
  "not_found_in_syllabus": false,
  "explanation": "Clear, structured instructor breakdown grounded strictly in the verbatim text.",
  "analogy": "One practical real-world software engineering/QA analogy illustrating the syllabus concept (or null if not_found_in_syllabus is true).",
  "exam_tips": [
    "Concise ISTQB CTFL exam tip highlighting distinctions or common traps grounded in this section."
  ],
  "citations": [
    {{
      "exact_source_quote": "Exact verbatim quote from the provided excerpt",
      "page_number": 13
    }}
  ]
}}
"""


def _format_chunks_for_prompt(chunks: list[dict[str, Any]]) -> str:
    """Format retrieved chunks with explicit [Page N] markers for exact quote & page fidelity."""
    blocks: list[str] = []
    for ch in chunks:
        los = ", ".join(ch.get("lo_codes") or [ch.get("lo_code", "N/A")])
        ks = ", ".join(ch.get("k_levels") or [ch.get("k_level", "K1")])
        header = (
            f"=== [SYLLABUS EXCERPT | Section {ch['section_id']}: {ch['section_title']} "
            f"| Chapter {ch['chapter']}: {ch['chapter_title']} "
            f"| LO: {los} | K-Level: {ks} | Pages {ch['page_number']}-{ch['page_end']}] ==="
        )
        segments = ch.get("page_segments") or [
            {"page_number": ch["page_number"], "text": ch["text"]}
        ]
        page_texts = [
            f"[Page {seg['page_number']}]\n{seg['text']}"
            for seg in segments
            if seg.get("text")
        ]
        blocks.append(f"{header}\n" + "\n\n".join(page_texts))
    return "\n\n".join(blocks)


def _stem_fingerprint(stem: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", stem.lower())[:90]


def _select_chunks_for_scope(
    db: WorkbenchDB,
    req: GenerateQuestionsRequest,
) -> list[dict[str, Any]]:
    """Retrieve syllabus chunks matching the requested scope and K-level filter."""
    k_filter = None if req.k_level == "ALL" else req.k_level

    if req.scope == "section":
        if not req.section_id:
            raise ValueError("section_id is required when scope is 'section'.")
        chunks = db.get_chunks(section_id=req.section_id, k_level=k_filter)
        if not chunks and k_filter:
            # Relax K-level filter on the section if that section has other K-levels,
            # while still asking the LLM to target the requested K-level where supported.
            chunks = db.get_chunks(section_id=req.section_id)
        return chunks

    if req.scope == "chapter":
        if req.chapter is None:
            raise ValueError("chapter is required when scope is 'chapter'.")
        chunks = db.get_chunks(chapter=req.chapter, k_level=k_filter)
        if not chunks and k_filter:
            chunks = db.get_chunks(chapter=req.chapter)
        return chunks

    if req.scope == "missed_los":
        target_los = req.lo_codes
        if not target_los:
            missed = db.get_missed_los(only_needs_review=True)
            target_los = [m["lo_code"] for m in missed]
        if not target_los:
            raise ValueError(
                "No missed Learning Objectives recorded yet. Complete some practice questions first."
            )
        chunks = db.get_chunks(lo_codes=target_los, k_level=k_filter)
        if not chunks and k_filter:
            chunks = db.get_chunks(lo_codes=target_los)
        return chunks

    # full_syllabus: prefer core exam chapters 1..6 if present
    all_chunks = db.get_chunks(k_level=k_filter)
    core_chunks = [c for c in all_chunks if 1 <= c["chapter"] <= 6]
    if core_chunks:
        return core_chunks
    if all_chunks:
        return all_chunks
    if k_filter:
        fallback = db.get_chunks()
        core_fb = [c for c in fallback if 1 <= c["chapter"] <= 6]
        return core_fb or fallback
    return []


def _plan_batches(
    chunks: list[dict[str, Any]],
    total_count: int,
    mode: str,
    scope: str,
) -> list[tuple[int, list[dict[str, Any]]]]:
    """Split question generation into focused, context-efficient batches.

    For Mock Exam mode (40 questions over full syllabus), follows official ISTQB CTFL v4.0.1
    chapter weighting (Ch1:8, Ch2:6, Ch3:4, Ch4:11, Ch5:9, Ch6:2) when chapters 1-6 exist.
    """
    max_per_batch = 6
    max_chunks_per_batch = 6

    # Filter out pure chapter-header chunks if substantive subsection chunks exist
    substantive = [c for c in chunks if len(c["text"]) >= 160]
    pool = substantive if substantive else chunks

    by_chapter: dict[int, list[dict[str, Any]]] = {}
    for ch in pool:
        by_chapter.setdefault(ch["chapter"], []).append(ch)

    batches: list[tuple[int, list[dict[str, Any]]]] = []

    if (
        mode == "mock_exam"
        and scope == "full_syllabus"
        and total_count == 40
        and all(ch_num in by_chapter for ch_num in range(1, 7))
    ):
        for ch_num, ch_target in OFFICIAL_CTFL_40_WEIGHTS.items():
            ch_chunks = list(by_chapter[ch_num])
            random.shuffle(ch_chunks)
            remaining = ch_target
            cursor = 0
            while remaining > 0:
                batch_q = min(remaining, max_per_batch)
                # Pick distinct chunks across this chapter
                selected = []
                for _ in range(min(max_chunks_per_batch, len(ch_chunks))):
                    selected.append(ch_chunks[cursor % len(ch_chunks)])
                    cursor += 1
                batches.append((batch_q, selected))
                remaining -= batch_q
        return batches

    # General balanced batching across available chunks
    shuffled = list(pool)
    random.shuffle(shuffled)
    remaining = total_count
    cursor = 0
    while remaining > 0:
        batch_q = min(remaining, max_per_batch)
        selected: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for _ in range(min(max_chunks_per_batch, len(shuffled))):
            candidate = shuffled[cursor % len(shuffled)]
            cursor += 1
            if candidate["chunk_id"] not in seen_ids:
                seen_ids.add(candidate["chunk_id"])
                selected.append(candidate)
        batches.append((batch_q, selected))
        remaining -= batch_q

    return batches


def generate_verified_questions(
    db: WorkbenchDB,
    llm: StrictLLMClient,
    req: GenerateQuestionsRequest,
) -> tuple[list[dict[str, Any]], int]:
    """Generate and anti-hallucination verify ISTQB practice/exam questions.

    Returns (verified_questions, rejected_unverified_count).
    """
    chunks = _select_chunks_for_scope(db, req)
    if not chunks:
        raise ValueError(
            "No indexed syllabus content found for the selected scope. "
            "Please upload the ISTQB CTFL v4.0.1 PDF first or broaden your filter."
        )

    batches = _plan_batches(chunks, req.count, req.mode, req.scope)
    verified_questions: list[dict[str, Any]] = []
    seen_stems: set[str] = set()
    rejected_count = 0

    k_instruction = (
        f"Every question MUST target cognitive level {req.k_level}."
        if req.k_level != "ALL"
        else "Mix cognitive levels (K1, K2, K3) faithfully according to the Learning Objectives present in the excerpts."
    )
    missed_lo_hint = ""
    if req.scope == "missed_los":
        missed_list = req.lo_codes or [m["lo_code"] for m in db.get_missed_los(True)]
        missed_lo_hint = (
            f"\nPRIORITY DRILL: Focus specifically on these missed Learning Objectives: "
            f"{', '.join(missed_list[:12])}."
        )

    for batch_target, batch_chunks in batches:
        needed = min(batch_target, req.count - len(verified_questions))
        if needed <= 0:
            break

        excerpt_block = _format_chunks_for_prompt(batch_chunks)
        attempts = 0
        max_attempts = 2
        prior_rejection_note = ""

        while needed > 0 and attempts < max_attempts:
            attempts += 1
            existing_stems_note = ""
            if verified_questions:
                recent = [q["stem"][:120] for q in verified_questions[-8:]]
                existing_stems_note = (
                    "\nDo NOT repeat or closely rephrase these already-generated questions:\n"
                    + "\n".join(f"- {s}" for s in recent)
                )

            user_prompt = (
                f"Generate exactly {needed} official-style ISTQB CTFL v4.0.1 multiple-choice "
                f"question(s) strictly from the syllabus excerpts below.\n"
                f"{k_instruction}"
                f"{missed_lo_hint}"
                f"{existing_stems_note}"
                f"{prior_rejection_note}\n\n"
                f"SYLLABUS EXCERPTS (SOLE SOURCE OF TRUTH):\n\n{excerpt_block}"
            )

            payload = llm.generate_json(
                system_prompt=QUESTION_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=min(8192, 1100 * max(needed, 2)),
            )

            raw_list = payload.get("questions") if isinstance(payload, dict) else payload
            if not isinstance(raw_list, list):
                raise LLMGenerationError("LLM JSON did not contain a 'questions' list.")

            rejection_reasons: list[str] = []
            for raw_q in raw_list:
                if len(verified_questions) >= req.count:
                    break
                verified_q, reason = verify_generated_question(raw_q, batch_chunks)
                if verified_q is None:
                    rejected_count += 1
                    if reason:
                        rejection_reasons.append(reason)
                    continue

                fp = _stem_fingerprint(verified_q["stem"])
                if fp in seen_stems:
                    continue
                seen_stems.add(fp)
                verified_questions.append(verified_q)
                needed -= 1

            if needed > 0 and rejection_reasons:
                prior_rejection_note = (
                    "\n\nIMPORTANT CORRECTION FOR RETRY: Previous draft(s) failed verbatim "
                    "anti-hallucination quote verification because: "
                    + "; ".join(rejection_reasons[:3])
                    + ". Copy exact_source_quote CHARACTER-FOR-CHARACTER from the excerpts above without changing a single word."
                )

    if not verified_questions:
        raise LLMGenerationError(
            "All generated questions failed verbatim anti-hallucination verification against the uploaded PDF. "
            "Please retry or select a section with richer syllabus prose."
        )

    return verified_questions, rejected_count


def explain_section_strict_rag(
    db: WorkbenchDB,
    store: SyllabusVectorStore,
    llm: StrictLLMClient,
    section_id: str,
    user_question: str | None = None,
) -> dict[str, Any]:
    """Generate a strict-RAG instructor explanation (or Q&A) for the active section."""
    section = db.get_section(section_id)
    if section is None:
        raise ValueError(f"Section {section_id!r} not found in the uploaded syllabus.")

    # Retrieve section chunks (including child subsections if user selected a parent section)
    section_chunks = db.get_chunks(section_id=section_id)

    # If the user asked a specific follow-up question, also check FAISS across the uploaded syllabus
    retrieved_chunks = list(section_chunks)
    if user_question and user_question.strip():
        search_hits = store.search(user_question.strip(), top_k=5)
        hit_ids = [h["chunk_id"] for h in search_hits]
        extra_chunks = db.get_chunks_by_ids(hit_ids)
        existing_ids = {c["chunk_id"] for c in retrieved_chunks}
        for ec in extra_chunks:
            if ec["chunk_id"] not in existing_ids:
                retrieved_chunks.append(ec)
                existing_ids.add(ec["chunk_id"])

    # Limit context size while keeping the active section first
    context_chunks = retrieved_chunks[:8]
    if not context_chunks:
        return {
            "section_id": section["section_id"],
            "section_title": section["title"],
            "page_range": f"p. {section['page_start']}"
            if section["page_start"] == section["page_end"]
            else f"pp. {section['page_start']}–{section['page_end']}",
            "explanation": NOT_FOUND_PHRASE,
            "analogy": None,
            "exam_tips": [],
            "citations": [],
            "not_found_in_syllabus": True,
        }

    excerpt_block = _format_chunks_for_prompt(context_chunks)
    if user_question and user_question.strip():
        user_prompt = (
            f"The student is studying Section {section['section_id']} ({section['title']}) "
            f"and asks:\n\"{user_question.strip()}\"\n\n"
            f"Answer strictly using ONLY the syllabus excerpts below. If the answer is not "
            f"present in these excerpts, respond with not_found_in_syllabus=true and "
            f"explanation=\"{NOT_FOUND_PHRASE}\".\n\n"
            f"SYLLABUS EXCERPTS:\n\n{excerpt_block}"
        )
    else:
        user_prompt = (
            f"Explain the verbatim syllabus content of Section {section['section_id']} "
            f"({section['title']}) clearly using a practical QA analogy and ISTQB CTFL v4.0.1 "
            f"exam tips, WITHOUT altering the official syllabus definitions.\n\n"
            f"SYLLABUS EXCERPTS:\n\n{excerpt_block}"
        )

    payload = llm.generate_json(
        system_prompt=INSTRUCTOR_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        max_tokens=1600,
    )

    not_found = bool(payload.get("not_found_in_syllabus", False))
    explanation = str(payload.get("explanation", "")).strip() or NOT_FOUND_PHRASE
    if not_found:
        explanation = NOT_FOUND_PHRASE

    # Verify citations verbatim against retrieved chunks
    from app.verifier import find_quote_in_chunks

    verified_citations: list[dict[str, Any]] = []
    for raw_cit in payload.get("citations") or []:
        if not isinstance(raw_cit, dict):
            continue
        q_txt = str(raw_cit.get("exact_source_quote", "")).strip()
        p_raw = raw_cit.get("page_number")
        try:
            p_claimed = int(p_raw) if p_raw is not None else None
        except (TypeError, ValueError):
            p_claimed = None
        chunk, m_type, v_page = find_quote_in_chunks(q_txt, context_chunks, claimed_page=p_claimed)
        if chunk is not None and m_type is not None and v_page is not None:
            verified_citations.append(
                {
                    "exact_source_quote": q_txt,
                    "page_number": v_page,
                    "section_id": chunk["section_id"],
                    "verified": True,
                }
            )

    page_range = (
        f"p. {section['page_start']}"
        if section["page_start"] == section["page_end"]
        else f"pp. {section['page_start']}–{section['page_end']}"
    )

    return {
        "section_id": section["section_id"],
        "section_title": section["title"],
        "page_range": page_range,
        "explanation": explanation,
        "analogy": None if not_found else payload.get("analogy"),
        "exam_tips": [] if not_found else [str(t) for t in (payload.get("exam_tips") or []) if str(t).strip()],
        "citations": verified_citations,
        "not_found_in_syllabus": not_found,
    }
