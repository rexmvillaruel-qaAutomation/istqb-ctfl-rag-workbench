"""End-to-end verification tests for the ISTQB CTFL v4.0.1 RAG backend pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fitz
import pytest
from fastapi.testclient import TestClient

from app.chunker import chunk_syllabus_sections
from app.database import WorkbenchDB
from app.pdf_parser import parse_istqb_pdf
from app.vector_store import SyllabusVectorStore
from app.verifier import verify_generated_question


def _create_synthetic_istqb_pdf(pdf_path: Path) -> Path:
    """Create a multi-page PDF mirroring the official ISTQB CTFL v4.0.1 layout."""
    doc = fitz.open()

    def add_header_footer(page: fitz.Page, page_num: int, total_pages: int) -> None:
        page.insert_text((50, 35), "Certified Tester Foundation Level (CTFL) v4.0.1", fontsize=8)
        page.insert_text(
            (50, 815),
            f"Version 4.0.1   Page {page_num} of {total_pages}   © International Software Testing Qualifications Board",
            fontsize=8,
        )

    total_pages = 5

    # Page 1: Cover
    p1 = doc.new_page()
    p1.insert_text((50, 140), "Certified Tester Foundation Level (CTFL)", fontsize=20, fontname="hebo")
    p1.insert_text((50, 175), "Syllabus", fontsize=18, fontname="hebo")
    p1.insert_text((50, 210), "Version 4.0.1", fontsize=14)
    add_header_footer(p1, 1, total_pages)

    # Page 2: Table of Contents (must be skipped by parser)
    p2 = doc.new_page()
    p2.insert_text((50, 85), "Table of Contents", fontsize=16, fontname="hebo")
    p2.insert_text((50, 120), "1. Fundamentals of Testing – 180 min. ............................ 3", fontsize=10)
    p2.insert_text((50, 138), "1.1 What is Testing? ................................................... 3", fontsize=10)
    p2.insert_text((50, 156), "1.1.1 Test Objectives ................................................. 3", fontsize=10)
    p2.insert_text((50, 174), "1.1.2 Testing and Debugging ....................................... 4", fontsize=10)
    p2.insert_text((50, 192), "2. Testing Throughout the Software Development Lifecycle ... 5", fontsize=10)
    add_header_footer(p2, 2, total_pages)

    # Page 3: Chapter 1 + LOs + Section 1.1 + Subsection 1.1.1
    p3 = doc.new_page()
    y = 85
    p3.insert_text((50, y), "1 Fundamentals of Testing – 180 min.", fontsize=16, fontname="hebo")
    y += 28
    p3.insert_text((50, y), "Learning Objectives for Chapter 1:", fontsize=11, fontname="hebo")
    y += 18
    p3.insert_text((50, y), "FL-1.1.1 (K1) Identify typical test objectives", fontsize=10)
    y += 16
    p3.insert_text((50, y), "FL-1.1.2 (K2) Differentiate testing from debugging", fontsize=10)
    y += 28
    p3.insert_text((50, y), "1.1 What is Testing?", fontsize=13, fontname="hebo")
    y += 20
    p3.insert_text(
        (50, y),
        "Software systems are an integral part of life, from business applications to consumer products.",
        fontsize=10,
    )
    y += 28
    p3.insert_text((50, y), "1.1.1 Test Objectives", fontsize=12, fontname="hebo")
    y += 20
    p3.insert_text(
        (50, y),
        "The typical test objectives are evaluating work products such as requirements, user stories, designs, and code.",
        fontsize=10,
    )
    y += 18
    p3.insert_text(
        (50, y),
        "• Triggering failures and finding defects in the test object.",
        fontsize=10,
    )
    y += 18
    p3.insert_text(
        (50, y),
        "• Ensuring required coverage of a test object and reducing the level of risk of inadequate software quality.",
        fontsize=10,
    )
    add_header_footer(p3, 3, total_pages)

    # Page 4: Subsection 1.1.2
    p4 = doc.new_page()
    y = 85
    p4.insert_text((50, y), "1.1.2 Testing and Debugging", fontsize=12, fontname="hebo")
    y += 22
    p4.insert_text(
        (50, y),
        "Testing and debugging are separate activities. Testing can trigger failures that are caused by defects in the software.",
        fontsize=10,
    )
    y += 20
    p4.insert_text(
        (50, y),
        "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
        fontsize=10,
    )
    y += 20
    p4.insert_text(
        (50, y),
        "Subsequent confirmation testing checks whether the fixes resolved the defects.",
        fontsize=10,
    )
    add_header_footer(p4, 4, total_pages)

    # Page 5: Chapter 2 + Section 2.1 + Subsection 2.1.1
    p5 = doc.new_page()
    y = 85
    p5.insert_text((50, y), "2 Testing Throughout the Software Development Lifecycle – 130 min.", fontsize=16, fontname="hebo")
    y += 26
    p5.insert_text((50, y), "FL-2.1.1 (K2) Explain the impact of the chosen SDLC on testing", fontsize=10)
    y += 26
    p5.insert_text((50, y), "2.1 Testing in the Context of a Software Development Lifecycle", fontsize=13, fontname="hebo")
    y += 24
    p5.insert_text((50, y), "2.1.1 Impact of the Software Development Lifecycle on Testing", fontsize=12, fontname="hebo")
    y += 20
    p5.insert_text(
        (50, y),
        "Testing must be adapted to the SDLC to succeed. The choice of the SDLC impacts on the scope and timing of test activities.",
        fontsize=10,
    )
    add_header_footer(p5, 5, total_pages)

    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


def test_parse_and_chunk_istqb_pdf(tmp_path: Path) -> None:
    pdf_path = _create_synthetic_istqb_pdf(tmp_path / "ISTQB_CTFL_v4.0.1.pdf")
    parsed = parse_istqb_pdf(pdf_path)

    assert parsed["total_pages"] == 5
    assert parsed["version"] == "v4.0.1"

    section_ids = [s["section_id"] for s in parsed["sections"]]
    assert "1" in section_ids
    assert "1.1" in section_ids
    assert "1.1.1" in section_ids
    assert "1.1.2" in section_ids
    assert "2" in section_ids
    assert "2.1.1" in section_ids

    # Verify TOC lines and running headers/footers were excluded
    sec_111 = next(s for s in parsed["sections"] if s["section_id"] == "1.1.1")
    assert "Triggering failures and finding defects" in sec_111["verbatim_text"]
    assert "Page 3 of 5" not in sec_111["verbatim_text"]
    assert "FL-1.1.1" in sec_111["lo_codes"]
    assert "K1" in sec_111["k_levels"]
    assert sec_111["page_start"] == 3

    sec_112 = next(s for s in parsed["sections"] if s["section_id"] == "1.1.2")
    assert "Testing and debugging are separate activities." in sec_112["verbatim_text"]
    assert "FL-1.1.2" in sec_112["lo_codes"]
    assert "K2" in sec_112["k_levels"]
    assert sec_112["page_start"] == 4

    chunks = chunk_syllabus_sections(parsed["sections"], parsed["learning_objectives"])
    assert len(chunks) >= 4
    c_112 = next(c for c in chunks if c["section_id"] == "1.1.2")
    assert c_112["chapter"] == 1
    assert c_112["lo_code"] == "FL-1.1.2"
    assert c_112["k_level"] == "K2"
    assert c_112["page_number"] == 4


def test_anti_hallucination_quote_verifier() -> None:
    chunk = {
        "chunk_id": "sec-1.1.2-p1",
        "chapter": 1,
        "chapter_title": "Fundamentals of Testing",
        "section_id": "1.1.2",
        "section_title": "Testing and Debugging",
        "lo_code": "FL-1.1.2",
        "lo_codes": ["FL-1.1.2"],
        "k_level": "K2",
        "k_levels": ["K2"],
        "page_number": 4,
        "page_end": 4,
        "text": (
            "Testing and debugging are separate activities. "
            "Debugging is the development activity that finds, analyzes, and fixes such defects in the code."
        ),
        "page_segments": [
            {
                "page_number": 4,
                "text": (
                    "Testing and debugging are separate activities. "
                    "Debugging is the development activity that finds, analyzes, and fixes such defects in the code."
                ),
            }
        ],
    }

    grounded_q = {
        "stem": "Which statement accurately differentiates testing from debugging according to the syllabus?",
        "lo_code": "FL-1.1.2",
        "k_level": "K2",
        "options": {
            "A": "Testing and debugging are the exact same development activity.",
            "B": "Debugging is the development activity that finds, analyzes, and fixes defects in the code.",
            "C": "Testing fixes defects directly in the source code.",
            "D": "Debugging replaces confirmation testing.",
        },
        "correct_option": "B",
        "exact_source_quote": "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
        "page_number": 4,
        "option_breakdowns": {
            "A": {
                "is_correct": False,
                "explanation": "The syllabus explicitly distinguishes them as separate activities.",
                "exact_source_quote": "Testing and debugging are separate activities.",
                "page_number": 4,
            },
            "B": {
                "is_correct": True,
                "explanation": "Matches the syllabus definition verbatim.",
                "exact_source_quote": "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
                "page_number": 4,
            },
            "C": {
                "is_correct": False,
                "explanation": "Fixing defects is part of debugging, not testing.",
                "exact_source_quote": "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
                "page_number": 4,
            },
            "D": {
                "is_correct": False,
                "explanation": "Debugging does not replace testing activities.",
                "exact_source_quote": "Testing and debugging are separate activities.",
                "page_number": 4,
            },
        },
    }

    verified, reason = verify_generated_question(grounded_q, [chunk])
    assert reason is None
    assert verified is not None
    assert verified["page_number"] == 4
    assert verified["verification"]["verified"] is True
    assert verified["verification"]["options_verified_count"] == 4

    # Hallucinated quote MUST be rejected
    hallucinated_q = dict(grounded_q)
    hallucinated_q["exact_source_quote"] = "Debugging is primarily performed by business analysts during UAT."
    rejected, reject_reason = verify_generated_question(hallucinated_q, [chunk])
    assert rejected is None
    assert reject_reason is not None
    assert "not found verbatim" in reject_reason.lower()


def test_fastapi_endpoints_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod

    test_db = WorkbenchDB(db_path=tmp_path / "test.sqlite")
    test_store = SyllabusVectorStore(index_dir=tmp_path / "faiss")

    class FakeLLM:
        def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 4096) -> Any:
            if "not_found_in_syllabus" in system_prompt:
                if "quantum computing" in user_prompt.lower():
                    return {
                        "not_found_in_syllabus": True,
                        "explanation": "Not found in the uploaded ISTQB CTFL v4.0.1 syllabus.",
                        "analogy": None,
                        "exam_tips": [],
                        "citations": [],
                    }
                return {
                    "not_found_in_syllabus": False,
                    "explanation": "Testing detects failures while debugging locates and fixes root defects.",
                    "analogy": "Testing is like a medical diagnostic test; debugging is the treatment.",
                    "exam_tips": ["Remember confirmation testing follows debugging."],
                    "citations": [
                        {
                            "exact_source_quote": "Testing and debugging are separate activities.",
                            "page_number": 4,
                        }
                    ],
                }
            return {
                "questions": [
                    {
                        "stem": "According to the syllabus, what is debugging?",
                        "lo_code": "FL-1.1.2",
                        "k_level": "K2",
                        "options": {
                            "A": "The activity that only runs confirmation tests",
                            "B": "The development activity that finds, analyzes, and fixes defects in the code",
                            "C": "A synonym for dynamic testing",
                            "D": "Evaluating user stories before development",
                        },
                        "correct_option": "B",
                        "exact_source_quote": "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
                        "page_number": 4,
                        "option_breakdowns": {
                            "A": {
                                "is_correct": False,
                                "explanation": "Confirmation testing runs after debugging fixes.",
                                "exact_source_quote": "Subsequent confirmation testing checks whether the fixes resolved the defects.",
                                "page_number": 4,
                            },
                            "B": {
                                "is_correct": True,
                                "explanation": "Exact match to the syllabus definition.",
                                "exact_source_quote": "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
                                "page_number": 4,
                            },
                            "C": {
                                "is_correct": False,
                                "explanation": "Testing and debugging are distinct activities.",
                                "exact_source_quote": "Testing and debugging are separate activities.",
                                "page_number": 4,
                            },
                            "D": {
                                "is_correct": False,
                                "explanation": "Not what debugging is defined as in section 1.1.2.",
                                "exact_source_quote": "Debugging is the development activity that finds, analyzes, and fixes such defects in the code.",
                                "page_number": 4,
                            },
                        },
                    }
                ]
            }

    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod, "vector_store", test_store)
    monkeypatch.setattr(main_mod, "llm_client", FakeLLM())
    monkeypatch.setattr(main_mod.settings, "embedding_provider", "local")
    monkeypatch.setattr(main_mod.settings, "uploads_dir", tmp_path / "uploads")

    pdf_path = _create_synthetic_istqb_pdf(tmp_path / "sample.pdf")
    client = TestClient(main_mod.app)

    # 1. Upload PDF
    with pdf_path.open("rb") as f:
        up_resp = client.post("/upload", files={"file": ("ISTQB_CTFL_v4.0.1.pdf", f, "application/pdf")})
    assert up_resp.status_code == 200, up_resp.text
    up_data = up_resp.json()
    assert up_data["syllabus"]["total_pages"] == 5
    assert up_data["syllabus"]["total_los"] >= 3

    # 2. Fetch sections tree & verbatim detail
    sec_resp = client.get("/sections")
    assert sec_resp.status_code == 200
    assert len(sec_resp.json()["chapters"]) >= 2

    detail_resp = client.get("/sections/1.1.2")
    assert detail_resp.status_code == 200
    assert "Testing and debugging are separate activities." in detail_resp.json()["verbatim_text"]

    # 3. Search via local FAISS store
    search_resp = client.get("/search", params={"q": "confirmation testing"})
    assert search_resp.status_code == 200
    assert len(search_resp.json()["results"]) >= 1
    assert search_resp.json()["results"][0]["section_id"] == "1.1.2"

    # 4. Generate grounded questions (verify answer key is NOT leaked pre-submission!)
    gen_resp = client.post(
        "/generate-questions",
        json={"scope": "section", "section_id": "1.1.2", "count": 1, "k_level": "K2", "mode": "practice"},
    )
    assert gen_resp.status_code == 200, gen_resp.text
    gen_data = gen_resp.json()
    assert gen_data["generated_count"] == 1
    q = gen_data["questions"][0]
    assert "correct_option" not in q
    assert "option_breakdowns" not in q

    # 5. Submit WRONG answer -> triggers Missed LO Tracker + full 4-option breakdown
    ver_resp = client.post(
        "/verify-answer",
        json={
            "mode": "practice",
            "exam_set_id": gen_data["exam_set_id"],
            "answers": [{"question_id": q["question_id"], "selected_option": "A"}],
        },
    )
    assert ver_resp.status_code == 200
    ver_data = ver_resp.json()
    assert ver_data["results"][0]["is_correct"] is False
    assert ver_data["results"][0]["correct_option"] == "B"
    assert set(ver_data["results"][0]["option_breakdowns"].keys()) == {"A", "B", "C", "D"}
    assert "FL-1.1.2" in ver_data["summary"]["newly_missed_los"]

    # 6. Missed LO tracker recorded FL-1.1.2 along with its exact_source_quote
    missed_resp = client.get("/missed-los")
    assert missed_resp.status_code == 200
    assert missed_resp.json()["total_missed_los"] == 1
    missed_item = missed_resp.json()["items"][0]
    assert missed_item["lo_code"] == "FL-1.1.2"
    assert len(missed_item["missed_quotes"]) == 1
    assert "Debugging is the development activity" in missed_item["missed_quotes"][0]["quote"]

    # 7. Retest Missed LOs works seamlessly
    retest_resp = client.post(
        "/generate-questions",
        json={"scope": "missed_los", "count": 1, "k_level": "ALL", "mode": "practice"},
    )
    assert retest_resp.status_code == 200
    assert retest_resp.json()["generated_count"] == 1

    # 8. Strict RAG Instructor Explanation refuses out-of-syllabus query
    oos_resp = client.post(
        "/explain-section",
        json={"section_id": "1.1.2", "user_question": "What does the syllabus say about quantum computing?"},
    )
    assert oos_resp.status_code == 200
    assert oos_resp.json()["not_found_in_syllabus"] is True
    assert oos_resp.json()["explanation"] == "Not found in the uploaded ISTQB CTFL v4.0.1 syllabus."


def test_official_istqb_ctfl_v4_0_1_pdf_integrity() -> None:
    """Validate zero truncations, zero header/footer leaks, and all 64 LOs on the real PDF."""
    import re

    real_pdf = Path(__file__).resolve().parent.parent / "uploads" / "ISTQB_CTFL_Syllabus_v4.0.1.pdf"
    if not real_pdf.exists():
        pytest.skip("Official ISTQB_CTFL_Syllabus_v4.0.1.pdf not present in backend/uploads/")

    parsed = parse_istqb_pdf(real_pdf)
    assert parsed["total_pages"] == 78
    assert parsed["version"] == "v4.0.1"
    assert len(parsed["learning_objectives"]) == 64

    sections_by_id = {s["section_id"]: s for s in parsed["sections"]}
    # Verify all 6 core chapters + key standalone sections (1.3, 2.3, 4.1, 5.4, 5.5, 6.1, 6.2)
    for req_id in ("1", "2", "3", "4", "5", "6", "1.3", "2.3", "4.1", "5.4", "5.5", "6.1", "6.2"):
        assert req_id in sections_by_id, f"Missing section {req_id}"
        assert len(sections_by_id[req_id]["verbatim_text"]) >= 200

    # Zero running header / footer leaks across all 78 pages (portrait & landscape)
    for sec in parsed["sections"]:
        vt = sec["verbatim_text"]
        assert not re.search(r"Page \d+ of 78", vt), f"Footer leaked in {sec['section_id']}"
        assert "2024-09-15" not in vt, f"Date footer leaked in {sec['section_id']}"
        assert "© International Software Testing Qualifications Board" not in vt
        assert not re.search(r"(?m)^Certified Tester\s*$", vt)
        assert not re.search(r"(?m)^Foundation Level\s*$", vt)

    # Every FL-X.Y.Z LO is intact verbatim in its Chapter Overview AND maps to a substantive section
    for lo in parsed["learning_objectives"]:
        ch_overview = sections_by_id[str(lo["chapter"])]["verbatim_text"]
        full_lo = f"{lo['lo_code']} ({lo['k_level']}) {lo['description']}"
        assert full_lo in ch_overview, f"LO truncated or missing: {full_lo}"
        target_sec = sections_by_id[lo["section_id"]]
        assert 1 <= target_sec["chapter"] <= 6
        assert len(target_sec["verbatim_text"]) >= 200

    # Chunking preserves cross-page sentences and never starts a chunk mid-sentence
    chunks = chunk_syllabus_sections(parsed["sections"], parsed["learning_objectives"])
    core_chunks = [c for c in chunks if 1 <= c["chapter"] <= 6]
    assert len(core_chunks) >= 75
    assert all(not c["text"].lstrip()[:1].islower() for c in core_chunks)

    # Cross-page sentences stitched cleanly without mid-sentence breaks
    for sec_id, expected_phrase in [
        ("2.2.3", "or even other connected systems."),
        ("5.1.2", "determine the testability of user stories"),
        ("5.1.6", "The pyramid layers represent groups of tests."),
        ("4.2.3", "a minimized decision table or a risk-based approach may be used."),
    ]:
        assert expected_phrase in sections_by_id[sec_id]["verbatim_text"]
        assert any(expected_phrase in c["text"] for c in core_chunks if c["section_id"] == sec_id)

    # Stress-test tight splitting (300/380 tokens): still zero truncated sentences or LOs!
    stress_chunks = chunk_syllabus_sections(
        [dict(s) for s in parsed["sections"]],
        parsed["learning_objectives"],
        target_tokens=300,
        max_tokens=380,
        overlap_tokens=80,
    )
    stress_core = [c for c in stress_chunks if 1 <= c["chapter"] <= 6]
    assert all(not c["text"].lstrip()[:1].islower() for c in stress_core)
    for lo in parsed["learning_objectives"]:
        full_lo = f"{lo['lo_code']} ({lo['k_level']}) {lo['description']}"
        assert any(full_lo in c["text"] for c in stress_core), f"LO truncated under tight split: {full_lo}"


def test_quote_verification_retry_recovery_and_skipped_items_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify 1-retry quote recovery AND final refusal with structured skipped_items metadata."""
    import app.main as main_mod

    test_db = WorkbenchDB(db_path=tmp_path / "retry_test.sqlite")
    test_store = SyllabusVectorStore(index_dir=tmp_path / "retry_faiss")
    pdf_path = _create_synthetic_istqb_pdf(tmp_path / "retry_sample.pdf")

    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod, "vector_store", test_store)
    monkeypatch.setattr(main_mod.settings, "embedding_provider", "local")
    monkeypatch.setattr(main_mod.settings, "uploads_dir", tmp_path / "uploads")

    client = TestClient(main_mod.app)
    with pdf_path.open("rb") as f:
        up_resp = client.post(
            "/upload", files={"file": ("ISTQB_CTFL_v4.0.1.pdf", f, "application/pdf")}
        )
    assert up_resp.status_code == 200, up_resp.text

    def _make_q(stem: str, quote: str, page: int = 4) -> dict[str, Any]:
        return {
            "stem": stem,
            "lo_code": "FL-1.1.2",
            "k_level": "K2",
            "section_id": "1.1.2",
            "options": {
                "A": "Option A distinct choice",
                "B": "Option B distinct choice",
                "C": "Option C distinct choice",
                "D": "Option D distinct choice",
            },
            "correct_option": "B",
            "exact_source_quote": quote,
            "page_number": page,
            "option_breakdowns": {
                "A": {
                    "is_correct": False,
                    "explanation": "Incorrect according to section 1.1.2.",
                    "exact_source_quote": quote,
                    "page_number": page,
                },
                "B": {
                    "is_correct": True,
                    "explanation": "Supported verbatim by section 1.1.2.",
                    "exact_source_quote": quote,
                    "page_number": page,
                },
                "C": {
                    "is_correct": False,
                    "explanation": "Contradicted by section 1.1.2.",
                    "exact_source_quote": quote,
                    "page_number": page,
                },
                "D": {
                    "is_correct": False,
                    "explanation": "Not supported by section 1.1.2.",
                    "exact_source_quote": quote,
                    "page_number": page,
                },
            },
        }

    valid_quote = "Debugging is the development activity that finds, analyzes, and fixes such defects in the code."
    hallucinated_quote = "Debugging is strictly owned by product managers during sprint reviews."

    # ------------------------------------------------------------------
    # Path A: 1-Retry Recovery (Attempt 1 fails quote check -> Attempt 2 succeeds)
    # ------------------------------------------------------------------
    class RecoverOnRetryLLM:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        def generate_json(
            self, system_prompt: str, user_prompt: str, max_tokens: int = 4096
        ) -> Any:
            self.prompts.append(user_prompt)
            if len(self.prompts) == 1:
                return {
                    "questions": [
                        _make_q(
                            "Which statement defines debugging according to section 1.1.2?",
                            hallucinated_quote,
                            page=4,
                        )
                    ]
                }
            return {
                "questions": [
                    _make_q(
                        "According to the syllabus, what is the role of debugging?",
                        valid_quote,
                        page=4,
                    )
                ]
            }

    recovery_llm = RecoverOnRetryLLM()
    monkeypatch.setattr(main_mod, "llm_client", recovery_llm)

    rec_resp = client.post(
        "/generate-questions",
        json={
            "scope": "section",
            "section_id": "1.1.2",
            "count": 1,
            "k_level": "K2",
            "mode": "practice",
        },
    )
    assert rec_resp.status_code == 200, rec_resp.text
    rec_data = rec_resp.json()
    assert len(recovery_llm.prompts) == 2  # Initial attempt + exactly 1 retry
    assert "WORD-FOR-WORD" in recovery_llm.prompts[1]
    assert valid_quote in recovery_llm.prompts[1]  # Verbatim chunk passed back on retry
    assert rec_data["generated_count"] == 1
    assert rec_data["rejected_unverified_count"] == 0
    assert rec_data["skipped_items"] == []
    assert len(rec_data["questions"]) == 1

    # ------------------------------------------------------------------
    # Path B: Final Refusal & skipped_items Metadata (1 passes + 1 fails both attempts)
    # ------------------------------------------------------------------
    class PartialRefusalLLM:
        def __init__(self) -> None:
            self.calls = 0

        def generate_json(
            self, system_prompt: str, user_prompt: str, max_tokens: int = 4096
        ) -> Any:
            self.calls += 1
            if self.calls == 1:
                return {
                    "questions": [
                        _make_q(
                            "How does the syllabus distinguish testing from debugging?",
                            "Testing and debugging are separate activities.",
                            page=4,
                        ),
                        _make_q(
                            "Which fabricated rule governs debugging ownership?",
                            hallucinated_quote,
                            page=4,
                        ),
                    ]
                }
            # Single retry still hallucinates -> must be discarded and recorded in skipped_items
            return {
                "questions": [
                    _make_q(
                        "Still hallucinated retry question about debugging ownership?",
                        "Still not present anywhere in the uploaded syllabus PDF.",
                        page=4,
                    )
                ]
            }

    partial_llm = PartialRefusalLLM()
    monkeypatch.setattr(main_mod, "llm_client", partial_llm)

    part_resp = client.post(
        "/generate-questions",
        json={
            "scope": "section",
            "section_id": "1.1.2",
            "count": 2,
            "k_level": "K2",
            "mode": "practice",
        },
    )
    assert part_resp.status_code == 200, part_resp.text
    part_data = part_resp.json()
    assert partial_llm.calls == 2  # 1 initial batch + at most 1 retry for the failed item
    assert part_data["generated_count"] == 1
    assert part_data["rejected_unverified_count"] == 1
    assert len(part_data["questions"]) == 1
    assert "fabricated" not in part_data["questions"][0]["stem"].lower()
    assert len(part_data["skipped_items"]) == 1
    skipped = part_data["skipped_items"][0]
    assert skipped["section_id"] == "1.1.2"
    assert skipped["page_number"] == 4
    assert "not found verbatim" in skipped["reason"].lower()

    # ------------------------------------------------------------------
    # Path C: Complete Refusal (all drafts fail even after 1 retry -> 0 questions + skipped_items)
    # ------------------------------------------------------------------
    class AlwaysHallucinateLLM:
        def __init__(self) -> None:
            self.calls = 0

        def generate_json(
            self, system_prompt: str, user_prompt: str, max_tokens: int = 4096
        ) -> Any:
            self.calls += 1
            return {
                "questions": [
                    _make_q(
                        f"Unverified question attempt {self.calls} about debugging?",
                        f"Invented quote number {self.calls} not in the syllabus text.",
                        page=4,
                    )
                ]
            }

    refusal_llm = AlwaysHallucinateLLM()
    monkeypatch.setattr(main_mod, "llm_client", refusal_llm)

    ref_resp = client.post(
        "/generate-questions",
        json={
            "scope": "section",
            "section_id": "1.1.2",
            "count": 1,
            "k_level": "K2",
            "mode": "practice",
        },
    )
    assert ref_resp.status_code == 200, ref_resp.text
    ref_data = ref_resp.json()
    assert refusal_llm.calls == 2  # Capped at 1 retry (never loops infinitely)
    assert ref_data["generated_count"] == 0
    assert ref_data["questions"] == []
    assert ref_data["rejected_unverified_count"] == 1
    assert len(ref_data["skipped_items"]) == 1
    assert ref_data["skipped_items"][0]["section_id"] == "1.1.2"
    assert ref_data["skipped_items"][0]["page_number"] == 4
    assert "not found verbatim" in ref_data["skipped_items"][0]["reason"].lower()


def test_gemini_transient_backoff_fallback_and_503_handling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify Gemini transient 503/429 exponential backoff, model fallback, and clean HTTP 503."""
    import logging
    import types

    import app.llm_client as llm_mod
    import app.main as main_mod
    from app.config import Settings
    from app.llm_client import (
        GEMINI_UNAVAILABLE_USER_MESSAGE,
        LLMServiceUnavailableError,
        StrictLLMClient,
    )

    class FakeGemini503Error(Exception):
        def __init__(self, code: int = 503, message: str = "503 UNAVAILABLE: high demand") -> None:
            super().__init__(message)
            self.code = code

    # Configure isolated Gemini settings (primary + fallback, deduplicated)
    monkeypatch.setattr(llm_mod.settings, "llm_provider", "gemini")
    monkeypatch.setattr(llm_mod.settings, "openai_api_key", "")
    monkeypatch.setattr(llm_mod.settings, "gemini_api_key", "AIza-SECRET-TEST-KEY-9999")
    monkeypatch.setattr(llm_mod.settings, "gemini_model", "gemini-2.5-flash")
    monkeypatch.setattr(
        llm_mod.settings,
        "gemini_fallback_models",
        "gemini-2.5-flash, gemini-2.5-flash-lite",
    )

    # Verify ordered deduplication of candidate models
    assert llm_mod.settings.gemini_candidate_models == [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
    ]
    custom_s = Settings(
        gemini_model="gemini-2.5-pro",
        gemini_fallback_models="gemini-2.5-flash, gemini-2.5-pro, gemini-2.5-flash-lite",
    )
    assert custom_s.gemini_candidate_models == [
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
    ]

    # ------------------------------------------------------------------
    # (a) Transient 503 recovering on retry with the primary model
    # ------------------------------------------------------------------
    sleeps_a: list[float] = []
    calls_a: list[str] = []

    class RecoverPrimaryModels:
        def generate_content(self, model: str, contents: str, config: Any) -> Any:
            calls_a.append(model)
            if len(calls_a) <= 2:
                raise FakeGemini503Error(503, "503 UNAVAILABLE: model experiencing high demand")
            return types.SimpleNamespace(text='{"ok": true, "model": "' + model + '"}')

    client_a = StrictLLMClient(
        sleep_fn=sleeps_a.append,
        jitter_fn=lambda: 0.25,
    )
    monkeypatch.setattr(
        client_a,
        "_build_gemini_client",
        lambda: types.SimpleNamespace(models=RecoverPrimaryModels()),
    )

    result_a = client_a.generate_json("sys", "user")
    assert result_a == {"ok": True, "model": "gemini-2.5-flash"}
    assert calls_a == ["gemini-2.5-flash", "gemini-2.5-flash", "gemini-2.5-flash"]
    assert sleeps_a == [2.25, 4.25]  # 2s + jitter, then 4s + jitter

    # ------------------------------------------------------------------
    # (b) Persistent 503 on primary -> logs fallback & succeeds on fallback model
    # ------------------------------------------------------------------
    sleeps_b: list[float] = []
    calls_b: list[str] = []

    class FallbackSuccessModels:
        def generate_content(self, model: str, contents: str, config: Any) -> Any:
            calls_b.append(model)
            if model == "gemini-2.5-flash":
                raise FakeGemini503Error(503, "503 UNAVAILABLE: high demand")
            return types.SimpleNamespace(text='{"recovered_via": "' + model + '"}')

    client_b = StrictLLMClient(
        sleep_fn=sleeps_b.append,
        jitter_fn=lambda: 0.1,
    )
    monkeypatch.setattr(
        client_b,
        "_build_gemini_client",
        lambda: types.SimpleNamespace(models=FallbackSuccessModels()),
    )

    with caplog.at_level(logging.WARNING, logger="app.llm_client"):
        result_b = client_b.generate_json("sys", "user")

    assert result_b == {"recovered_via": "gemini-2.5-flash-lite"}
    # Primary tried initial + 3 retries (4 calls), then fallback succeeded on 1st call
    assert calls_b == [
        "gemini-2.5-flash",
        "gemini-2.5-flash",
        "gemini-2.5-flash",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
    ]
    assert sleeps_b == [2.1, 4.1, 8.1]  # Exact 2s, 4s, 8s exponential backoff + jitter
    assert any("falling back to 'gemini-2.5-flash-lite'" in rec.message for rec in caplog.records)

    # ------------------------------------------------------------------
    # (c) All models fail -> LLMServiceUnavailableError -> FastAPI HTTP 503 clean message
    # ------------------------------------------------------------------
    sleeps_c: list[float] = []
    calls_c: list[str] = []

    class AllFailModels:
        def generate_content(self, model: str, contents: str, config: Any) -> Any:
            calls_c.append(model)
            if model == "gemini-2.5-flash":
                raise FakeGemini503Error(
                    503,
                    "{'error': {'code': 503, 'status': 'UNAVAILABLE', 'key': 'AIza-SECRET-TEST-KEY-9999'}}",
                )
            raise FakeGemini503Error(
                429,
                "{'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED'}}",
            )

    client_c = StrictLLMClient(
        sleep_fn=sleeps_c.append,
        jitter_fn=lambda: 0.0,
    )
    monkeypatch.setattr(
        client_c,
        "_build_gemini_client",
        lambda: types.SimpleNamespace(models=AllFailModels()),
    )

    with pytest.raises(LLMServiceUnavailableError) as exc_info:
        client_c.generate_json("sys", "user")

    assert str(exc_info.value) == GEMINI_UNAVAILABLE_USER_MESSAGE
    assert "AIza-SECRET" not in str(exc_info.value)
    assert "RESOURCE_EXHAUSTED" not in str(exc_info.value)
    assert calls_c.count("gemini-2.5-flash") == 4
    assert calls_c.count("gemini-2.5-flash-lite") == 4
    assert sleeps_c == [2.0, 4.0, 8.0, 2.0, 4.0, 8.0]

    # Verify FastAPI /generate-questions returns HTTP 503 with clean user-friendly detail
    test_db = WorkbenchDB(db_path=tmp_path / "gemini503.sqlite")
    test_store = SyllabusVectorStore(index_dir=tmp_path / "gemini503_faiss")
    pdf_path = _create_synthetic_istqb_pdf(tmp_path / "gemini503_sample.pdf")

    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod, "vector_store", test_store)
    monkeypatch.setattr(main_mod, "llm_client", client_c)
    monkeypatch.setattr(main_mod.settings, "embedding_provider", "local")
    monkeypatch.setattr(main_mod.settings, "uploads_dir", tmp_path / "uploads")

    api_client = TestClient(main_mod.app)
    with pdf_path.open("rb") as f:
        up_resp = api_client.post(
            "/upload", files={"file": ("ISTQB_CTFL_v4.0.1.pdf", f, "application/pdf")}
        )
    assert up_resp.status_code == 200

    resp_503 = api_client.post(
        "/generate-questions",
        json={
            "scope": "section",
            "section_id": "1.1.2",
            "count": 1,
            "k_level": "K2",
            "mode": "practice",
        },
    )
    assert resp_503.status_code == 503
    detail = resp_503.json()["detail"]
    assert detail == GEMINI_UNAVAILABLE_USER_MESSAGE
    assert "AIza-SECRET" not in detail
    assert "'error'" not in detail



