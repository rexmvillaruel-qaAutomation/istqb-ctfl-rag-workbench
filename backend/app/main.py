"""FastAPI server for the ISTQB CTFL v4.0.1 RAG Study & Exam Workbench."""

from __future__ import annotations

import math
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.chunker import chunk_syllabus_sections
from app.config import settings
from app.database import db, utc_now_iso
from app.llm_client import (
    LLMGenerationError,
    LLMNotConfiguredError,
    LLMServiceUnavailableError,
    llm_client,
)
from app.models import (
    AppStatusResponse,
    ChapterNode,
    ChapterScoreBreakdown,
    ExamScoreSummary,
    ExplainSectionRequest,
    ExplainSectionResponse,
    GenerateQuestionsRequest,
    GenerateQuestionsResponse,
    KLevelScoreBreakdown,
    MissedLORecord,
    MissedLOsResponse,
    PublicQuestion,
    SearchResponse,
    SearchResultItem,
    SectionSummary,
    SectionsResponse,
    SkippedQuestionItem,
    SyllabusMetadata,
    UploadResponse,
    VerifiedAnswerResult,
    VerifyAnswerRequest,
    VerifyAnswerResponse,
)
from app.pdf_parser import parse_istqb_pdf
from app.question_engine import explain_section_strict_rag, generate_verified_questions
from app.vector_store import vector_store


app = FastAPI(
    title="ISTQB CTFL v4.0.1 RAG Study & Exam Workbench API",
    version="1.0.0",
    description="Strict Single-Source-of-Truth RAG API for reviewing the official ISTQB CTFL v4.0.1 Syllabus and running grounded practice/mock exams.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_chapter_tree(sections: list[dict[str, Any]]) -> list[ChapterNode]:
    """Group flat ordered sections into a hierarchical chapter tree for the Left Window."""
    chapters_map: dict[int, dict[str, Any]] = {}
    chapter_order: list[int] = []

    for sec in sections:
        ch_num = int(sec["chapter"])
        if ch_num not in chapters_map:
            chapter_order.append(ch_num)
            chapters_map[ch_num] = {
                "chapter": ch_num,
                "section_id": str(ch_num),
                "title": sec["chapter_title"],
                "page_start": sec["page_start"],
                "page_end": sec["page_end"],
                "lo_set": set(),
                "sections": [],
            }

        entry = chapters_map[ch_num]
        if sec["level"] == 1:
            entry["section_id"] = sec["section_id"]
            entry["title"] = sec["chapter_title"] or sec["title"]
        entry["page_start"] = min(entry["page_start"], sec["page_start"])
        entry["page_end"] = max(entry["page_end"], sec["page_end"])
        for lo in sec.get("lo_codes") or []:
            entry["lo_set"].add(lo)

        entry["sections"].append(SectionSummary(**sec))

    nodes: list[ChapterNode] = []
    for ch_num in chapter_order:
        entry = chapters_map[ch_num]
        nodes.append(
            ChapterNode(
                chapter=entry["chapter"],
                section_id=entry["section_id"],
                title=entry["title"],
                page_start=entry["page_start"],
                page_end=entry["page_end"],
                lo_count=len(entry["lo_set"]),
                sections=entry["sections"],
            )
        )
    return nodes


def _sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_")
    return cleaned or "istqb_ctfl_syllabus.pdf"


# ---------------------------------------------------------------------------
# Health & Status
# ---------------------------------------------------------------------------

@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/status", response_model=AppStatusResponse)
def get_status() -> AppStatusResponse:
    meta = db.get_syllabus_meta()
    missed = db.get_missed_los(only_needs_review=True)
    return AppStatusResponse(
        status="ok",
        syllabus_loaded=meta is not None,
        syllabus=SyllabusMetadata(**meta) if meta else None,
        llm_configured=settings.active_llm_provider is not None,
        llm_provider=settings.active_llm_provider,
        llm_model=settings.active_llm_model,
        embedding_provider=meta["embedding_provider"] if meta else settings.active_embedding_provider,
        missed_lo_count=len(missed),
    )


# ---------------------------------------------------------------------------
# 1. PDF Upload & Structure-Aware RAG Ingestion
# ---------------------------------------------------------------------------

@app.post("/upload", response_model=UploadResponse)
async def upload_syllabus_pdf(file: UploadFile = File(...)) -> UploadResponse:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Please upload a valid PDF file (official ISTQB CTFL v4.0.1 Syllabus PDF).",
        )

    settings.ensure_dirs()
    safe_name = _sanitize_filename(file.filename)
    dest_path = settings.uploads_dir / safe_name

    try:
        with dest_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save uploaded PDF: {exc}") from exc
    finally:
        await file.close()

    try:
        parsed = parse_istqb_pdf(dest_path, filename=file.filename)
        chunks = chunk_syllabus_sections(
            sections=parsed["sections"],
            learning_objectives=parsed["learning_objectives"],
        )
        if not chunks:
            raise ValueError("No readable text could be extracted from the uploaded PDF.")

        embedding_provider_used = vector_store.build_index(chunks)

        distinct_chapters = {
            s["chapter"] for s in parsed["sections"] if 1 <= s["chapter"] <= 6
        } or {s["chapter"] for s in parsed["sections"]}

        syllabus_meta = {
            "syllabus_id": f"syl-{uuid.uuid4().hex[:10]}",
            "filename": file.filename,
            "title": parsed["title"],
            "version": parsed["version"],
            "total_pages": parsed["total_pages"],
            "total_chapters": len(distinct_chapters),
            "total_sections": len(parsed["sections"]),
            "total_los": len(parsed["learning_objectives"]),
            "total_chunks": len(chunks),
            "embedding_provider": embedding_provider_used,
            "uploaded_at": utc_now_iso(),
        }

        db.replace_syllabus(
            meta=syllabus_meta,
            sections=parsed["sections"],
            learning_objectives=parsed["learning_objectives"],
            chunks=chunks,
        )

        # Build lightweight chapter tree (without duplicating huge verbatim payloads in upload ack)
        sections_summary = db.get_sections(include_text=False)
        chapter_tree = _build_chapter_tree(sections_summary)

        return UploadResponse(
            status="ok",
            message=(
                f"Indexed {syllabus_meta['total_pages']} pages, "
                f"{syllabus_meta['total_sections']} sections, "
                f"{syllabus_meta['total_los']} learning objectives, and "
                f"{syllabus_meta['total_chunks']} structure-aware chunks."
            ),
            syllabus=SyllabusMetadata(**syllabus_meta),
            chapters=chapter_tree,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Failed to parse and index syllabus PDF: {exc}",
        ) from exc


# ---------------------------------------------------------------------------
# 2. Verbatim Syllabus Sections & Semantic Search
# ---------------------------------------------------------------------------

@app.get("/sections", response_model=SectionsResponse)
def list_sections(
    chapter: int | None = Query(default=None),
    k_level: str | None = Query(default=None),
    search: str | None = Query(default=None),
    include_text: bool = Query(default=False),
) -> SectionsResponse:
    meta = db.get_syllabus_meta()
    if not meta:
        return SectionsResponse(syllabus=None, chapters=[], sections=[])

    rows = db.get_sections(
        chapter=chapter,
        k_level=k_level,
        search=search,
        include_text=include_text,
    )
    chapter_tree = _build_chapter_tree(rows)
    return SectionsResponse(
        syllabus=SyllabusMetadata(**meta),
        chapters=chapter_tree,
        sections=[SectionSummary(**r) for r in rows],
    )


@app.get("/sections/{section_id}", response_model=SectionSummary)
def get_section_detail(section_id: str) -> SectionSummary:
    sec = db.get_section(section_id)
    if sec is None:
        raise HTTPException(status_code=404, detail=f"Section '{section_id}' not found.")

    # If this is a parent section (e.g. "1.1") whose own intro prose is empty or brief,
    # keep its exact verbatim_text untouched — the frontend can also show child links cleanly.
    return SectionSummary(**sec)


@app.get("/search", response_model=SearchResponse)
def search_syllabus(
    q: str = Query(..., min_length=1),
    top_k: int = Query(default=10, ge=1, le=30),
    chapter: int | None = Query(default=None),
    k_level: str | None = Query(default=None),
) -> SearchResponse:
    if not db.get_syllabus_meta():
        return SearchResponse(query=q, results=[])

    hits = vector_store.search(
        query=q,
        top_k=top_k,
        chapter=chapter,
        k_level=k_level,
    )
    return SearchResponse(
        query=q,
        results=[SearchResultItem(**h) for h in hits],
    )


@app.post("/explain-section", response_model=ExplainSectionResponse)
def explain_section(req: ExplainSectionRequest) -> ExplainSectionResponse:
    if not db.get_syllabus_meta():
        raise HTTPException(
            status_code=400,
            detail="Please upload the ISTQB CTFL v4.0.1 Syllabus PDF first.",
        )
    try:
        result = explain_section_strict_rag(
            db=db,
            store=vector_store,
            llm=llm_client,
            section_id=req.section_id,
            user_question=req.user_question,
        )
        return ExplainSectionResponse(**result)
    except (LLMNotConfiguredError, LLMServiceUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# 3. Grounded Practice & Mock Exam Generation
# ---------------------------------------------------------------------------

@app.post("/generate-questions", response_model=GenerateQuestionsResponse)
def generate_questions(req: GenerateQuestionsRequest) -> GenerateQuestionsResponse:
    if not db.get_syllabus_meta():
        raise HTTPException(
            status_code=400,
            detail="Please upload the ISTQB CTFL v4.0.1 Syllabus PDF before generating questions.",
        )

    # Enforce official Mock Exam parameters when mode == "mock_exam"
    effective_req = req
    if req.mode == "mock_exam":
        effective_req = req.model_copy(
            update={
                "scope": "full_syllabus",
                "count": 40,
                "k_level": "ALL",
            }
        )

    try:
        verified_questions, rejected_count, skipped_items = generate_verified_questions(
            db=db,
            llm=llm_client,
            req=effective_req,
        )
    except (LLMNotConfiguredError, LLMServiceUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    exam_set_id = f"exam-{uuid.uuid4().hex[:10]}"
    if verified_questions:
        db.save_generated_questions(
            exam_set_id=exam_set_id,
            mode=effective_req.mode,
            questions=verified_questions,
        )

    # Strip answer keys & explanations before sending to the browser!
    public_questions = [
        PublicQuestion(
            question_id=q["question_id"],
            stem=q["stem"],
            options=q["options"],
            lo_code=q["lo_code"],
            k_level=q["k_level"],
            chapter=q["chapter"],
            chapter_title=q["chapter_title"],
            section_id=q["section_id"],
            section_title=q["section_title"],
            verified=True,
        )
        for q in verified_questions
    ]

    pass_count = math.ceil(len(public_questions) * 0.65)
    return GenerateQuestionsResponse(
        exam_set_id=exam_set_id,
        mode=effective_req.mode,
        scope=effective_req.scope,
        requested_count=effective_req.count,
        generated_count=len(public_questions),
        rejected_unverified_count=rejected_count,
        skipped_items=[SkippedQuestionItem(**item) for item in skipped_items],
        time_limit_minutes=60 if effective_req.mode == "mock_exam" else None,
        pass_threshold_percent=65.0,
        pass_threshold_count=pass_count,
        questions=public_questions,
    )


# ---------------------------------------------------------------------------
# 4. Answer Verification, Full 4-Option Breakdown & Missed LO Tracking
# ---------------------------------------------------------------------------

@app.post("/verify-answer", response_model=VerifyAnswerResponse)
def verify_answer(req: VerifyAnswerRequest) -> VerifyAnswerResponse:
    q_ids = [a.question_id for a in req.answers]
    stored = db.get_questions_by_ids(q_ids)
    missing = [qid for qid in q_ids if qid not in stored]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown question_id(s): {', '.join(missing[:5])}",
        )

    results: list[VerifiedAnswerResult] = []
    chapter_stats: dict[int, dict[str, Any]] = {}
    k_stats: dict[str, dict[str, int]] = {}
    newly_missed_los: list[str] = []

    correct_total = 0
    answered_total = 0

    for item in req.answers:
        q = stored[item.question_id]
        selected = item.selected_option
        if selected is not None:
            answered_total += 1
        is_correct = (selected == q["correct_option"])
        if is_correct:
            correct_total += 1
        else:
            if q["lo_code"] and q["lo_code"] != "N/A" and q["lo_code"] not in newly_missed_los:
                newly_missed_los.append(q["lo_code"])

        # Persist LO performance (and missed exact_source_quote) in SQLite
        db.record_lo_attempt(
            lo_code=q["lo_code"],
            is_correct=is_correct,
            k_level=q["k_level"],
            chapter=q["chapter"],
            section_id=q["section_id"],
            section_title=q["section_title"],
            exact_source_quote=q["exact_source_quote"],
            page_number=q["page_number"],
        )

        # Aggregate chapter & K-level score breakdowns
        ch_num = int(q["chapter"])
        if ch_num not in chapter_stats:
            chapter_stats[ch_num] = {
                "chapter": ch_num,
                "chapter_title": q["chapter_title"],
                "correct": 0,
                "total": 0,
            }
        chapter_stats[ch_num]["total"] += 1
        if is_correct:
            chapter_stats[ch_num]["correct"] += 1

        k_lvl = str(q["k_level"])
        if k_lvl not in k_stats:
            k_stats[k_lvl] = {"correct": 0, "total": 0}
        k_stats[k_lvl]["total"] += 1
        if is_correct:
            k_stats[k_lvl]["correct"] += 1

        results.append(
            VerifiedAnswerResult(
                question_id=q["question_id"],
                stem=q["stem"],
                options=q["options"],
                selected_option=selected,
                correct_option=q["correct_option"],
                is_correct=is_correct,
                lo_code=q["lo_code"],
                k_level=q["k_level"],
                chapter=q["chapter"],
                chapter_title=q["chapter_title"],
                section_id=q["section_id"],
                section_title=q["section_title"],
                exact_source_quote=q["exact_source_quote"],
                page_number=q["page_number"],
                option_breakdowns=q["option_breakdowns"],
                verification=q["verification"],
            )
        )

    total_q = len(results)
    score_pct = round((correct_total / total_q) * 100.0, 1) if total_q else 0.0
    pass_count = math.ceil(total_q * 0.65)
    passed = correct_total >= pass_count

    if req.mode == "mock_exam" or total_q > 1:
        db.save_exam_session(
            session_id=f"sess-{uuid.uuid4().hex[:10]}",
            exam_set_id=req.exam_set_id,
            mode=req.mode,
            total_questions=total_q,
            correct_count=correct_total,
            score_percent=score_pct,
            passed=passed,
            elapsed_seconds=req.elapsed_seconds,
        )

    by_chapter = [
        ChapterScoreBreakdown(
            chapter=v["chapter"],
            chapter_title=v["chapter_title"],
            correct=v["correct"],
            total=v["total"],
            percent=round((v["correct"] / v["total"]) * 100.0, 1),
        )
        for _, v in sorted(chapter_stats.items())
    ]
    by_k_level = [
        KLevelScoreBreakdown(
            k_level=k,
            correct=v["correct"],
            total=v["total"],
            percent=round((v["correct"] / v["total"]) * 100.0, 1),
        )
        for k, v in sorted(k_stats.items())
    ]

    summary = ExamScoreSummary(
        total_questions=total_q,
        answered_questions=answered_total,
        correct_count=correct_total,
        incorrect_count=total_q - correct_total,
        score_percent=score_pct,
        passed=passed,
        pass_threshold_percent=65.0,
        pass_threshold_count=pass_count,
        elapsed_seconds=req.elapsed_seconds,
        by_chapter=by_chapter,
        by_k_level=by_k_level,
        newly_missed_los=newly_missed_los,
    )

    return VerifyAnswerResponse(
        mode=req.mode,
        results=results,
        summary=summary,
    )


# ---------------------------------------------------------------------------
# 5. Missed Learning Objectives Tracker
# ---------------------------------------------------------------------------

@app.get("/missed-los", response_model=MissedLOsResponse)
def get_missed_los(include_mastered: bool = Query(default=False)) -> MissedLOsResponse:
    rows = db.get_missed_los(only_needs_review=not include_mastered)
    items = [MissedLORecord(**r) for r in rows]
    needs_review_count = sum(1 for item in items if item.needs_review)
    return MissedLOsResponse(total_missed_los=needs_review_count, items=items)


@app.delete("/missed-los/{lo_code}")
def clear_missed_lo(lo_code: str) -> dict[str, Any]:
    updated = db.clear_missed_lo(lo_code.upper())
    if not updated:
        raise HTTPException(status_code=404, detail=f"LO '{lo_code}' not found in tracker.")
    return {"status": "ok", "cleared": lo_code.upper()}


@app.post("/missed-los/reset")
def reset_missed_los() -> dict[str, str]:
    db.reset_missed_los()
    return {"status": "ok", "message": "Missed LO tracker cleared."}
