"""Isolated PyMuPDF (fitz) parser for official ASTQB & ISTQB CTFL v4.0.1 Sample Exam PDFs.

Supports paired Questions PDF + Answers PDF across both major official formats:
- ISTQB Sample Exams A–D (e.g., "Question #1 (1 Point)", "a) ... d)/e)", table-based Answers PDF)
- ASTQB Sample Exams 3 & 4 (e.g., "1. ...", "a./A. ... d./D./e.", prose Answers PDF repeating
  each question + options followed by rationale like "C is correct..." and "FL-X.Y.Z (K1)")
- Both single-choice (A–D) and 5-option / multi-select ("Select TWO options", e.g., A–E with
  answers like "A, C" or "B and D").

Also renders exact PDF pages as PNG bytes for viewing K3 tables, decision tables,
and state transition diagrams accurately in the frontend.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF


ALL_OPTION_KEYS = ("A", "B", "C", "D", "E")
BASE_OPTION_KEYS = ("A", "B", "C", "D")

# Running header/footer boilerplate patterns common in ISTQB & ASTQB sample exam PDFs
_RE_BOILERPLATE = re.compile(
    r"(?i)^("
    r"certified\s+tester.*|"
    r"foundation\s+level.*|"
    r"sample\s+exam\s*[–—\-]?\s*(?:questions|answers|set\s+[a-d]|#\d+).*|"
    r"(?:astqb|istqb)\s*®?\s*(?:foundation\s+level.*|sample\s+exam.*)?|"
    r"american\s+software\s+testing\s+qualifications\s+board.*|"
    r"copyright\s+astqb.*|"
    r"all\s+rights\s+reserved\.?|"
    r"\d+\s+questions,\s+\d+\s+points\.?|"
    r"(?:version|v)\s*\d+\.\d+(?:\.\d+)?(?:\s+page\s+\d+\s+of\s+\d+)?.*|"
    r"page\s+\d+\s+of\s+\d+.*|"
    r"-\s*\d+\s*-|"
    r"©.*(?:international\s+software\s+testing|istqb|astqb).*|"
    r"\d{4}-\d{2}-\d{2}|"
    r"\d+"
    r")$"
)

# Explicit ASTQB/ISTQB running lines that should be stripped anywhere on a page
_RE_ALWAYS_STRIP_LINE = re.compile(
    r"(?i)^("
    r"copyright\s+astqb,?\s*|"
    r"all\s+rights\s+reserved\.?|"
    r"-\s*\d+\s*-|"
    r"istqb\s+foundation\s+level\s+v?[\d.]+\s+sample\s+exam\s+#?\d+\s+(?:answers|questions)|"
    r"\d+\s+questions,\s+\d+\s+points\.?"
    r")$"
)

# Explicit question header: "Question #1 (1 Point)", "Question 1", "Q1.", "Question #12:"
_RE_EXPLICIT_Q_HEADER = re.compile(
    r"^(?:Question|Q)\s*#?\s*(\d{1,2})\b(?:\s*\(\s*\d+\s*Points?\s*\))?[\s:.\-–—]*(.*)$",
    re.IGNORECASE,
)

# Numbered question header (ASTQB style): "1. Which of the following...", "#36. ...", or bare "1."
_RE_NUMBERED_Q_HEADER = re.compile(r"^#?(\d{1,2})[.)](?:\s+(.*)|\s*)$")

# Option line start: "a) ...", "A. ...", "(b) ...", "e) ...", "E. ..." (avoids matching "e.g.")
_RE_OPTION_LINE = re.compile(r"^\s*\(?([A-Ea-e])(?:\)\s*|\.(?:\s+|$))(.*)$")

# Trailing exam prompt lines inside a question block
_RE_SELECT_ONE = re.compile(
    r"^(?:Select\s+(?:ONE|1)\s+options?\.?|Choose\s+(?:one|the\s+best)\s+(?:option|answer)\.?)$",
    re.IGNORECASE,
)
_RE_SELECT_TWO = re.compile(
    r"(?i)\b(?:select|choose|pick|identify)\s+(?:TWO|2)\s+(?:options?|answers?|choices?)\b|"
    r"\bwhich\s+TWO\b"
)

# Learning Objective & K-Level patterns (tolerant of line wraps like "FL-\n5.1.5" or spaces like "FL 1.1.2")
_RE_LO_CODE = re.compile(r"\bFL(?:\s*[-–—]\s*|\s+)(\d+\.\d+(?:\.\d+)?)\b", re.IGNORECASE)
_RE_SYLLABUS_REF_LO = re.compile(
    r"(?i)(?:syllabus\s*(?:ref(?:erence)?|section)|lo)\s*[:#\-]?\s*(\d+\.\d+\.\d+)\b"
)
_RE_K_LEVEL = re.compile(r"\b(K[1-3])\b", re.IGNORECASE)

# Answer extraction patterns (supports single A-E AND multi-select "A, C", "B and D", etc.)
_RE_EXPLICIT_MULTI_ANSWER = re.compile(
    r"(?i)\b(?:correct\s+answers?|answers?|key)\s*(?:are\b|is\b|[:\-–—])\s*"
    r"(?:options?\s+)?\(?([A-E])\)?\s*(?:,|and|&|/)\s*\(?([A-E])\)?(?:\b|[).])"
)
_RE_EXPLICIT_SINGLE_ANSWER_PUNCT = re.compile(
    r"(?i)\b(?:correct\s+answer|answer|key)\s*[:\-–—]\s*(?:option\s+)?\(?([A-E])\)?(?=\b|[).])"
)
_RE_EXPLICIT_SINGLE_ANSWER_IS = re.compile(
    r"(?i)\b(?:correct\s+answer|answer|key)\s+is\s+(?:option\s+)?\(?([A-E])\)?"
    r"(?=\s*(?:$|[).,:;\-–—(\n]|because\b|since\b|per\b))"
)
_RE_INLINE_NUM_MULTI_ANSWER = re.compile(
    r"^(?:(?:Question|Q|Answer)\s*#?\s*)?(\d{1,2})[.):\-\s]+"
    r"\(?([A-E])\)?\s*(?:,|and|&|/)\s*\(?([A-E])\)?(?=\s*(?:$|[).:\-–—(]|FL-|K[1-3]))",
    re.IGNORECASE,
)
_RE_INLINE_NUM_SINGLE_ANSWER = re.compile(
    r"^(?:(?:Question|Q|Answer)\s*#?\s*)?(\d{1,2})[.):\-\s]+"
    r"\(?([A-E])\)?(?=\s*(?:$|[).:\-–—(]|FL-|K[1-3]))",
    re.IGNORECASE,
)
# Positive rationale statements:
#   "A and C are correct", "a) and c) are correct", "B, D are correct"
_RE_RATIONALE_MULTI_CORRECT = re.compile(
    r"(?im)(?:^|[.!?]\s+)(?:options?\s+)?\(?([A-E])\)?\s*(?:,|and|&)\s*\(?([A-E])\)?\s+"
    r"are\s+(?:the\s+)?(?:both\s+)?correct\b"
)
#   "C is correct per the syllabus.", "a) Is correct.", "a is correct.", "Option B is the correct answer"
_RE_RATIONALE_SINGLE_CORRECT = re.compile(
    r"(?im)(?:^|[.!?]\s+)(?:option\s+)?\(?([A-E])\)?\s+is\s+(?:the\s+)?correct\b"
)
#   "a) Correct." / "b) Correct:"
_RE_RATIONALE_PAREN_CORRECT = re.compile(
    r"(?im)^\s*\(?([A-E])\)\s*correct\b"
)
#   ASTQB direct-assertion style (e.g. Q33: "D is a project risk. The other three are product risks.")
_RE_RATIONALE_DIRECT_ASSERTION = re.compile(
    r"(?m)^\s*([A-E])\s+is\s+(?!not\b|incorrect\b|wrong\b|false\b|invalid\b|untrue\b)"
)
# Rationale start detector (used to strip repeated question + options in ASTQB Answers PDFs)
_RE_RATIONALE_START_LINE = re.compile(
    r"^(?:"
    r"(?i:(?:option\s+)?\(?[A-E]\)?\s+is\s+(?:the\s+)?(?:correct|not\s+correct|incorrect)\b)|"
    r"(?i:(?:options?\s+)?\(?[A-E]\)?\s*(?:,|and|&)\s*\(?[A-E]\)?\s+are\s+(?:the\s+)?(?:both\s+)?(?:correct|not\s+correct|incorrect)\b)|"
    r"(?i:(?:correct\s+answers?|answers?|explanation|rationale)\s*[:\-])|"
    r"[A-E]\s+is\s+(?:a|an|the)\s+"
    r")"
)


@dataclass
class _LineItem:
    page_number: int
    text: str
    y0: float
    y1: float
    x0: float
    page_height: float


def normalize_option_letters(raw: str | list[str] | None) -> list[str]:
    """Normalize option letter input ('b', 'A, C', ['c', 'a']) into sorted unique A-E list."""
    if raw is None:
        return []
    if isinstance(raw, list):
        tokens = [str(item).strip().upper() for item in raw]
    else:
        s = str(raw).strip().upper()
        if not s:
            return []
        # Split on comma, 'AND', '&', '/', ';', or whitespace
        tokens = re.split(r"[\s,;&/]+|\bAND\b", s)

    found: list[str] = []
    for tok in tokens:
        clean = tok.strip("().:[] ")
        if clean in ALL_OPTION_KEYS and clean not in found:
            found.append(clean)
    found.sort(key=lambda ch: ALL_OPTION_KEYS.index(ch))
    return found


def format_option_letters(letters: list[str]) -> str:
    """Format canonical sorted option letters as 'B' or 'A, C'."""
    norm = normalize_option_letters(letters)
    return ", ".join(norm)


def _extract_clean_lines(doc: fitz.Document) -> list[_LineItem]:
    """Extract visually ordered lines across all pages while stripping running headers/footers."""
    all_lines: list[_LineItem] = []

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        page_num = page_idx + 1
        page_height = float(page.rect.height) or 792.0
        text_dict = page.get_text("dict", sort=True)

        spans: list[dict[str, Any]] = []
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = span.get("text", "")
                    if not txt or not txt.strip():
                        continue
                    bbox = span.get("bbox", [0, 0, 0, 0])
                    origin = span.get("origin", [bbox[0], bbox[3]])
                    spans.append(
                        {
                            "text": txt,
                            "x0": float(bbox[0]),
                            "y0": float(bbox[1]),
                            "x1": float(bbox[2]),
                            "y1": float(bbox[3]),
                            "origin_y": float(origin[1]),
                            "size": float(span.get("size", 10.0)),
                        }
                    )

        spans.sort(key=lambda s: (round(s["origin_y"], 1), s["x0"]))

        clusters: list[list[dict[str, Any]]] = []
        for sp in spans:
            if not clusters:
                clusters.append([sp])
                continue
            ref = clusters[-1][0]
            if abs(sp["origin_y"] - ref["origin_y"]) <= max(
                3.2, 0.30 * min(sp["size"], ref["size"])
            ):
                clusters[-1].append(sp)
            else:
                clusters.append([sp])

        for cluster in clusters:
            cluster.sort(key=lambda s: s["x0"])
            pieces: list[str] = []
            prev_x1: float | None = None
            for sp in cluster:
                txt = sp["text"]
                if prev_x1 is not None and (sp["x0"] - prev_x1) > 1.8:
                    if pieces and not pieces[-1].endswith(" ") and not txt.startswith(" "):
                        pieces.append(" ")
                pieces.append(txt)
                prev_x1 = sp["x1"]

            joined = re.sub(r"[ \t]+", " ", "".join(pieces)).strip()
            if not joined:
                continue

            if _RE_ALWAYS_STRIP_LINE.match(joined):
                continue

            y0 = min(s["y0"] for s in cluster)
            y1 = max(s["y1"] for s in cluster)
            x0 = min(s["x0"] for s in cluster)

            # Skip top/bottom running headers & footers
            in_margin = y0 < max(90.0, page_height * 0.115) or y0 > min(
                page_height - 96.0, page_height * 0.875
            )
            if in_margin and _RE_BOILERPLATE.match(joined):
                continue
            if in_margin and re.search(r"(?i)\bpage\s+\d+\s+of\s+\d+\b", joined):
                continue

            all_lines.append(
                _LineItem(
                    page_number=page_num,
                    text=joined,
                    y0=y0,
                    y1=y1,
                    x0=x0,
                    page_height=page_height,
                )
            )

    return all_lines


def _extract_lo_and_k(text: str) -> tuple[str, str]:
    """Extract normalized FL-X.Y.Z LO code (tolerant of line wraps) and K1-K3 level."""
    lo_code = ""
    lo_m = _RE_LO_CODE.search(text)
    if lo_m:
        lo_code = f"FL-{lo_m.group(1)}"
    else:
        ref_m = _RE_SYLLABUS_REF_LO.search(text)
        if ref_m:
            lo_code = f"FL-{ref_m.group(1)}"

    k_level = ""
    k_m = _RE_K_LEVEL.search(text)
    if k_m:
        k_level = k_m.group(1).upper()

    return lo_code, k_level


def _page_has_content_image(page: fitz.Page) -> bool:
    """Return True if the page embeds a non-logo raster image (e.g., decision table or diagram)."""
    for img in page.get_images(full=True):
        width, height = int(img[2]), int(img[3])
        if width >= 200 and height >= 100:
            return True
    return False


def _parse_single_question_block(
    question_number: int,
    page_number: int,
    lines: list[str] | list[tuple[int, str]],
    pages_with_images: set[int] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Split a question block's lines into stem, options (A-D or A-E), and metadata."""
    warnings: list[str] = []
    normalized_items: list[tuple[int, str]] = []
    for entry in lines:
        if isinstance(entry, tuple):
            pg, raw_txt = entry
            txt = raw_txt.strip()
            if txt:
                normalized_items.append((int(pg), txt))
        else:
            txt = entry.strip()
            if txt:
                normalized_items.append((page_number, txt))

    cleaned_lines = [txt for _, txt in normalized_items]
    line_pages = [pg for pg, _ in normalized_items]
    page_numbers = sorted(set(line_pages) | {page_number})

    # Find ordered option markers A -> B -> C -> D (-> optional E)
    option_starts: list[tuple[int, str, str, int]] = []
    expected_idx = 0

    for idx, (pg, line) in enumerate(normalized_items):
        m = _RE_OPTION_LINE.match(line)
        if not m:
            continue
        letter = m.group(1).upper()
        rest = m.group(2).strip()
        if expected_idx < len(ALL_OPTION_KEYS) and letter == ALL_OPTION_KEYS[expected_idx]:
            option_starts.append((idx, letter, rest, pg))
            expected_idx += 1
        elif letter == "A" and expected_idx < 4:
            # Restart candidate option sequence if a stray "a)" appeared earlier in the stem
            option_starts = [(idx, letter, rest, pg)]
            expected_idx = 1

    # Fallback: accept whatever A-E markers exist if fewer than 2 were in strict order
    if len(option_starts) < 2:
        option_starts = []
        seen_letters: set[str] = set()
        for idx, (pg, line) in enumerate(normalized_items):
            m = _RE_OPTION_LINE.match(line)
            if m:
                letter = m.group(1).upper()
                if letter not in seen_letters:
                    seen_letters.add(letter)
                    option_starts.append((idx, letter, m.group(2).strip(), pg))

    if option_starts:
        first_opt_idx = option_starts[0][0]
        stem_lines = [
            l for l in cleaned_lines[:first_opt_idx] if not _RE_SELECT_ONE.match(l)
        ]
    else:
        stem_lines = [l for l in cleaned_lines if not _RE_SELECT_ONE.match(l)]

    options: dict[str, str] = {}
    option_pages: dict[str, int] = {}
    for pos, (start_idx, letter, first_text, opt_pg) in enumerate(option_starts):
        option_pages[letter] = opt_pg
        end_idx = (
            option_starts[pos + 1][0]
            if (pos + 1) < len(option_starts)
            else len(cleaned_lines)
        )
        opt_parts = [first_text] if first_text else []
        for cont in cleaned_lines[start_idx + 1 : end_idx]:
            if _RE_SELECT_ONE.match(cont) or re.match(
                r"^Select\s+TWO\s+options?\.?$", cont, re.IGNORECASE
            ):
                break
            opt_parts.append(cont)
        options[letter] = re.sub(r"\s+", " ", " ".join(opt_parts)).strip()

    has_option_e = "E" in options and bool(options["E"])
    expected_keys = ALL_OPTION_KEYS if has_option_e else BASE_OPTION_KEYS

    missing_opts = [k for k in expected_keys if not options.get(k)]
    has_graphical_options = False
    if missing_opts:
        img_pages = pages_with_images or set()
        has_graphical_options = any(pg in img_pages for pg in page_numbers)
        for k in missing_opts:
            opt_pg = option_pages.get(k)
            if has_graphical_options and opt_pg is not None:
                options[k] = f"Option {k} (see original PDF page {opt_pg})"
            else:
                options[k] = f"Option {k} (see original PDF page)"
        if not has_graphical_options:
            warnings.append(
                f"Question #{question_number} (p. {page_number}): option(s) {', '.join(missing_opts)} "
                "could not be extracted as plain text (may be graphical/table-based)."
            )

    full_block_text = "\n".join(cleaned_lines)
    lo_code, k_level = _extract_lo_and_k(full_block_text)
    stem = "\n".join(stem_lines).strip()
    if not stem:
        stem = f"Question #{question_number} (see original PDF page {page_number})"
        warnings.append(
            f"Question #{question_number} (p. {page_number}): stem text was empty."
        )

    select_count = 2 if _RE_SELECT_TWO.search(full_block_text) else 1

    return (
        {
            "question_number": question_number,
            "stem": stem,
            "options": {k: options[k] for k in expected_keys},
            "page_number": page_number,
            "page_numbers": page_numbers,
            "has_graphical_options": has_graphical_options,
            "lo_code": lo_code,
            "k_level": k_level,
            "select_count": select_count,
        },
        warnings,
    )


def parse_questions_pdf(pdf_path: Path) -> tuple[dict[int, dict[str, Any]], int, list[str]]:
    """Parse an ISTQB or ASTQB Questions PDF into a map keyed by question_number."""
    doc = fitz.open(str(pdf_path))
    try:
        total_pages = len(doc)
        if total_pages == 0:
            raise ValueError("Questions PDF contains zero pages.")

        pages_with_images = {
            idx + 1 for idx in range(total_pages) if _page_has_content_image(doc[idx])
        }
        lines = _extract_clean_lines(doc)
        warnings: list[str] = []

        # Pass 1: Detect explicit "Question #N" / "Question N" headers (ISTQB A-D & labeled ASTQB)
        explicit_starts: list[tuple[int, int, str]] = []
        seen_explicit: set[int] = set()
        for idx, item in enumerate(lines):
            m = _RE_EXPLICIT_Q_HEADER.match(item.text)
            if not m:
                continue
            q_num = int(m.group(1))
            if re.search(r"\.{3,}\s*\d+$", item.text):
                continue
            if 1 <= q_num <= 60 and q_num not in seen_explicit:
                if not explicit_starts or q_num > explicit_starts[-1][1]:
                    seen_explicit.add(q_num)
                    explicit_starts.append((idx, q_num, m.group(2).strip()))

        starts = explicit_starts

        # Pass 2: Fallback to ASTQB-style numbered headings ("1. ...", "2. ...", "#36. ...") with monotonic progression
        if len(starts) < 2:
            numbered_starts: list[tuple[int, int, str]] = []
            expected_q = 1
            for idx, item in enumerate(lines):
                if re.search(r"\.{3,}\s*\d+$", item.text):
                    continue
                m = _RE_NUMBERED_Q_HEADER.match(item.text)
                if not m:
                    continue
                q_num = int(m.group(1))
                rest = (m.group(2) or "").strip()
                if q_num == expected_q or (
                    expected_q > 1
                    and expected_q < q_num <= expected_q + 2
                    and item.x0 <= 95.0
                ):
                    lookahead_text = "\n".join(l.text for l in lines[idx + 1 : idx + 32])
                    has_options_ahead = bool(
                        re.search(r"(?m)^\s*\(?[Aa]\s*[).]", lookahead_text)
                        and re.search(r"(?m)^\s*\(?[Bb]\s*[).]", lookahead_text)
                    )
                    if has_options_ahead or (
                        numbered_starts
                        and abs(item.x0 - lines[numbered_starts[0][0]].x0) <= 18.0
                    ):
                        numbered_starts.append((idx, q_num, rest))
                        expected_q = q_num + 1
            if len(numbered_starts) >= len(starts):
                starts = numbered_starts

        questions: dict[int, dict[str, Any]] = {}
        for pos, (start_idx, q_num, remainder) in enumerate(starts):
            end_idx = starts[pos + 1][0] if (pos + 1) < len(starts) else len(lines)
            page_num = lines[start_idx].page_number
            block_items: list[tuple[int, str]] = []
            if remainder:
                block_items.append((page_num, remainder))
            for item in lines[start_idx + 1 : end_idx]:
                if pos == len(starts) - 1 and re.match(
                    r"^(?:Appendix\b|End\s+of\s+(?:Sample\s+)?Exam\b)",
                    item.text,
                    re.IGNORECASE,
                ):
                    break
                block_items.append((item.page_number, item.text))

            q_record, q_warnings = _parse_single_question_block(
                q_num, page_num, block_items, pages_with_images=pages_with_images
            )
            questions[q_num] = q_record
            warnings.extend(q_warnings)

        return questions, total_pages, warnings
    finally:
        doc.close()


def _extract_correct_options_from_cell(raw_ans: str) -> list[str]:
    """Extract 1 or 2 canonical uppercase option letters (A-E) from an answer table cell."""
    cleaned = re.sub(r"\s+", " ", (raw_ans or "")).strip().upper()
    if not cleaned:
        return []
    # Match multi-select cells like "A, C", "B AND D", "A / E", "A C"
    if re.match(r"^\(?[A-E]\)?(?:\s*(?:,|AND|&|/|;|\s)\s*\(?[A-E]\)?){0,2}$", cleaned):
        return normalize_option_letters(cleaned)
    m_multi = re.search(r"\(?([A-E])\)?\s*(?:,|AND|&|/)\s*\(?([A-E])\)?", cleaned)
    if m_multi:
        return normalize_option_letters([m_multi.group(1), m_multi.group(2)])
    m_single = re.match(r"^\(?([A-E])\)?(?:[\s.,;:/]|$)", cleaned)
    if m_single:
        return [m_single.group(1)]
    m_any = re.search(r"\b([A-E])\b", cleaned)
    if m_any:
        return [m_any.group(1)]
    return []


def _extract_correct_options_from_rationale(rationale_text: str, first_line: str = "") -> list[str]:
    """Extract canonical correct option(s) (A-E, single or multi-select) from prose rationale."""
    if not rationale_text and not first_line:
        return []

    # 1. Explicit "Correct Answers: A, C" / "Answers: B and D"
    m_exp_multi = _RE_EXPLICIT_MULTI_ANSWER.search(rationale_text)
    if m_exp_multi:
        return normalize_option_letters([m_exp_multi.group(1), m_exp_multi.group(2)])

    # 2. Explicit "Correct Answer: B" / "Answer: C" / "Correct answer is B."
    m_exp_single = _RE_EXPLICIT_SINGLE_ANSWER_PUNCT.search(
        rationale_text
    ) or _RE_EXPLICIT_SINGLE_ANSWER_IS.search(rationale_text)
    if m_exp_single:
        return [m_exp_single.group(1).upper()]

    # 3. Multi-select rationale phrase: "A and C are correct" / "a) and c) are correct"
    m_rat_multi = _RE_RATIONALE_MULTI_CORRECT.search(rationale_text)
    if m_rat_multi:
        return normalize_option_letters([m_rat_multi.group(1), m_rat_multi.group(2)])

    # 4. Single or multiple individual positive statements: "C is correct...", "a) Is correct."
    positive_letters: list[str] = []
    for m in _RE_RATIONALE_SINGLE_CORRECT.finditer(rationale_text):
        letter = m.group(1).upper()
        if letter not in positive_letters:
            positive_letters.append(letter)
    for m in _RE_RATIONALE_PAREN_CORRECT.finditer(rationale_text):
        letter = m.group(1).upper()
        if letter not in positive_letters:
            positive_letters.append(letter)
    if positive_letters:
        return normalize_option_letters(positive_letters)

    # 5. Inline numbered header: "1. A, C" or "1. B" (strictly bounded so "30. A metric..." never matches)
    if first_line:
        m_in_multi = _RE_INLINE_NUM_MULTI_ANSWER.match(first_line)
        if m_in_multi:
            return normalize_option_letters([m_in_multi.group(2), m_in_multi.group(3)])
        m_in_single = _RE_INLINE_NUM_SINGLE_ANSWER.match(first_line)
        if m_in_single:
            return [m_in_single.group(2).upper()]

    # 6. ASTQB direct-assertion fallback (e.g., "D is a project risk. The other three are product risks.")
    m_direct = _RE_RATIONALE_DIRECT_ASSERTION.search(rationale_text)
    if m_direct:
        return [m_direct.group(1).upper()]

    return []


def _split_astqb_rationale_lines(block_items: list[_LineItem], remainder: str) -> list[str]:
    """Strip repeated question stem + repeated options (a.-d./e.) from an ASTQB answer block."""
    items: list[tuple[str, float | None, float | None]] = []
    if remainder:
        items.append((remainder.strip(), None, None))
    for li in block_items:
        txt = li.text.strip()
        if txt:
            items.append((txt, li.y0, li.y1))

    if not items:
        return []

    # Check if this answer block repeats options a. -> b. -> c. -> d. (and optional e.)
    opt_indices: list[tuple[int, str]] = []
    expected_idx = 0
    for i, (txt, _y0, _y1) in enumerate(items):
        m = _RE_OPTION_LINE.match(txt)
        if not m:
            continue
        letter = m.group(1).upper()
        # Distinguish repeated option line ("a. Gaining confidence") from rationale ("a) Is correct.")
        rest = m.group(2).strip()
        if re.match(r"^(?:is\s+(?:not\s+)?correct|is\s+incorrect|correct|incorrect)\b", rest, re.IGNORECASE):
            continue
        if expected_idx < len(ALL_OPTION_KEYS) and letter == ALL_OPTION_KEYS[expected_idx]:
            opt_indices.append((i, letter))
            expected_idx += 1
        elif letter == "A" and expected_idx < 4:
            opt_indices = [(i, letter)]
            expected_idx = 1

    # If at least options A-D were repeated, find where the actual rationale begins AFTER the last option
    if len(opt_indices) >= 4:
        last_opt_i = opt_indices[-1][0]
        rationale_start = last_opt_i + 1

        # Advance past wrapped continuation lines of the last repeated option (d. or e.)
        while rationale_start < len(items):
            cur_txt, cur_y0, _cur_y1 = items[rationale_start]
            _prev_txt, prev_y0, prev_y1 = items[rationale_start - 1]
            # Rationale definitely starts on explicit answer/rationale phrasing
            if _RE_RATIONALE_START_LINE.match(cur_txt):
                break
            # Or on a clear vertical paragraph gap (or page change where cur_y0 < prev_y0)
            if cur_y0 is not None and prev_y1 is not None:
                if prev_y0 is not None and cur_y0 < prev_y0:
                    break
                if (cur_y0 - prev_y1) > 4.2:
                    break
            # Stop if this line starts an LO code
            if _RE_LO_CODE.search(cur_txt):
                break
            rationale_start += 1

        sliced = [txt for txt, _, _ in items[rationale_start:]]
        if sliced:
            return sliced

    return [txt for txt, _, _ in items]


def _parse_answers_from_tables(doc: fitz.Document) -> dict[int, dict[str, Any]]:
    """Extract answers, rationales, LOs, and K-levels from bordered tables (ISTQB A-D & ASTQB)."""
    answers: dict[int, dict[str, Any]] = {}
    last_q_num: int | None = None

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        try:
            tables = page.find_tables()
        except Exception:
            continue

        for table in tables.tables:
            rows = table.extract()
            if not rows or len(rows) < 2:
                continue

            header_idx = 0
            col_q = col_ans = col_exp = col_lo = col_k = None

            for h_cand in range(min(2, len(rows))):
                header_cells = [
                    re.sub(r"\s+", " ", str(c or "")).strip().lower() for c in rows[h_cand]
                ]
                for ci, cell in enumerate(header_cells):
                    if col_q is None and ("question" in cell or cell in ("#", "no", "no.", "q#", "q")):
                        col_q = ci
                    elif col_ans is None and ("correct" in cell or "answer" in cell or cell == "key"):
                        col_ans = ci
                    elif col_exp is None and (
                        "explanation" in cell or "rationale" in cell or "justification" in cell
                    ):
                        col_exp = ci
                    elif col_lo is None and (
                        "learning objective" in cell or cell == "lo" or "syllabus" in cell
                    ):
                        col_lo = ci
                    elif col_k is None and ("k-level" in cell or "k level" in cell or cell == "level"):
                        col_k = ci
                if col_q is not None and (col_ans is not None or col_exp is not None):
                    header_idx = h_cand
                    break

            if col_q is None and col_ans is None:
                continue

            for row in rows[header_idx + 1 :]:
                cells = [re.sub(r"[ \t]+", " ", str(c or "")).strip() for c in row]
                if not any(cells):
                    continue

                raw_q_cell = cells[col_q] if (col_q is not None and col_q < len(cells)) else ""
                q_match = re.search(r"\b(\d{1,2})\b", raw_q_cell)

                # Multi-page table continuation row: blank question number cell continues previous explanation
                if not q_match:
                    if (
                        last_q_num is not None
                        and col_exp is not None
                        and col_exp < len(cells)
                        and cells[col_exp]
                    ):
                        prev = answers.get(last_q_num)
                        if prev:
                            prev["official_explanation"] = (
                                prev["official_explanation"] + "\n" + cells[col_exp]
                            ).strip()
                    continue

                q_num = int(q_match.group(1))
                if not (1 <= q_num <= 60):
                    continue
                last_q_num = q_num

                raw_ans = cells[col_ans] if (col_ans is not None and col_ans < len(cells)) else ""
                raw_exp = cells[col_exp] if (col_exp is not None and col_exp < len(cells)) else ""
                raw_lo = cells[col_lo] if (col_lo is not None and col_lo < len(cells)) else ""
                raw_k = cells[col_k] if (col_k is not None and col_k < len(cells)) else ""

                correct_opts = _extract_correct_options_from_cell(raw_ans)
                if not correct_opts and raw_exp:
                    correct_opts = _extract_correct_options_from_rationale(raw_exp)

                lo_code, k_level = _extract_lo_and_k(f"{raw_lo} {raw_k} {raw_exp}")
                if not lo_code and re.match(r"^\d+\.\d+\.\d+$", raw_lo.strip()):
                    lo_code = f"FL-{raw_lo.strip()}"

                entry = answers.setdefault(
                    q_num,
                    {
                        "correct_option": "",
                        "correct_options": [],
                        "official_explanation": "",
                        "lo_code": "",
                        "k_level": "",
                    },
                )
                if correct_opts and not entry["correct_options"]:
                    entry["correct_options"] = correct_opts
                    entry["correct_option"] = format_option_letters(correct_opts)
                if raw_exp and len(raw_exp) > len(entry["official_explanation"]):
                    entry["official_explanation"] = raw_exp.strip()
                if lo_code and not entry["lo_code"]:
                    entry["lo_code"] = lo_code
                if k_level and not entry["k_level"]:
                    entry["k_level"] = k_level

    return answers


def _parse_answers_from_prose(doc: fitz.Document) -> dict[int, dict[str, Any]]:
    """Extract answers, explanations, LOs, and K-levels from prose/ASTQB Answers PDFs."""
    lines = _extract_clean_lines(doc)
    answers: dict[int, dict[str, Any]] = {}

    block_starts: list[tuple[int, int, str]] = []
    seen_q: set[int] = set()

    # Pass 1: Explicit "Question #N" or "Answer #N"
    for idx, item in enumerate(lines):
        if re.search(r"\.{3,}\s*\d+$", item.text):
            continue
        m = re.match(
            r"^(?:Question|Answer|Q)\s*#?\s*(\d{1,2})\b(?:\s*\(\s*\d+\s*Points?\s*\))?[\s:.\-–—]*(.*)$",
            item.text,
            re.IGNORECASE,
        )
        if m:
            q_num = int(m.group(1))
            if 1 <= q_num <= 60:
                block_starts.append((idx, q_num, m.group(2).strip()))
                seen_q.add(q_num)

    # Pass 2: Numbered blocks ("1.", "1. B ...", "1. Correct Answer: B", "1) ...")
    if len(seen_q) < 2:
        block_starts = []
        expected_q = 1
        for idx, item in enumerate(lines):
            if re.search(r"\.{3,}\s*\d+$", item.text):
                continue
            m = _RE_NUMBERED_Q_HEADER.match(item.text)
            if not m:
                continue
            q_num = int(m.group(1))
            rest = (m.group(2) or "").strip()
            if q_num == expected_q or (
                expected_q > 1 and expected_q < q_num <= expected_q + 2 and item.x0 <= 95.0
            ):
                block_starts.append((idx, q_num, rest))
                expected_q = q_num + 1

    for pos, (start_idx, q_num, remainder) in enumerate(block_starts):
        end_idx = block_starts[pos + 1][0] if (pos + 1) < len(block_starts) else len(lines)
        block_line_items = lines[start_idx + 1 : end_idx]

        # Extract rationale lines (cleanly excluding repeated question stem & a.-d./e. options)
        rationale_lines = _split_astqb_rationale_lines(block_line_items, remainder)
        rationale_text = "\n".join(rationale_lines).strip()
        full_block_text = "\n".join(
            ([remainder] if remainder else []) + [l.text for l in block_line_items]
        ).strip()

        correct_opts = _extract_correct_options_from_rationale(
            rationale_text, first_line=lines[start_idx].text
        )
        if not correct_opts and rationale_text != full_block_text:
            correct_opts = _extract_correct_options_from_rationale(
                full_block_text, first_line=lines[start_idx].text
            )

        lo_code, k_level = _extract_lo_and_k(full_block_text)

        # Clean explanation lines (strip standalone header tokens like "Correct Answer: B" / "LO: FL-1.1.1")
        explanation_lines: list[str] = []
        for line in rationale_lines:
            clean = line.strip()
            if not clean:
                continue
            if re.match(
                r"^(?:(?:Correct\s+)?Answers?\s*[:\-]?\s*)?\(?[A-E]\)?(?:\s*(?:,|and|&|/)\s*\(?[A-E]\)?)?\.?$",
                clean,
                re.IGNORECASE,
            ):
                continue
            if re.match(
                r"^(?:LO|Learning\s+Objective|K-Level)\s*[:\-]?\s*(?:FL(?:\s*[-–—]\s*|\s+)\d+\.\d+(?:\.\d+)?|K[1-3])$",
                clean,
                re.IGNORECASE,
            ):
                continue
            clean = re.sub(
                r"^(?:Explanation|Rationale)\s*[:\-]\s*", "", clean, flags=re.IGNORECASE
            )
            if clean:
                explanation_lines.append(clean)

        explanation = "\n".join(explanation_lines).strip()

        entry = answers.setdefault(
            q_num,
            {
                "correct_option": "",
                "correct_options": [],
                "official_explanation": "",
                "lo_code": "",
                "k_level": "",
            },
        )
        if correct_opts and not entry["correct_options"]:
            entry["correct_options"] = correct_opts
            entry["correct_option"] = format_option_letters(correct_opts)
        if len(explanation) > len(entry["official_explanation"]):
            entry["official_explanation"] = explanation
        if lo_code and not entry["lo_code"]:
            entry["lo_code"] = lo_code
        if k_level and not entry["k_level"]:
            entry["k_level"] = k_level

    return answers


def parse_answers_pdf(pdf_path: Path) -> dict[int, dict[str, Any]]:
    """Parse an ISTQB or ASTQB Answers PDF combining table and prose extraction."""
    doc = fitz.open(str(pdf_path))
    try:
        if len(doc) == 0:
            raise ValueError("Answers PDF contains zero pages.")

        table_answers = _parse_answers_from_tables(doc)
        prose_answers = _parse_answers_from_prose(doc)

        merged: dict[int, dict[str, Any]] = {}
        for q_num in sorted(set(table_answers.keys()) | set(prose_answers.keys())):
            t_ans = table_answers.get(q_num) or {}
            p_ans = prose_answers.get(q_num) or {}

            t_exp = str(t_ans.get("official_explanation", "")).strip()
            p_exp = str(p_ans.get("official_explanation", "")).strip()

            t_opts = normalize_option_letters(
                t_ans.get("correct_options") or t_ans.get("correct_option")
            )
            p_opts = normalize_option_letters(
                p_ans.get("correct_options") or p_ans.get("correct_option")
            )
            chosen_opts = t_opts if t_opts else p_opts

            merged[q_num] = {
                "correct_options": chosen_opts,
                "correct_option": format_option_letters(chosen_opts),
                "official_explanation": t_exp if len(t_exp) >= len(p_exp) else p_exp,
                "lo_code": str(t_ans.get("lo_code") or p_ans.get("lo_code") or "").upper(),
                "k_level": str(t_ans.get("k_level") or p_ans.get("k_level") or "").upper(),
            }
        return merged
    finally:
        doc.close()


def parse_sample_exam_pair(
    questions_pdf_path: Path,
    answers_pdf_path: Path,
) -> dict[str, Any]:
    """Parse and pair a Questions PDF and Answers PDF into structured exam records."""
    q_map, total_pages, warnings = parse_questions_pdf(questions_pdf_path)
    a_map = parse_answers_pdf(answers_pdf_path)

    if not q_map:
        raise ValueError(
            "No numbered questions could be parsed from the Questions PDF. "
            "Verify that you uploaded the Questions PDF in the Questions slot."
        )

    paired_questions: list[dict[str, Any]] = []
    unpaired_questions: list[int] = []
    missing_lo_count = 0

    for q_num in sorted(q_map.keys()):
        q_item = q_map[q_num]
        a_item = a_map.get(q_num)
        correct_opts = (
            normalize_option_letters(
                a_item.get("correct_options") or a_item.get("correct_option")
            )
            if a_item
            else []
        )
        if not a_item or not correct_opts:
            unpaired_questions.append(q_num)
            continue

        lo_code = a_item.get("lo_code") or q_item.get("lo_code") or ""
        k_level = a_item.get("k_level") or q_item.get("k_level") or ""
        if not lo_code:
            missing_lo_count += 1

        options = dict(q_item["options"])
        # Ensure option E exists if answer key references E (e.g. graphical option E)
        if "E" in correct_opts and "E" not in options:
            options["E"] = "Option E (see original PDF page)"

        select_count = max(len(correct_opts), int(q_item.get("select_count", 1)))

        paired_questions.append(
            {
                "question_number": q_num,
                "stem": q_item["stem"],
                "options": options,
                "page_number": q_item["page_number"],
                "page_numbers": q_item.get("page_numbers") or [q_item["page_number"]],
                "has_graphical_options": bool(q_item.get("has_graphical_options", False)),
                "correct_option": format_option_letters(correct_opts),
                "correct_options": correct_opts,
                "select_count": select_count,
                "official_explanation": a_item.get("official_explanation") or "",
                "lo_code": lo_code,
                "k_level": k_level,
            }
        )

    if unpaired_questions:
        nums_str = ", ".join(f"#{n}" for n in unpaired_questions[:10])
        suffix = (
            f" (+{len(unpaired_questions) - 10} more)"
            if len(unpaired_questions) > 10
            else ""
        )
        warnings.append(
            f"{len(unpaired_questions)} question(s) could not be paired with an answer key: {nums_str}{suffix}."
        )

    extra_answers = sorted(set(a_map.keys()) - set(q_map.keys()))
    if extra_answers:
        nums_str = ", ".join(f"#{n}" for n in extra_answers[:10])
        suffix = f" (+{len(extra_answers) - 10} more)" if len(extra_answers) > 10 else ""
        warnings.append(
            f"{len(extra_answers)} answer(s) in the Answers PDF had no matching question: {nums_str}{suffix}."
        )

    if missing_lo_count > 0:
        warnings.append(
            f"{missing_lo_count} paired question(s) did not list an FL-X.Y.Z Learning Objective code in the PDF."
        )

    if not paired_questions:
        raise ValueError(
            "Questions were found, but none could be paired with valid answers from the Answers PDF. "
            "Check that the Questions PDF and Answers PDF are in the correct upload slots."
        )

    return {
        "total_pages": total_pages,
        "questions": paired_questions,
        "warnings": warnings,
    }


def render_pdf_page_png(pdf_path: Path, page_number: int, dpi: int = 150) -> bytes:
    """Render a 1-based page from a PDF as crisp PNG image bytes."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path.name}")

    doc = fitz.open(str(pdf_path))
    try:
        if page_number < 1 or page_number > len(doc):
            raise ValueError(
                f"Page {page_number} is out of range (PDF has {len(doc)} pages)."
            )
        page = doc[page_number - 1]
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()
