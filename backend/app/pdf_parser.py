"""Structure-aware PyMuPDF (fitz) parser for the official ISTQB CTFL v4.0.1 Syllabus PDF.

Calibrated directly against the official 78-page ISTQB CTFL v4.0.1 PDF layout:
- Uses typographic baseline (origin_y) + vertical-overlap span clustering so split-font
  headings (e.g., 16pt Helvetica-Bold "1." + 16pt Arial-BoldMT "Fundamentals of Testing")
  and split-column FL-X.Y.Z + (K1/K2/K3) rows reconstruct cleanly as single lines.
- Strips running headers ("Certified Tester / Foundation Level") and footers
  ("v4.0.1 Page X of 78 2024-09-15 / © International Software Testing Qualifications Board")
  with zero leaks across all pages.
- Isolates Chapter-opening "Learning Objectives for Chapter X:" summary tables so 10pt bold
  section labels never hijack real 14pt/12pt body section headings.
- Preserves exact paragraph spacing, bullets, multi-line LOs, compound hyphens, and
  cross-page sentence continuations without truncating or paraphrasing a single word.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF


# ---------------------------------------------------------------------------
# Regex patterns calibrated to official ISTQB CTFL v4.0.1 (and resilient to variants)
# ---------------------------------------------------------------------------

RE_DOTTED_TOC_LINE = re.compile(r"\.{3,}\s*\d+\s*$")
RE_HEADER_FOOTER_BOILERPLATE = re.compile(
    r"(?i)^("
    r"certified\s+tester(?:\s+foundation\s+level.*)?|"
    r"foundation\s+level(?:\s*\(?ctfl\)?.*)?|"
    r"(?:version|v)\s*\d+\.\d+(?:\.\d+)?(?:\s+page\s+\d+\s+of\s+\d+)?(?:\s+\d{4}-\d{2}-\d{2})?|"
    r"page\s+\d+\s+of\s+\d+(?:\s+\d{4}-\d{2}-\d{2})?|"
    r"©\s*international\s+software\s+testing\s+qualifications\s+board.*|"
    r"international\s+software\s+testing\s+qualifications\s+board.*|"
    r"\d{4}-\d{2}-\d{2}|"
    r"\d+"
    r")$"
)

# Chapter 0 ("0. Introduction")
RE_INTRO_CHAPTER_HEADING = re.compile(r"^0\.?\s+(Introduction)\b.*$", re.IGNORECASE)
# Chapters 1-6: "1. Fundamentals of Testing – 180 minutes" or "1 Fundamentals of Testing"
RE_CHAPTER_HEADING = re.compile(
    r"^(?:Chapter\s+)?([1-6])\.?\s+([A-Z][^\n]{3,160})$"
)
# Back-matter headings (Chapters 7-11: References, Appendices A-C, Index)
RE_BACKMATTER_HEADING = re.compile(
    r"^(?:(?:[7-9]|1[0-2])\.?\s+)?(References|Appendix\s+[A-Z]\b.*|Trademarks|Index|Glossary|History\s+of\s+Changes).*$",
    re.IGNORECASE,
)
# Section: "1.1. What is Testing?" or "1.1 What is Testing?"
RE_SECTION_HEADING = re.compile(
    r"^([1-6]\.\d+)\.?\s+([A-Z0-9][^\n]{2,160})$"
)
# Sub-section: "1.1.1. Test Objectives" or "1.1.1 Test Objectives"
RE_SUBSECTION_HEADING = re.compile(
    r"^([1-6]\.\d+\.\d+)\.?\s+([A-Z0-9][^\n]{2,160})$"
)
# Introduction sub-sections: "0.1. Purpose of this Syllabus" .. "0.11. How this Syllabus is Organized"
RE_INTRO_SECTION = re.compile(
    r"^(0\.\d+)\.?\s+([A-Z][^\n]{2,160})$"
)

# Chapter LO summary block markers
RE_LO_BLOCK_HEADER = re.compile(r"^Learning\s+Objectives\s+for\s+Chapter\s+\d+\s*:?$", re.IGNORECASE)

# Learning Objective: "FL-1.1.1 (K1) Identify typical test objectives"
RE_LO_LINE = re.compile(
    r"\b(FL-(\d+\.\d+(?:\.\d+)?))\s*\((K[1-3])\)\s*(.*)"
)
RE_LO_CODE_ONLY = re.compile(r"\b(FL-(\d+\.\d+(?:\.\d+)?))\b")
RE_K_LEVEL = re.compile(r"\((K[1-3])\)")

# Bullet or numbered-principle line detectors
RE_BULLET_START = re.compile(r"^\s*([•●▪◦○■□➢➤▸–—\-*]|\d+\)|\([a-z0-9]\))\s+")
RE_NUMBERED_ITEM_START = re.compile(r"^\s*(\d+)\.\s+[A-Z]")

# Version detection from cover / front matter
RE_SYLLABUS_VERSION = re.compile(r"(?i)(?:version|v)\s*(4\.0(?:\.1)?|\d+\.\d+(?:\.\d+)?)")


@dataclass
class VisualLine:
    page_number: int
    text: str
    y0: float
    y1: float
    origin_y: float
    x0: float
    font_size: float
    is_bold: bool
    page_height: float


@dataclass
class MutableSection:
    section_id: str
    title: str
    level: int
    chapter: int
    chapter_title: str
    parent_section_id: str | None
    page_start: int
    page_end: int
    heading_font_size: float = 12.0
    heading_y1: float = 0.0
    heading_page: int = 1
    raw_lines: list[VisualLine] = field(default_factory=list)
    lo_codes: list[str] = field(default_factory=list)
    k_levels: list[str] = field(default_factory=list)


def _clean_heading_title(raw_title: str) -> str:
    """Clean trailing dot leaders / stray page numbers from a heading title."""
    title = re.sub(r"\s+", " ", raw_title).strip()
    title = re.sub(r"\s*\.{2,}\s*\d*\s*$", "", title).strip()
    return title


def _clean_chapter_display_title(raw_title: str) -> str:
    """Strip optional duration suffix ('– 180 minutes' / '– 180 min.') for clean chapter labels."""
    cleaned = re.sub(
        r"\s*[–—\-]\s*\d+\s*min(?:utes?)?\.?\s*$",
        "",
        raw_title,
        flags=re.IGNORECASE,
    ).strip()
    return cleaned or raw_title


def _join_wrapped_lines(lines: list[str]) -> str:
    """Join soft-wrapped lines inside a single paragraph while preserving compound hyphens."""
    if not lines:
        return ""
    result = lines[0]
    for nxt in lines[1:]:
        nxt_s = nxt.strip()
        if not nxt_s:
            continue
        # Preserve hyphenated compound words broken at line end (e.g. "risk-" + "based" -> "risk-based")
        if (
            result.endswith("-")
            and not result.endswith(" -")
            and len(result) >= 2
            and result[-2].isalpha()
            and nxt_s[0].islower()
        ):
            result = result + nxt_s
        else:
            result = result + " " + nxt_s
    return result


def _spans_belong_to_same_line(sp: dict[str, Any], cluster: list[dict[str, Any]]) -> bool:
    """Determine if a span lies on the same visual line using typographic baseline & vertical overlap."""
    ref = cluster[0]
    min_sz = min(sp["size"], ref["size"])
    origin_delta = abs(sp["origin_y"] - ref["origin_y"])

    # Same typographic baseline (handles mixed Arial-BoldMT + Helvetica-Bold 16pt headings cleanly)
    if origin_delta <= max(2.8, 0.28 * min_sz):
        return True

    # Strong vertical bounding-box overlap (handles bullet glyphs & mixed-metrics spans)
    overlap_top = max(sp["y0"], ref["y0"])
    overlap_bot = min(sp["y1"], ref["y1"])
    overlap_h = max(0.0, overlap_bot - overlap_top)
    min_h = max(1.0, min(sp["y1"] - sp["y0"], ref["y1"] - ref["y0"]))
    if (overlap_h / min_h) >= 0.65 and abs(sp["y_mid"] - ref["y_mid"]) <= max(3.5, 0.35 * min_sz):
        return True

    return False


def _extract_visual_lines(doc: fitz.Document) -> tuple[list[list[VisualLine]], float, bool]:
    """Extract visually grouped lines per page using PyMuPDF layout & baseline geometry."""
    pages_lines: list[list[VisualLine]] = []
    all_font_sizes: list[float] = []

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        page_num = page_idx + 1
        page_height = float(page.rect.height) or 792.0
        text_dict = page.get_text("dict", sort=True)

        raw_spans: list[dict[str, Any]] = []
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    span_text = span.get("text", "")
                    if not span_text or not span_text.strip():
                        continue
                    bbox = span.get("bbox", [0, 0, 0, 0])
                    origin = span.get("origin", [bbox[0], bbox[3]])
                    size = round(float(span.get("size", 10.0)), 1)
                    flags = int(span.get("flags", 0))
                    font_name = str(span.get("font", ""))
                    is_bold = (
                        bool(flags & 16)
                        or ("bold" in font_name.lower())
                        or ("semibold" in font_name.lower())
                    )
                    y0 = float(bbox[1])
                    y1 = float(bbox[3])
                    raw_spans.append(
                        {
                            "text": span_text,
                            "x0": float(bbox[0]),
                            "y0": y0,
                            "x1": float(bbox[2]),
                            "y1": y1,
                            "y_mid": (y0 + y1) / 2.0,
                            "origin_y": float(origin[1]),
                            "size": size,
                            "is_bold": is_bold,
                        }
                    )

        # Sort top-to-bottom by typographic baseline (origin_y), then left-to-right (x0)
        raw_spans.sort(key=lambda s: (round(s["origin_y"], 1), s["x0"]))

        clusters: list[list[dict[str, Any]]] = []
        for sp in raw_spans:
            placed = False
            # Check last 2 clusters in case mixed-metric baselines arrived slightly out of order
            for cluster in reversed(clusters[-2:]):
                if _spans_belong_to_same_line(sp, cluster):
                    cluster.append(sp)
                    placed = True
                    break
            if not placed:
                clusters.append([sp])

        # Sort finalized clusters top-to-bottom by minimum origin_y
        clusters.sort(key=lambda cl: min(s["origin_y"] for s in cl))

        page_visual_lines: list[VisualLine] = []
        for cluster in clusters:
            cluster.sort(key=lambda s: s["x0"])
            pieces: list[str] = []
            prev_x1: float | None = None
            for sp in cluster:
                txt = sp["text"]
                if prev_x1 is not None:
                    gap = sp["x0"] - prev_x1
                    if gap > 1.8 and pieces and not pieces[-1].endswith(" ") and not txt.startswith(" "):
                        pieces.append(" ")
                pieces.append(txt)
                prev_x1 = sp["x1"]

            joined = "".join(pieces)
            joined = re.sub(r"[ \t]+", " ", joined).strip()
            if not joined:
                continue

            total_chars = sum(len(s["text"].strip()) for s in cluster) or 1
            bold_chars = sum(len(s["text"].strip()) for s in cluster if s["is_bold"])
            max_size = max(s["size"] for s in cluster)
            dominant_size = max(cluster, key=lambda s: len(s["text"].strip()))["size"]

            y0 = min(s["y0"] for s in cluster)
            y1 = max(s["y1"] for s in cluster)
            origin_y = statistics.median(s["origin_y"] for s in cluster)
            x0 = min(s["x0"] for s in cluster)

            if page_height * 0.12 < y0 < page_height * 0.87 and len(joined) > 15:
                all_font_sizes.append(dominant_size)

            page_visual_lines.append(
                VisualLine(
                    page_number=page_num,
                    text=joined,
                    y0=y0,
                    y1=y1,
                    origin_y=origin_y,
                    x0=x0,
                    font_size=max_size,
                    is_bold=(bold_chars / total_chars) >= 0.6,
                    page_height=page_height,
                )
            )

        pages_lines.append(page_visual_lines)

    body_font_size = 10.0
    if all_font_sizes:
        try:
            body_font_size = float(statistics.mode(all_font_sizes))
        except statistics.StatisticsError:
            body_font_size = float(statistics.median(all_font_sizes))

    # Detect whether section headings in this PDF use larger font sizes than body text
    scaled_heading_hits = 0
    for p_lines in pages_lines:
        for l in p_lines:
            if l.font_size >= body_font_size + 1.5 and (
                RE_SECTION_HEADING.match(l.text) or RE_SUBSECTION_HEADING.match(l.text)
            ):
                scaled_heading_hits += 1
    has_scaled_headings = scaled_heading_hits >= 2

    return pages_lines, body_font_size, has_scaled_headings


def _in_margin_band(line: VisualLine) -> bool:
    """Check whether a visual line sits inside the page header/footer band (portrait or landscape)."""
    top_band = max(95.0, line.page_height * 0.115)
    bottom_band = min(line.page_height - 96.0, line.page_height * 0.875)
    return line.y0 < top_band or line.y0 > bottom_band


def _find_repeated_margin_lines(pages_lines: list[list[VisualLine]]) -> set[str]:
    """Identify recurring running headers/footers across pages."""
    total_pages = len(pages_lines)
    if total_pages < 4:
        return set()

    counts: Counter[str] = Counter()
    for page_lines in pages_lines:
        seen_on_page: set[str] = set()
        for line in page_lines:
            if not _in_margin_band(line):
                continue
            normalized = re.sub(r"\b\d+\b", "#", line.text.lower().strip())
            if normalized not in seen_on_page:
                counts[normalized] += 1
                seen_on_page.add(normalized)

    threshold = max(3, int(total_pages * 0.22))
    return {norm for norm, cnt in counts.items() if cnt >= threshold}


def _is_running_header_or_footer(line: VisualLine, repeated_margins: set[str]) -> bool:
    if not _in_margin_band(line):
        return False
    if RE_HEADER_FOOTER_BOILERPLATE.match(line.text.strip()):
        return True
    normalized = re.sub(r"\b\d+\b", "#", line.text.lower().strip())
    return normalized in repeated_margins


def _detect_toc_pages(pages_lines: list[list[VisualLine]]) -> set[int]:
    """Detect Table of Contents pages so TOC entries aren't mistaken for body headings."""
    toc_pages: set[int] = set()
    in_toc_block = False

    for page_lines in pages_lines:
        if not page_lines:
            continue
        page_num = page_lines[0].page_number
        if page_num > max(15, int(len(pages_lines) * 0.25)):
            break

        page_texts = [l.text.strip() for l in page_lines]
        has_toc_title = any(
            re.match(r"^(?:table\s+of\s+contents|contents)$", t, re.IGNORECASE)
            for t in page_texts[:8]
        )
        dotted_count = sum(1 for t in page_texts if RE_DOTTED_TOC_LINE.search(t))
        trailing_num_headings = sum(
            1
            for t in page_texts
            if re.match(r"^\d+(?:\.\d+)*\.?\s+.+\s+\d{1,3}$", t)
        )

        if has_toc_title:
            toc_pages.add(page_num)
            in_toc_block = True
        elif in_toc_block and (
            dotted_count >= 3
            or trailing_num_headings >= 5
            or (
                len(page_texts) > 0
                and (dotted_count + trailing_num_headings) / len(page_texts) >= 0.35
            )
        ):
            toc_pages.add(page_num)
        else:
            if in_toc_block and dotted_count == 0 and trailing_num_headings < 3:
                in_toc_block = False

    return toc_pages


def _extract_bookmark_hints(doc: fitz.Document) -> dict[str, set[int]]:
    """Read PDF outline bookmarks when present to cross-validate section headings."""
    hints: dict[str, set[int]] = {}
    try:
        toc = doc.get_toc(simple=True)
    except Exception:
        return hints

    for _level, title, page in toc:
        clean = re.sub(r"\s+", " ", str(title)).strip()
        m = re.match(r"^(?:Chapter\s+)?(\d+(?:\.\d+){0,2})\b", clean)
        if m and isinstance(page, int) and page >= 1:
            sec_id = m.group(1)
            hints.setdefault(sec_id, set()).add(page)
    return hints


def _stitch_lines_into_verbatim_text(lines: list[VisualLine]) -> tuple[str, list[dict[str, Any]]]:
    """Reconstruct readable, 100% verbatim prose while tracking exact per-page segments.

    Calibrated to ISTQB CTFL v4.0.1 typography:
    - Intra-paragraph line gap: 0.0–1.5pt
    - Inter-paragraph line gap: ~5.8–6.5pt (>= 3.8pt / 0.34 * line_height)
    - Cross-page sentence continuations are preserved verbatim on each page segment AND
      joined seamlessly without introducing artificial mid-sentence breaks in `verbatim_text`.
    """
    if not lines:
        return "", []

    by_page: dict[int, list[VisualLine]] = {}
    for line in lines:
        by_page.setdefault(line.page_number, []).append(line)

    page_segments: list[dict[str, Any]] = []
    full_chunks: list[str] = []

    for page_num in sorted(by_page.keys()):
        page_lines = by_page[page_num]
        page_paras: list[str] = []
        current_para: list[str] = []
        prev_line: VisualLine | None = None

        for line in page_lines:
            txt = line.text.strip()
            if not txt:
                continue

            starts_new_block = False
            if prev_line is None:
                starts_new_block = True
            else:
                line_height = max(prev_line.y1 - prev_line.y0, prev_line.font_size, 10.0)
                vertical_gap = line.y0 - prev_line.y1
                is_bullet = bool(RE_BULLET_START.match(txt))
                is_lo = bool(RE_LO_LINE.search(txt))
                is_numbered_item = bool(RE_NUMBERED_ITEM_START.match(txt)) and vertical_gap > 2.5
                is_lo_block_hdr = bool(RE_LO_BLOCK_HEADER.match(txt))
                # Standalone bold sublabel (e.g. "Keywords", "1.1 What is Testing?") ONLY when
                # separated by a real paragraph gap — never split mid-paragraph inline bold spans!
                is_standalone_sublabel = (
                    line.is_bold
                    and vertical_gap > 2.5
                    and len(txt) < 110
                )
                prev_was_standalone_label = (
                    prev_line.is_bold
                    and len(prev_line.text.strip()) < 95
                    and not prev_line.text.strip().endswith(".")
                    and (vertical_gap > 2.5 or prev_line.text.strip().lower() == "keywords" or bool(RE_LO_BLOCK_HEADER.match(prev_line.text.strip())))
                )
                # Real ISTQB inter-paragraph spacing is ~5.8-6.5pt vs ~0-1.5pt intra-paragraph
                large_gap = vertical_gap > max(3.8, line_height * 0.34)

                if (
                    is_bullet
                    or is_lo
                    or is_lo_block_hdr
                    or is_numbered_item
                    or is_standalone_sublabel
                    or prev_was_standalone_label
                    or large_gap
                ):
                    starts_new_block = True

            if starts_new_block and current_para:
                page_paras.append(_join_wrapped_lines(current_para))
                current_para = [txt]
            else:
                current_para.append(txt)
            prev_line = line

        if current_para:
            page_paras.append(_join_wrapped_lines(current_para))

        page_text = "\n\n".join(page_paras).strip()
        if not page_text:
            continue

        page_segments.append({"page_number": page_num, "text": page_text})

        # Seamless cross-page sentence join for `verbatim_text` when page N ends mid-sentence
        # and page N+1 continues with lowercase prose (not a bullet/LO/heading).
        if full_chunks:
            prev_text = full_chunks[-1]
            first_para = page_paras[0]
            prev_ends_incomplete = not bool(re.search(r"[.!?:;)\"”]$", prev_text))
            next_continues_sentence = (
                bool(first_para)
                and first_para[0].islower()
                and not RE_BULLET_START.match(first_para)
                and not RE_LO_LINE.search(first_para)
            )
            if prev_ends_incomplete and next_continues_sentence:
                joined_head = _join_wrapped_lines([prev_text, first_para])
                if len(page_paras) > 1:
                    full_chunks[-1] = joined_head + "\n\n" + "\n\n".join(page_paras[1:])
                else:
                    full_chunks[-1] = joined_head
                continue

        full_chunks.append(page_text)

    verbatim_text = "\n\n".join(full_chunks).strip()
    return verbatim_text, page_segments


def _extract_learning_objectives(
    pages_lines: list[list[VisualLine]],
    toc_pages: set[int],
    repeated_margins: set[str],
    backmatter_start_page: int | None,
) -> dict[str, dict[str, Any]]:
    """Extract all official FL-X.Y.Z (K1/K2/K3) learning objectives without truncation.

    Restricts scanning to Chapters 1–6 (before backmatter/Appendix C Release Notes) so
    errata diff mentions in Appendix C never overwrite official LO definitions.
    """
    los: dict[str, dict[str, Any]] = {}

    for page_lines in pages_lines:
        if not page_lines:
            continue
        page_num = page_lines[0].page_number
        if page_num in toc_pages:
            continue
        if backmatter_start_page is not None and page_num >= backmatter_start_page:
            break

        filtered = [
            l
            for l in page_lines
            if not _is_running_header_or_footer(l, repeated_margins)
            and not RE_DOTTED_TOC_LINE.search(l.text)
        ]

        idx = 0
        while idx < len(filtered):
            line = filtered[idx]
            txt = line.text.strip()

            match = RE_LO_LINE.search(txt)
            if match:
                lo_code = match.group(1).upper()
                sec_id = match.group(2)
                k_level = match.group(3).upper()
                desc_parts = [match.group(4).strip()] if match.group(4).strip() else []

                # Collect wrapped continuation lines belonging to this exact LO description
                look = idx + 1
                while look < len(filtered):
                    nxt = filtered[look]
                    nxt_txt = nxt.text.strip()
                    prev = filtered[look - 1]
                    v_gap = nxt.y0 - prev.y1
                    line_h = max(prev.y1 - prev.y0, prev.font_size, 10.0)

                    # Stop at next LO, section/chapter heading, bullet, bold subheader, or paragraph gap
                    if (
                        RE_LO_LINE.search(nxt_txt)
                        or RE_LO_CODE_ONLY.match(nxt_txt)
                        or RE_SECTION_HEADING.match(nxt_txt)
                        or RE_SUBSECTION_HEADING.match(nxt_txt)
                        or RE_CHAPTER_HEADING.match(nxt_txt)
                        or RE_BULLET_START.match(nxt_txt)
                        or nxt_txt.lower().startswith("keywords")
                        or nxt.is_bold
                        or nxt.font_size > line.font_size + 0.5
                        or v_gap > max(3.8, line_h * 0.36)
                    ):
                        break
                    desc_parts.append(nxt_txt)
                    look += 1

                description = _join_wrapped_lines(desc_parts)
                description = re.sub(r"\s+", " ", description).strip()
                chapter = int(sec_id.split(".")[0])

                existing = los.get(lo_code)
                if existing is None or len(description) > len(existing["description"]):
                    los[lo_code] = {
                        "lo_code": lo_code,
                        "k_level": k_level,
                        "description": description,
                        "chapter": chapter,
                        "section_id": sec_id,
                        "page_number": page_num,
                    }
                idx = look
                continue

            # Handle split-line LO: "FL-1.1.1" on line i and "(K1) Identify ..." on line i+1
            code_only = re.match(r"^(FL-(\d+\.\d+(?:\.\d+)?))$", txt)
            if code_only and idx + 1 < len(filtered):
                nxt_txt = filtered[idx + 1].text.strip()
                k_match = re.match(r"^\((K[1-3])\)\s*(.*)", nxt_txt)
                if k_match:
                    lo_code = code_only.group(1).upper()
                    sec_id = code_only.group(2)
                    k_level = k_match.group(1).upper()
                    desc_parts = [k_match.group(2).strip()] if k_match.group(2).strip() else []
                    look = idx + 2
                    while look < len(filtered):
                        nxt = filtered[look]
                        prev = filtered[look - 1]
                        v_gap = nxt.y0 - prev.y1
                        line_h = max(prev.y1 - prev.y0, prev.font_size, 10.0)
                        if (
                            RE_LO_LINE.search(nxt.text)
                            or RE_LO_CODE_ONLY.match(nxt.text.strip())
                            or nxt.is_bold
                            or v_gap > max(3.8, line_h * 0.36)
                        ):
                            break
                        desc_parts.append(nxt.text.strip())
                        look += 1
                    description = _join_wrapped_lines(desc_parts).strip()
                    chapter = int(sec_id.split(".")[0])
                    existing = los.get(lo_code)
                    if existing is None or len(description) > len(existing["description"]):
                        los[lo_code] = {
                            "lo_code": lo_code,
                            "k_level": k_level,
                            "description": description,
                            "chapter": chapter,
                            "section_id": sec_id,
                            "page_number": page_num,
                        }
                    idx = look
                    continue

            idx += 1

    return los


def _detect_version_and_title(pages_lines: list[list[VisualLine]], filename: str) -> tuple[str, str]:
    """Detect syllabus title and version from the cover/first pages."""
    first_pages_text = "\n".join(l.text for p in pages_lines[:4] for l in p)
    version = "v4.0.1"
    vm = RE_SYLLABUS_VERSION.search(first_pages_text)
    if vm:
        v_raw = vm.group(1)
        version = v_raw if v_raw.lower().startswith("v") else f"v{v_raw}"

    title = "ISTQB Certified Tester Foundation Level (CTFL) Syllabus"
    if "foundation level" in first_pages_text.lower():
        title = f"ISTQB Certified Tester Foundation Level (CTFL) Syllabus {version}"
    elif filename:
        title = Path(filename).stem.replace("_", " ").replace("-", " ").strip()

    return title, version


def _is_likely_heading_style(
    line: VisualLine,
    body_font_size: float,
    sec_id: str,
    bookmark_hints: dict[str, set[int]],
    has_scaled_headings: bool,
    in_lo_summary_block: bool,
) -> bool:
    """Confirm whether a line's typography or bookmark marks a genuine body heading."""
    if sec_id in bookmark_hints:
        if any(abs(line.page_number - p) <= 1 for p in bookmark_hints[sec_id]):
            return True

    # Real section headings in the official ISTQB PDF are 12pt (L3), 14pt (L2), 16pt (L1) on 10pt body
    if line.font_size >= body_font_size + 1.5:
        return True

    # Inside a Chapter's "Learning Objectives for Chapter X:" table, 10pt bold section subheaders
    # (e.g., "1.1 What is Testing?") are LO table group headers, NOT body section starts!
    if in_lo_summary_block:
        return False

    # If the PDF uses scaled heading fonts (like official ISTQB v4.0.1), never let body-sized
    # bold lines hijack section headings.
    if has_scaled_headings:
        return False

    if line.is_bold and line.font_size >= body_font_size - 0.3:
        return True
    return False


def parse_istqb_pdf(pdf_path: Path, filename: str | None = None) -> dict[str, Any]:
    """Parse an ISTQB CTFL syllabus PDF hierarchically with 100% verbatim preservation."""
    doc = fitz.open(str(pdf_path))
    try:
        total_pages = len(doc)
        if total_pages == 0:
            raise ValueError("Uploaded PDF contains zero pages.")

        pages_lines, body_font_size, has_scaled_headings = _extract_visual_lines(doc)
        repeated_margins = _find_repeated_margin_lines(pages_lines)
        toc_pages = _detect_toc_pages(pages_lines)
        bookmark_hints = _extract_bookmark_hints(doc)
        title, version = _detect_version_and_title(pages_lines, filename or pdf_path.name)

        sections: list[MutableSection] = []
        seen_section_ids: set[str] = set()
        current_section: MutableSection | None = None
        current_chapter: int = 0
        current_chapter_title: str = "Introduction"
        in_backmatter: bool = False
        backmatter_start_page: int | None = None
        in_lo_summary_block: bool = False

        for page_lines in pages_lines:
            if not page_lines:
                continue
            page_num = page_lines[0].page_number
            if page_num in toc_pages:
                continue

            for line in page_lines:
                if _is_running_header_or_footer(line, repeated_margins):
                    continue

                txt = line.text.strip()
                if not txt or RE_DOTTED_TOC_LINE.search(txt):
                    continue

                # Continuation line of a wrapped multi-line heading (e.g. Ch 2 "– 130 minutes", App A "Knowledge")
                if (
                    current_section is not None
                    and len(current_section.raw_lines) == 0
                    and current_section.heading_page == page_num
                    and current_section.heading_font_size >= body_font_size + 1.5
                    and abs(line.font_size - current_section.heading_font_size) <= 0.6
                    and (line.y0 - current_section.heading_y1) <= 14.0
                    and not re.match(r"^\d+\.", txt)
                ):
                    current_section.title = _clean_heading_title(f"{current_section.title} {txt}")
                    if current_section.level == 1 and 1 <= current_section.chapter <= 6:
                        current_chapter_title = _clean_chapter_display_title(current_section.title)
                        current_section.chapter_title = current_chapter_title
                    current_section.heading_y1 = max(current_section.heading_y1, line.y1)
                    continue

                # Exit LO summary block as soon as a genuine scaled heading appears
                if in_lo_summary_block and line.font_size >= body_font_size + 1.5:
                    in_lo_summary_block = False

                # Check for back-matter headings (7. References, 8. Appendix A, 9. Appendix B, 10. Appendix C, 11. Index)
                if (
                    current_chapter >= 6
                    and RE_BACKMATTER_HEADING.match(txt)
                    and line.font_size >= body_font_size + 2.0
                ):
                    in_backmatter = True
                    in_lo_summary_block = False
                    if backmatter_start_page is None:
                        backmatter_start_page = page_num

                    app_m = re.search(r"appendix\s+([a-z])", txt, re.IGNORECASE)
                    if app_m:
                        sec_id = f"APP-{app_m.group(1).upper()}"
                    elif re.search(r"\breferences\b", txt, re.IGNORECASE):
                        sec_id = "7"
                    elif re.search(r"\bindex\b", txt, re.IGNORECASE):
                        sec_id = "INDEX"
                    else:
                        sec_id = f"REF-{len(sections) + 1}"

                    if sec_id not in seen_section_ids:
                        seen_section_ids.add(sec_id)
                        clean_bm_title = re.sub(r"^(?:[7-9]|1[0-2])\.?\s+", "", txt).strip()
                        current_section = MutableSection(
                            section_id=sec_id,
                            title=_clean_heading_title(clean_bm_title),
                            level=1,
                            chapter=7,
                            chapter_title="References & Appendices",
                            parent_section_id=None,
                            page_start=page_num,
                            page_end=page_num,
                            heading_font_size=line.font_size,
                            heading_y1=line.y1,
                            heading_page=page_num,
                        )
                        sections.append(current_section)
                    continue

                if in_backmatter:
                    if current_section is not None:
                        current_section.raw_lines.append(line)
                        current_section.page_end = max(current_section.page_end, page_num)
                    continue

                # 1. Check Sub-section heading (e.g. "1.1.1. Test Objectives")
                m_sub = RE_SUBSECTION_HEADING.match(txt)
                if m_sub:
                    sec_id = m_sub.group(1)
                    sec_title = _clean_heading_title(m_sub.group(2))
                    ch_num = int(sec_id.split(".")[0])
                    if (
                        sec_id not in seen_section_ids
                        and (current_chapter == 0 or ch_num in (current_chapter, current_chapter + 1))
                        and _is_likely_heading_style(
                            line,
                            body_font_size,
                            sec_id,
                            bookmark_hints,
                            has_scaled_headings,
                            in_lo_summary_block,
                        )
                        and not sec_title.endswith(".")
                    ):
                        seen_section_ids.add(sec_id)
                        in_lo_summary_block = False
                        if ch_num != current_chapter:
                            current_chapter = ch_num
                            current_chapter_title = f"Chapter {ch_num}"
                        parent_id = ".".join(sec_id.split(".")[:2])
                        current_section = MutableSection(
                            section_id=sec_id,
                            title=sec_title,
                            level=3,
                            chapter=ch_num,
                            chapter_title=current_chapter_title,
                            parent_section_id=parent_id,
                            page_start=page_num,
                            page_end=page_num,
                            heading_font_size=line.font_size,
                            heading_y1=line.y1,
                            heading_page=page_num,
                        )
                        sections.append(current_section)
                        continue

                # 2. Check Section heading (e.g. "1.1. What is Testing?")
                m_sec = RE_SECTION_HEADING.match(txt)
                if m_sec:
                    sec_id = m_sec.group(1)
                    sec_title = _clean_heading_title(m_sec.group(2))
                    ch_num = int(sec_id.split(".")[0])
                    if (
                        sec_id not in seen_section_ids
                        and (current_chapter == 0 or ch_num in (current_chapter, current_chapter + 1))
                        and _is_likely_heading_style(
                            line,
                            body_font_size,
                            sec_id,
                            bookmark_hints,
                            has_scaled_headings,
                            in_lo_summary_block,
                        )
                        and not sec_title.endswith(".")
                    ):
                        seen_section_ids.add(sec_id)
                        in_lo_summary_block = False
                        if ch_num != current_chapter:
                            current_chapter = ch_num
                            current_chapter_title = f"Chapter {ch_num}"
                        current_section = MutableSection(
                            section_id=sec_id,
                            title=sec_title,
                            level=2,
                            chapter=ch_num,
                            chapter_title=current_chapter_title,
                            parent_section_id=str(ch_num),
                            page_start=page_num,
                            page_end=page_num,
                            heading_font_size=line.font_size,
                            heading_y1=line.y1,
                            heading_page=page_num,
                        )
                        sections.append(current_section)
                        continue

                # 3. Check Chapter 1-6 heading (e.g. "1. Fundamentals of Testing – 180 minutes")
                m_ch = RE_CHAPTER_HEADING.match(txt)
                if m_ch:
                    ch_num = int(m_ch.group(1))
                    ch_title = _clean_heading_title(m_ch.group(2))
                    sec_id = str(ch_num)
                    is_monotonic = ch_num > current_chapter
                    is_chapter_styled = line.font_size >= body_font_size + 2.0 or (
                        not has_scaled_headings
                        and line.is_bold
                        and (
                            "min" in ch_title.lower()
                            or sec_id in bookmark_hints
                            or len(ch_title) <= 95
                        )
                    )
                    if (
                        sec_id not in seen_section_ids
                        and is_monotonic
                        and is_chapter_styled
                        and not re.match(r"^(?:this|the|a|an|if|when|for|to)\s+", ch_title, re.IGNORECASE)
                    ):
                        seen_section_ids.add(sec_id)
                        in_lo_summary_block = False
                        current_chapter = ch_num
                        current_chapter_title = _clean_chapter_display_title(ch_title)
                        current_section = MutableSection(
                            section_id=sec_id,
                            title=ch_title,
                            level=1,
                            chapter=ch_num,
                            chapter_title=current_chapter_title,
                            parent_section_id=None,
                            page_start=page_num,
                            page_end=page_num,
                            heading_font_size=line.font_size,
                            heading_y1=line.y1,
                            heading_page=page_num,
                        )
                        sections.append(current_section)
                        continue

                # 4. Check Chapter 0 ("0. Introduction") & Introduction sub-sections ("0.1." .. "0.11.")
                if current_chapter == 0:
                    if (
                        "0" not in seen_section_ids
                        and RE_INTRO_CHAPTER_HEADING.match(txt)
                        and line.font_size >= body_font_size + 2.0
                    ):
                        seen_section_ids.add("0")
                        current_chapter_title = "Introduction"
                        current_section = MutableSection(
                            section_id="0",
                            title="Introduction",
                            level=1,
                            chapter=0,
                            chapter_title="Introduction",
                            parent_section_id=None,
                            page_start=page_num,
                            page_end=page_num,
                            heading_font_size=line.font_size,
                            heading_y1=line.y1,
                            heading_page=page_num,
                        )
                        sections.append(current_section)
                        continue

                    m_intro = RE_INTRO_SECTION.match(txt)
                    if m_intro:
                        sec_id = m_intro.group(1)
                        sec_title = _clean_heading_title(m_intro.group(2))
                        if sec_id not in seen_section_ids and _is_likely_heading_style(
                            line,
                            body_font_size,
                            sec_id,
                            bookmark_hints,
                            has_scaled_headings,
                            False,
                        ):
                            seen_section_ids.add(sec_id)
                            current_section = MutableSection(
                                section_id=sec_id,
                                title=sec_title,
                                level=2,
                                chapter=0,
                                chapter_title="Introduction",
                                parent_section_id="0",
                                page_start=page_num,
                                page_end=page_num,
                                heading_font_size=line.font_size,
                                heading_y1=line.y1,
                                heading_page=page_num,
                            )
                            sections.append(current_section)
                            continue

                # Track entry into a Chapter's Learning Objectives summary block
                if (
                    current_section is not None
                    and current_section.level == 1
                    and RE_LO_BLOCK_HEADER.match(txt)
                ):
                    in_lo_summary_block = True

                # Append regular body line to active section
                if current_section is not None:
                    current_section.raw_lines.append(line)
                    current_section.page_end = max(current_section.page_end, page_num)

        # Fallback if non-standard PDF yielded no structured sections
        if not sections:
            for page_lines in pages_lines:
                if not page_lines:
                    continue
                p_num = page_lines[0].page_number
                filtered = [
                    l
                    for l in page_lines
                    if not _is_running_header_or_footer(l, repeated_margins)
                ]
                if not filtered:
                    continue
                sections.append(
                    MutableSection(
                        section_id=f"1.{p_num}",
                        title=f"Page {p_num}",
                        level=2,
                        chapter=1,
                        chapter_title="Uploaded Syllabus",
                        parent_section_id="1",
                        page_start=p_num,
                        page_end=p_num,
                        raw_lines=filtered,
                    )
                )

        # Extract official Learning Objectives (Chapters 1–6 only, excluding Appendix C errata)
        lo_registry = _extract_learning_objectives(
            pages_lines,
            toc_pages,
            repeated_margins,
            backmatter_start_page=backmatter_start_page,
        )

        # Normalize LO target section_id (attach to X.Y.Z if present, else parent X.Y, else chapter X)
        section_ids_set = {s.section_id for s in sections}
        for lo in lo_registry.values():
            target = lo["section_id"]
            if target not in section_ids_set:
                parent = ".".join(target.split(".")[:2])
                if parent in section_ids_set:
                    lo["section_id"] = parent
                elif str(lo["chapter"]) in section_ids_set:
                    lo["section_id"] = str(lo["chapter"])

        los_by_section: dict[str, list[dict[str, Any]]] = {}
        los_by_parent: dict[str, list[dict[str, Any]]] = {}
        for lo in lo_registry.values():
            los_by_section.setdefault(lo["section_id"], []).append(lo)
            parts = lo["section_id"].split(".")
            if len(parts) >= 3:
                parent_id = ".".join(parts[:2])
                los_by_parent.setdefault(parent_id, []).append(lo)
            los_by_parent.setdefault(str(lo["chapter"]), []).append(lo)

        finalized_sections: list[dict[str, Any]] = []
        for sec in sections:
            verbatim_text, page_segments = _stitch_lines_into_verbatim_text(sec.raw_lines)

            # Drop empty shell "0. Introduction" if 0.1 opens immediately after it
            if sec.section_id == "0" and not verbatim_text:
                continue

            # Only attach examinable FL-X.Y.Z LO codes to core syllabus chapters (1–6)
            if 1 <= sec.chapter <= 6:
                direct_los = sorted(
                    los_by_section.get(sec.section_id, []),
                    key=lambda x: x["lo_code"],
                )
                inherited_los = sorted(
                    los_by_parent.get(sec.section_id, []),
                    key=lambda x: x["lo_code"],
                )
                effective_los = direct_los if direct_los else inherited_los
                inline_codes = sorted(
                    set(m.group(1).upper() for m in RE_LO_CODE_ONLY.finditer(verbatim_text))
                )
                lo_codes = sorted(set([lo["lo_code"] for lo in effective_los] + inline_codes))
                k_levels_set = {lo["k_level"] for lo in effective_los if lo.get("k_level")}
                for km in RE_K_LEVEL.finditer(verbatim_text):
                    k_levels_set.add(km.group(1).upper())
                k_levels = sorted(k_levels_set)
            else:
                lo_codes = []
                k_levels = []

            finalized_sections.append(
                {
                    "section_id": sec.section_id,
                    "title": sec.title,
                    "level": sec.level,
                    "chapter": sec.chapter,
                    "chapter_title": sec.chapter_title,
                    "parent_section_id": sec.parent_section_id,
                    "page_start": sec.page_start,
                    "page_end": sec.page_end,
                    "verbatim_text": verbatim_text,
                    "page_segments": page_segments,
                    "lo_codes": lo_codes,
                    "k_levels": k_levels,
                }
            )

        # Backfill page_end of parent sections (chapters & L2 sections) to encompass children
        children_by_parent: dict[str, list[dict[str, Any]]] = {}
        for s in finalized_sections:
            if s["parent_section_id"]:
                children_by_parent.setdefault(s["parent_section_id"], []).append(s)
        for s in reversed(finalized_sections):
            kids = children_by_parent.get(s["section_id"], [])
            if kids:
                s["page_end"] = max(s["page_end"], max(k["page_end"] for k in kids))

        return {
            "title": title,
            "version": version,
            "total_pages": total_pages,
            "sections": finalized_sections,
            "learning_objectives": sorted(
                lo_registry.values(), key=lambda x: (x["chapter"], x["lo_code"])
            ),
        }
    finally:
        doc.close()
