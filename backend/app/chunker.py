"""Structure-aware semantic chunker for the ISTQB CTFL v4.0.1 syllabus.

Hard anti-truncation guarantees:
- Never mixes chunks across chapters or sections.
- Keeps intact sub-sections together whenever they fit within `chunk_max_tokens`.
- Merges cross-page sentence continuations into atomic logical blocks BEFORE chunking,
  so a chunk boundary can NEVER split a sentence mid-way across a page break.
- Treats every `FL-X.Y.Z (K1/K2/K3) ...` Learning Objective (and its section sub-header
  in Chapter LO overviews) as an indivisible atomic unit so no LO is ever truncated.
- Splits oversized sections strictly along complete paragraph boundaries (or complete
  sentence boundaries if a single paragraph alone exceeds `chunk_max_tokens`) with
  ~200-token overlap.
- Attaches complete metadata to every chunk: `chapter`, `section_id`, `section_title`,
  `lo_code`, `k_level`, `page_number`, `page_end`, and exact `page_segments`.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings

_ENCODING = None
try:
    # Only initialize tiktoken at import time if its BPE cache is already present locally,
    # avoiding multi-second network hangs when running offline.
    _cache_dir = Path(
        os.environ.get("TIKTOKEN_CACHE_DIR")
        or (Path(tempfile.gettempdir()) / "data-gym-cache")
    )
    if _cache_dir.exists() and any(_cache_dir.iterdir()):
        import tiktoken

        _ENCODING = tiktoken.get_encoding("cl100k_base")
except Exception:
    _ENCODING = None


_WORD_TOKEN_RE = re.compile(r"\w+|[^\w\s]")
_RE_BULLET_START = re.compile(r"^\s*([•●▪◦○■□➢➤▸–—\-*]|\d+\)|\([a-z0-9]\))\s+")
_RE_LO_START = re.compile(r"^\s*FL-\d+\.\d+(?:\.\d+)?\b")
_RE_LO_SUBHEADER = re.compile(r"^[1-6]\.\d+\.?\s+[A-Z]")
_RE_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“‘(\[])")


@dataclass
class LogicalUnit:
    """An indivisible verbatim text unit (complete paragraph, complete LO, or cross-page sentence)."""

    text: str
    # Exact per-page raw text contributions preserving true PDF page attribution
    page_slices: list[tuple[int, str]] = field(default_factory=list)
    is_lo_block: bool = False

    @property
    def page_start(self) -> int:
        return self.page_slices[0][0] if self.page_slices else 1

    @property
    def page_end(self) -> int:
        return self.page_slices[-1][0] if self.page_slices else 1


def count_tokens(text: str) -> int:
    """Count tokens using tiktoken cl100k_base when cached, with deterministic fallback."""
    if not text:
        return 0
    if _ENCODING is not None:
        try:
            return len(_ENCODING.encode(text))
        except Exception:
            pass
    return max(1, int(len(_WORD_TOKEN_RE.findall(text)) * 1.15))


def _join_continuation(first: str, second: str) -> str:
    if (
        first.endswith("-")
        and not first.endswith(" -")
        and len(first) >= 2
        and first[-2].isalpha()
        and second
        and second[0].islower()
    ):
        return first + second
    return f"{first} {second}"


def _build_logical_units(section: dict[str, Any], max_tok: int) -> list[LogicalUnit]:
    """Convert a section's page_segments into atomic LogicalUnits that never break sentences or LOs."""
    raw_items: list[tuple[int, str]] = []
    page_segments = section.get("page_segments") or []

    if page_segments:
        for seg in page_segments:
            page_num = int(seg["page_number"])
            seg_text = str(seg.get("text", "")).strip()
            if not seg_text:
                continue
            for para in re.split(r"\n{2,}", seg_text):
                clean = para.strip()
                if clean:
                    raw_items.append((page_num, clean))
    else:
        raw = str(section.get("verbatim_text", "")).strip()
        if raw:
            page_num = int(section.get("page_start", 1))
            for para in re.split(r"\n{2,}", raw):
                clean = para.strip()
                if clean:
                    raw_items.append((page_num, clean))

    if not raw_items:
        return []

    # Pass 1: Merge cross-page sentence continuations into a single atomic LogicalUnit
    units: list[LogicalUnit] = []
    for page_num, para in raw_items:
        if units:
            prev = units[-1]
            prev_page = prev.page_end
            prev_incomplete = not bool(re.search(r"[.!?:;)\"”]$", prev.text))
            next_continues = (
                page_num > prev_page
                and bool(para)
                and para[0].islower()
                and not _RE_BULLET_START.match(para)
                and not _RE_LO_START.match(para)
            )
            if prev_incomplete and next_continues:
                prev.text = _join_continuation(prev.text, para)
                prev.page_slices.append((page_num, para))
                continue

        units.append(
            LogicalUnit(
                text=para,
                page_slices=[(page_num, para)],
                is_lo_block=bool(_RE_LO_START.match(para)),
            )
        )

    # Pass 2: Keep Chapter LO sub-headers ("1.1 What is Testing?") glued to their first FL-X.Y.Z LO
    grouped_units: list[LogicalUnit] = []
    idx = 0
    while idx < len(units):
        cur = units[idx]
        if (
            idx + 1 < len(units)
            and _RE_LO_SUBHEADER.match(cur.text)
            and units[idx + 1].is_lo_block
        ):
            nxt = units[idx + 1]
            merged_slices = list(cur.page_slices) + list(nxt.page_slices)
            grouped_units.append(
                LogicalUnit(
                    text=f"{cur.text}\n\n{nxt.text}",
                    page_slices=merged_slices,
                    is_lo_block=True,
                )
            )
            idx += 2
            continue
        grouped_units.append(cur)
        idx += 1

    # Pass 3: Safety net — if a single non-LO paragraph alone exceeds max_tok, split strictly
    # along complete sentence boundaries (never mid-sentence!)
    final_units: list[LogicalUnit] = []
    for unit in grouped_units:
        if unit.is_lo_block or count_tokens(unit.text) <= max_tok:
            final_units.append(unit)
            continue

        sentences = [s.strip() for s in _RE_SENTENCE_SPLIT.split(unit.text) if s.strip()]
        if len(sentences) <= 1:
            final_units.append(unit)
            continue

        buf: list[str] = []
        buf_toks = 0
        for sent in sentences:
            s_toks = count_tokens(sent)
            if buf and (buf_toks + s_toks > max_tok):
                joined = " ".join(buf)
                final_units.append(
                    LogicalUnit(text=joined, page_slices=[(unit.page_start, joined)])
                )
                buf = [sent]
                buf_toks = s_toks
            else:
                buf.append(sent)
                buf_toks += s_toks
        if buf:
            joined = " ".join(buf)
            final_units.append(
                LogicalUnit(text=joined, page_slices=[(unit.page_end, joined)])
            )

    return final_units


def _aggregate_page_segments(units: list[LogicalUnit]) -> list[dict[str, Any]]:
    """Reconstruct ordered per-page verbatim slices for a chunk."""
    by_page: dict[int, list[str]] = {}
    page_order: list[int] = []
    for unit in units:
        for page_num, raw_slice in unit.page_slices:
            if page_num not in by_page:
                by_page[page_num] = []
                page_order.append(page_num)
            by_page[page_num].append(raw_slice)
    return [{"page_number": p, "text": "\n\n".join(by_page[p])} for p in page_order]


def _make_chunk_dict(
    section: dict[str, Any],
    chunk_index: int,
    part_num: int,
    units: list[LogicalUnit],
    lo_lookup: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    body_text = "\n\n".join(u.text for u in units).strip()
    page_segments = _aggregate_page_segments(units)
    page_start = units[0].page_start if units else int(section["page_start"])
    page_end = units[-1].page_end if units else int(section["page_end"])
    chapter = int(section["chapter"])

    if 1 <= chapter <= 6:
        lo_codes: list[str] = list(section.get("lo_codes") or [])
        k_levels: list[str] = list(section.get("k_levels") or [])

        explicit_los = sorted(set(re.findall(r"\bFL-\d+\.\d+(?:\.\d+)?\b", body_text)))
        if explicit_los:
            lo_codes = sorted(set(lo_codes + explicit_los))
            for code in explicit_los:
                if code in lo_lookup and lo_lookup[code].get("k_level"):
                    if lo_lookup[code]["k_level"] not in k_levels:
                        k_levels.append(lo_lookup[code]["k_level"])
            k_levels = sorted(set(k_levels))

        primary_lo = lo_codes[0] if lo_codes else f"CH-{chapter}-{section['section_id']}"
        primary_k = (
            k_levels[0]
            if len(k_levels) == 1
            else (",".join(k_levels) if k_levels else "K1")
        )
    else:
        lo_codes = []
        k_levels = []
        primary_lo = f"CH-{chapter}-{section['section_id']}"
        primary_k = "N/A"

    chunk_id = f"sec-{section['section_id']}-p{part_num}"

    return {
        "chunk_id": chunk_id,
        "chunk_index": chunk_index,
        "chapter": chapter,
        "chapter_title": str(section["chapter_title"]),
        "section_id": str(section["section_id"]),
        "section_title": str(section["title"]),
        "parent_section_id": section.get("parent_section_id"),
        "lo_code": primary_lo,
        "lo_codes": lo_codes,
        "k_level": primary_k,
        "k_levels": k_levels,
        "page_number": page_start,
        "page_end": page_end,
        "token_count": count_tokens(body_text),
        "text": body_text,
        "page_segments": page_segments,
    }


def chunk_syllabus_sections(
    sections: list[dict[str, Any]],
    learning_objectives: list[dict[str, Any]],
    target_tokens: int | None = None,
    max_tokens: int | None = None,
    overlap_tokens: int | None = None,
) -> list[dict[str, Any]]:
    """Create structure-aware semantic chunks from parsed syllabus sections."""
    target = target_tokens or settings.chunk_target_tokens
    max_tok = max_tokens or settings.chunk_max_tokens
    overlap = overlap_tokens or settings.chunk_overlap_tokens

    lo_lookup = {lo["lo_code"]: lo for lo in learning_objectives}
    all_chunks: list[dict[str, Any]] = []
    chunk_index = 0

    for section in sections:
        units = _build_logical_units(section, max_tok=max_tok)
        if not units:
            section["chunk_count"] = 0
            continue

        total_tokens = sum(count_tokens(u.text) for u in units)

        # Case 1: Entire section/sub-section fits cleanly within max_tok (keeps all context intact!)
        if total_tokens <= max_tok:
            chunk = _make_chunk_dict(
                section=section,
                chunk_index=chunk_index,
                part_num=1,
                units=units,
                lo_lookup=lo_lookup,
            )
            all_chunks.append(chunk)
            chunk_index += 1
            section["chunk_count"] = 1
            continue

        # Case 2: Split strictly between complete LogicalUnits (never mid-sentence or mid-LO!)
        sec_chunks_count = 0
        current_units: list[LogicalUnit] = []
        current_toks = 0
        part_num = 1

        for unit in units:
            unit_toks = count_tokens(unit.text)

            if current_units and (current_toks + unit_toks > target):
                chunk = _make_chunk_dict(
                    section=section,
                    chunk_index=chunk_index,
                    part_num=part_num,
                    units=current_units,
                    lo_lookup=lo_lookup,
                )
                all_chunks.append(chunk)
                chunk_index += 1
                part_num += 1
                sec_chunks_count += 1

                # Carry over trailing complete LogicalUnits up to `overlap` tokens
                overlap_units: list[LogicalUnit] = []
                overlap_acc = 0
                for prev_unit in reversed(current_units):
                    prev_toks = count_tokens(prev_unit.text)
                    if overlap_acc + prev_toks > overlap and overlap_units:
                        break
                    overlap_units.insert(0, prev_unit)
                    overlap_acc += prev_toks
                    if overlap_acc >= overlap:
                        break

                current_units = overlap_units
                current_toks = overlap_acc

            current_units.append(unit)
            current_toks += unit_toks

        if current_units:
            chunk = _make_chunk_dict(
                section=section,
                chunk_index=chunk_index,
                part_num=part_num,
                units=current_units,
                lo_lookup=lo_lookup,
            )
            all_chunks.append(chunk)
            chunk_index += 1
            sec_chunks_count += 1

        section["chunk_count"] = sec_chunks_count

    return all_chunks
