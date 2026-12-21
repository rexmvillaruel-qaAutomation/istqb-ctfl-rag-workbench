"""Anti-hallucination verification engine for generated ISTQB practice questions.

Verifies every generated question BEFORE displaying it to the user:
1. Validates required JSON structure (stem, 4 unique options A-D, valid correct_option,
   exact_source_quote, page_number, and 4 option_breakdowns).
2. Verifies deterministically that `exact_source_quote` genuinely appears verbatim
   inside one of the retrieved syllabus chunks.
3. Confirms (and reconciles against exact page_segments) the true `page_number`.
4. Verifies every per-option breakdown quote against the retrieved chunks.
"""

from __future__ import annotations

import re
import uuid
from typing import Any


VALID_OPTIONS = ("A", "B", "C", "D")


def _normalize_for_match(text: str) -> str:
    """Normalize typography/whitespace without changing wording."""
    if not text:
        return ""
    s = text.replace("\u00a0", " ").replace("\u00ad", "")
    # Normalize curly quotes & dashes to ASCII equivalents for resilient matching
    s = (
        s.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )
    # Strip leading/trailing quote marks the LLM may wrap around a quote
    s = s.strip().strip('"').strip("'").strip()
    s = re.sub(r"\s+", " ", s)
    return s


def _match_quote_in_chunk(
    quote: str,
    chunk: dict[str, Any],
) -> tuple[str | None, int | None]:
    """Check if `quote` exists verbatim in `chunk`.

    Returns (match_type, verified_page_number) or (None, None) if not grounded.
    """
    raw_quote = (quote or "").strip().strip('"').strip("'").strip()
    norm_quote = _normalize_for_match(raw_quote)
    if len(norm_quote) < 12:
        return None, None

    chunk_text = str(chunk.get("text", ""))
    norm_chunk = _normalize_for_match(chunk_text)
    page_segments = chunk.get("page_segments") or []

    def _find_exact_page(needle_norm: str) -> int:
        for seg in page_segments:
            if needle_norm in _normalize_for_match(str(seg.get("text", ""))):
                return int(seg["page_number"])
        # Handle quote spanning a page break inside the same chunk
        if len(page_segments) >= 2:
            for idx in range(len(page_segments) - 1):
                combined = (
                    str(page_segments[idx].get("text", ""))
                    + " "
                    + str(page_segments[idx + 1].get("text", ""))
                )
                if needle_norm in _normalize_for_match(combined):
                    return int(page_segments[idx]["page_number"])
        return int(chunk.get("page_number", 1))

    # 1. Exact raw substring match
    if raw_quote and raw_quote in chunk_text:
        return "exact", _find_exact_page(norm_quote)

    # 2. Whitespace & typographic-quote normalized exact match (case-sensitive then insensitive)
    if norm_quote in norm_chunk:
        return "whitespace_normalized", _find_exact_page(norm_quote)

    if norm_quote.lower() in norm_chunk.lower():
        # Find exact page case-insensitively
        for seg in page_segments:
            if norm_quote.lower() in _normalize_for_match(str(seg.get("text", ""))).lower():
                return "whitespace_normalized", int(seg["page_number"])
        return "whitespace_normalized", int(chunk.get("page_number", 1))

    # 3. Ellipsis-segmented quote (e.g. "Testing shows ... presence of defects")
    if "..." in norm_quote or "…" in raw_quote:
        parts = [
            p.strip()
            for p in re.split(r"\.{3,}|…", norm_quote)
            if len(p.strip()) >= 12
        ]
        if parts and all(p.lower() in norm_chunk.lower() for p in parts):
            verified_page = _find_exact_page(parts[0])
            return "partial_verified", verified_page

    return None, None


def find_quote_in_chunks(
    quote: str,
    retrieved_chunks: list[dict[str, Any]],
    claimed_page: int | None = None,
) -> tuple[dict[str, Any] | None, str | None, int | None]:
    """Search retrieved chunks for a verbatim quote, preferring the claimed page."""
    matches: list[tuple[dict[str, Any], str, int]] = []
    for chunk in retrieved_chunks:
        match_type, verified_page = _match_quote_in_chunk(quote, chunk)
        if match_type and verified_page is not None:
            matches.append((chunk, match_type, verified_page))

    if not matches:
        return None, None, None

    # Prefer match whose verified_page matches claimed_page
    if claimed_page is not None:
        for chunk, match_type, verified_page in matches:
            if verified_page == claimed_page:
                return chunk, match_type, verified_page

    # Otherwise prefer exact match over normalized
    priority = {"exact": 0, "whitespace_normalized": 1, "partial_verified": 2}
    matches.sort(key=lambda m: priority.get(m[1], 9))
    return matches[0]


def verify_generated_question(
    raw_q: dict[str, Any],
    retrieved_chunks: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and ground-check a single LLM-generated question dict.

    Returns (verified_question_record, None) on success, or (None, rejection_reason)
    if anti-hallucination verification fails.
    """
    if not isinstance(raw_q, dict):
        return None, "Question item is not a JSON object."

    stem = str(raw_q.get("stem", "")).strip()
    if len(stem) < 15:
        return None, "Question stem is missing or too short."

    # Validate options A, B, C, D
    raw_options = raw_q.get("options")
    if not isinstance(raw_options, dict):
        return None, "Options map is missing."

    options: dict[str, str] = {}
    for key in VALID_OPTIONS:
        val = str(raw_options.get(key, "")).strip()
        if not val:
            return None, f"Option {key} is empty."
        options[key] = val

    if len({v.lower() for v in options.values()}) < 4:
        return None, "Options must be four distinct choices."

    correct_option = str(raw_q.get("correct_option", "")).strip().upper()
    if correct_option not in VALID_OPTIONS:
        return None, f"Invalid correct_option: {correct_option!r}"

    # Verify primary exact_source_quote & page_number
    primary_quote = str(raw_q.get("exact_source_quote", "")).strip()
    claimed_page_raw = raw_q.get("page_number")
    try:
        claimed_page = int(claimed_page_raw) if claimed_page_raw is not None else None
    except (TypeError, ValueError):
        claimed_page = None

    if not primary_quote:
        return None, "Missing exact_source_quote."

    matched_chunk, match_type, verified_page = find_quote_in_chunks(
        primary_quote,
        retrieved_chunks,
        claimed_page=claimed_page,
    )
    if matched_chunk is None or match_type is None or verified_page is None:
        return (
            None,
            f"Primary exact_source_quote not found verbatim in retrieved syllabus chunks: {primary_quote[:80]!r}",
        )

    # Validate & ground-check all 4 option breakdowns
    raw_breakdowns = raw_q.get("option_breakdowns")
    if not isinstance(raw_breakdowns, dict):
        return None, "option_breakdowns missing."

    option_breakdowns: dict[str, dict[str, Any]] = {}
    options_verified_count = 0

    for key in VALID_OPTIONS:
        entry = raw_breakdowns.get(key)
        if not isinstance(entry, dict):
            return None, f"Missing breakdown for option {key}."

        explanation = str(entry.get("explanation", "")).strip()
        if len(explanation) < 8:
            return None, f"Breakdown explanation for option {key} is too short."

        opt_quote = str(entry.get("exact_source_quote", "")).strip() or primary_quote
        opt_page_raw = entry.get("page_number")
        try:
            opt_claimed_page = int(opt_page_raw) if opt_page_raw is not None else verified_page
        except (TypeError, ValueError):
            opt_claimed_page = verified_page

        opt_chunk, opt_match_type, opt_verified_page = find_quote_in_chunks(
            opt_quote,
            retrieved_chunks,
            claimed_page=opt_claimed_page,
        )
        if opt_chunk is not None and opt_match_type is not None and opt_verified_page is not None:
            opt_verified = True
            options_verified_count += 1
            final_opt_quote = opt_quote
            final_opt_page = opt_verified_page
        else:
            # If the distractor's secondary quote didn't verify verbatim, anchor it to the verified
            # primary syllabus quote so we never display an unverified hallucinated quote!
            opt_verified = False
            final_opt_quote = primary_quote
            final_opt_page = verified_page

        option_breakdowns[key] = {
            "option": key,
            "is_correct": (key == correct_option),
            "explanation": explanation,
            "exact_source_quote": final_opt_quote,
            "page_number": final_opt_page,
            "quote_verified": opt_verified,
        }

    # Ensure the correct option itself is verified
    if not option_breakdowns[correct_option]["quote_verified"]:
        option_breakdowns[correct_option]["exact_source_quote"] = primary_quote
        option_breakdowns[correct_option]["page_number"] = verified_page
        option_breakdowns[correct_option]["quote_verified"] = True
        options_verified_count = min(4, options_verified_count + 1)

    # Resolve LO code and K-level strictly from matched chunk metadata when ambiguous
    lo_code = str(raw_q.get("lo_code", "")).strip().upper()
    chunk_los = [c.upper() for c in (matched_chunk.get("lo_codes") or [])]
    if not lo_code or not re.match(r"^FL-\d+\.\d+(?:\.\d+)?$", lo_code):
        lo_code = chunk_los[0] if chunk_los else str(matched_chunk.get("lo_code", "N/A"))
    elif chunk_los and lo_code not in chunk_los:
        # Check if lo_code exists in any retrieved chunk; if not, bind to matched chunk's LO
        all_retrieved_los = {
            c.upper()
            for ch in retrieved_chunks
            for c in (ch.get("lo_codes") or [ch.get("lo_code", "")])
            if c
        }
        if lo_code not in all_retrieved_los:
            lo_code = chunk_los[0]

    k_level = str(raw_q.get("k_level", "")).strip().upper()
    if k_level not in ("K1", "K2", "K3"):
        chunk_ks = matched_chunk.get("k_levels") or []
        k_level = chunk_ks[0] if chunk_ks and chunk_ks[0] in ("K1", "K2", "K3") else "K1"

    verified_record = {
        "question_id": f"q-{uuid.uuid4().hex[:12]}",
        "stem": stem,
        "options": options,
        "correct_option": correct_option,
        "lo_code": lo_code,
        "k_level": k_level,
        "chapter": int(matched_chunk["chapter"]),
        "chapter_title": str(matched_chunk["chapter_title"]),
        "section_id": str(matched_chunk["section_id"]),
        "section_title": str(matched_chunk["section_title"]),
        "exact_source_quote": primary_quote,
        "page_number": verified_page,
        "option_breakdowns": option_breakdowns,
        "verified": True,
        "verification": {
            "verified": True,
            "matched_chunk_id": str(matched_chunk["chunk_id"]),
            "verified_page_number": verified_page,
            "quote_match_type": match_type,
            "options_verified_count": options_verified_count,
            "total_options": 4,
        },
    }
    return verified_record, None
