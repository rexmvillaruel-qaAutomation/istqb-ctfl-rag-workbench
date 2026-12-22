"""Unit & API integration tests for the isolated Official Sample Exams module."""

from __future__ import annotations

from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from app.database import WorkbenchDB
from app.sample_exam_parser import parse_sample_exam_pair, render_pdf_page_png
from app.vector_store import SyllabusVectorStore


def _create_istqb_style_sample_pdfs(tmp_path: Path) -> tuple[Path, Path]:
    """Build synthetic ISTQB Sample Exam A-D style Questions + bordered-table Answers PDFs."""
    q_path = tmp_path / "ISTQB_CTFL_Sample_Exam_A_Questions.pdf"
    a_path = tmp_path / "ISTQB_CTFL_Sample_Exam_A_Answers.pdf"

    # --- Questions PDF (2 pages, Question #N (1 Point), a)-d) options) ---
    qdoc = fitz.open()

    p1 = qdoc.new_page()
    p1.insert_text((50, 35), "Sample Exam – Questions   Certified Tester Foundation Level", fontsize=8)
    p1.insert_text((50, 815), "Version 1.5   Page 1 of 2   © International Software Testing Qualifications Board", fontsize=8)
    y = 100
    p1.insert_text((50, y), "Question #1 (1 Point)", fontsize=12, fontname="hebo")
    y += 20
    p1.insert_text((50, y), "Which of the following statements best differentiates testing from debugging?", fontsize=10)
    y += 18
    p1.insert_text((60, y), "a) Testing fixes defects in the code while debugging executes tests.", fontsize=10)
    y += 16
    p1.insert_text((60, y), "b) Testing can trigger failures caused by defects; debugging finds, analyzes, and fixes defects.", fontsize=10)
    y += 16
    p1.insert_text((60, y), "c) Testing and debugging are identical development activities.", fontsize=10)
    y += 16
    p1.insert_text((60, y), "d) Debugging replaces confirmation testing after fixes.", fontsize=10)
    y += 16
    p1.insert_text((50, y), "Select ONE option.", fontsize=9)

    y += 32
    p1.insert_text((50, y), "Question #2 (1 Point)", fontsize=12, fontname="hebo")
    y += 20
    p1.insert_text((50, y), "Which of the following is a typical test objective?", fontsize=10)
    y += 18
    p1.insert_text((60, y), "a) Triggering failures and finding defects in the test object.", fontsize=10)
    y += 16
    p1.insert_text((60, y), "b) Proving the complete absence of all defects.", fontsize=10)
    y += 16
    p1.insert_text((60, y), "c) Eliminating the need for requirements reviews.", fontsize=10)
    y += 16
    p1.insert_text((60, y), "d) Replacing configuration management.", fontsize=10)
    y += 16
    p1.insert_text((50, y), "Select ONE option.", fontsize=9)

    p2 = qdoc.new_page()
    p2.insert_text((50, 35), "Sample Exam – Questions   Certified Tester Foundation Level", fontsize=8)
    p2.insert_text((50, 815), "Version 1.5   Page 2 of 2   © International Software Testing Qualifications Board", fontsize=8)
    y = 100
    p2.insert_text((50, y), "Question #3 (1 Point)", fontsize=12, fontname="hebo")
    y += 20
    p2.insert_text((50, y), "How does the chosen SDLC impact testing activities?", fontsize=10)
    y += 18
    p2.insert_text((60, y), "a) It has no effect on scope or timing of test activities.", fontsize=10)
    y += 16
    p2.insert_text((60, y), "b) It eliminates test planning in agile projects.", fontsize=10)
    y += 16
    p2.insert_text((60, y), "c) It impacts the scope and timing of test activities.", fontsize=10)
    y += 16
    p2.insert_text((60, y), "d) It prevents static testing before coding.", fontsize=10)
    y += 16
    p2.insert_text((50, y), "Select ONE option.", fontsize=9)

    qdoc.save(str(q_path))
    qdoc.close()

    # --- Answers PDF (bordered ISTQB table layout) ---
    adoc = fitz.open()
    ap1 = adoc.new_page()
    ap1.insert_text((50, 35), "Sample Exam – Answers   Certified Tester Foundation Level", fontsize=8)
    ap1.insert_text((50, 75), "Answer Key & Rationales", fontsize=13, fontname="hebo")

    # Draw a real bordered table so PyMuPDF find_tables() parses it natively
    col_xs = [45, 95, 145, 415, 485, 550]
    row_ys = [95, 125, 195, 265, 335]

    for y_line in row_ys:
        ap1.draw_line((col_xs[0], y_line), (col_xs[-1], y_line))
    for x_line in col_xs:
        ap1.draw_line((x_line, row_ys[0]), (x_line, row_ys[-1]))

    table_data = [
        ["Question #", "Correct Answer", "Explanation / Rationale", "LO", "K-Level"],
        ["1", "b", "b) Is correct. Testing triggers failures; debugging finds and fixes defects.", "FL-1.1.2", "K2"],
        ["2", "a", "a) Is correct. Triggering failures and finding defects is a typical objective.", "FL-1.1.1", "K1"],
        ["3", "c", "c) Is correct. The SDLC choice impacts scope and timing of test activities.", "FL-2.1.3", "K2"],
    ]

    for r_idx, row in enumerate(table_data):
        top_y = row_ys[r_idx] + 4
        bot_y = row_ys[r_idx + 1] - 4
        for c_idx, cell_text in enumerate(row):
            rect = fitz.Rect(col_xs[c_idx] + 3, top_y, col_xs[c_idx + 1] - 3, bot_y)
            ap1.insert_textbox(rect, cell_text, fontsize=8.5)

    adoc.save(str(a_path))
    adoc.close()
    return q_path, a_path


def _create_astqb_style_sample_pdfs(tmp_path: Path) -> tuple[Path, Path]:
    """Build synthetic ASTQB Sample Exam 3/4 style Questions + prose Answers PDFs."""
    q_path = tmp_path / "ASTQB_Sample_Exam_3_Questions.pdf"
    a_path = tmp_path / "ASTQB_Sample_Exam_3_Answers.pdf"

    # --- ASTQB Questions PDF (1. ..., A.-D. options) ---
    qdoc = fitz.open()
    p1 = qdoc.new_page()
    p1.insert_text((50, 35), "ASTQB CTFL v4.0 Sample Exam 3", fontsize=8)
    y = 95
    p1.insert_text((50, y), "1. Which activity locates, analyzes, and fixes defects in source code?", fontsize=10)
    y += 18
    p1.insert_text((65, y), "A. Confirmation testing", fontsize=10)
    y += 16
    p1.insert_text((65, y), "B. Static analysis", fontsize=10)
    y += 16
    p1.insert_text((65, y), "C. Debugging", fontsize=10)
    y += 16
    p1.insert_text((65, y), "D. Regression testing", fontsize=10)

    y += 30
    p1.insert_text((50, y), "2. Why must testing be adapted to the chosen SDLC?", fontsize=10)
    y += 18
    p1.insert_text((65, y), "A. Because the SDLC impacts scope and timing of test activities", fontsize=10)
    y += 16
    p1.insert_text((65, y), "B. Because sequential models prohibit component testing", fontsize=10)
    y += 16
    p1.insert_text((65, y), "C. Because iterative models never use static testing", fontsize=10)
    y += 16
    p1.insert_text((65, y), "D. Because test levels cannot be repeated", fontsize=10)
    qdoc.save(str(q_path))
    qdoc.close()

    # --- ASTQB Answers PDF (prose layout with LO & K-level lines) ---
    adoc = fitz.open()
    ap1 = adoc.new_page()
    ap1.insert_text((50, 35), "ASTQB CTFL v4.0 Sample Exam 3 Answers", fontsize=8)
    y = 95
    ap1.insert_text((50, y), "1. Correct Answer: C", fontsize=10, fontname="hebo")
    y += 16
    ap1.insert_text((50, y), "LO: FL-1.1.2  K-Level: K2", fontsize=9.5)
    y += 16
    ap1.insert_text(
        (50, y),
        "Explanation: C is correct because debugging is the development activity that finds, analyzes, and fixes defects.",
        fontsize=9.5,
    )

    y += 30
    ap1.insert_text((50, y), "2. Correct Answer: A", fontsize=10, fontname="hebo")
    y += 16
    ap1.insert_text((50, y), "LO: FL-2.1.1  K-Level: K2", fontsize=9.5)
    y += 16
    ap1.insert_text(
        (50, y),
        "Explanation: A is correct because the choice of SDLC impacts the scope and timing of test activities.",
        fontsize=9.5,
    )
    adoc.save(str(a_path))
    adoc.close()
    return q_path, a_path


def test_paired_parsing_istqb_and_astqb_formats(tmp_path: Path) -> None:
    """(a) Verify paired Question + Answer PDF parsing for both ISTQB A-D and ASTQB 3/4 layouts."""
    # ISTQB A-D layout (Question #N (1 Point), a)-d), bordered Answers table)
    istqb_q, istqb_a = _create_istqb_style_sample_pdfs(tmp_path)
    istqb_parsed = parse_sample_exam_pair(istqb_q, istqb_a)

    assert istqb_parsed["total_pages"] == 2
    assert len(istqb_parsed["questions"]) == 3
    q1, q2, q3 = istqb_parsed["questions"]

    assert q1["question_number"] == 1
    assert q1["page_number"] == 1
    assert q1["correct_option"] == "B"
    assert q1["lo_code"] == "FL-1.1.2"
    assert q1["k_level"] == "K2"
    assert "differentiates testing from debugging" in q1["stem"]
    assert set(q1["options"].keys()) == {"A", "B", "C", "D"}
    assert "debugging finds" in q1["official_explanation"].lower()

    assert q3["question_number"] == 3
    assert q3["page_number"] == 2
    assert q3["correct_option"] == "C"
    assert q3["lo_code"] == "FL-2.1.3"
    assert q3["k_level"] == "K2"

    # ASTQB 3/4 layout (1. ..., A.-D., prose Answers PDF)
    astqb_q, astqb_a = _create_astqb_style_sample_pdfs(tmp_path)
    astqb_parsed = parse_sample_exam_pair(astqb_q, astqb_a)

    assert len(astqb_parsed["questions"]) == 2
    aq1, aq2 = astqb_parsed["questions"]
    assert aq1["question_number"] == 1
    assert aq1["correct_option"] == "C"
    assert aq1["lo_code"] == "FL-1.1.2"
    assert aq1["k_level"] == "K2"
    assert "Debugging" in aq1["options"]["C"]
    assert "development activity" in aq1["official_explanation"]

    assert aq2["question_number"] == 2
    assert aq2["correct_option"] == "A"
    assert aq2["lo_code"] == "FL-2.1.1"

    # Verify page image rendering produces valid PNG bytes
    png_bytes = render_pdf_page_png(istqb_q, page_number=2)
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")


def test_sample_exam_endpoints_hiding_grading_lo_mapping_and_shared_missed_los(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(b) GET hides answers before submission; (c) POST submit grades at 65%, maps LOs, and persists Missed LOs."""
    import app.main as main_mod
    from tests.test_pipeline import _create_synthetic_istqb_pdf

    test_db = WorkbenchDB(db_path=tmp_path / "sample_exam_test.sqlite")
    test_store = SyllabusVectorStore(index_dir=tmp_path / "sample_exam_faiss")

    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod, "vector_store", test_store)
    monkeypatch.setattr(main_mod.settings, "embedding_provider", "local")
    monkeypatch.setattr(main_mod.settings, "uploads_dir", tmp_path / "uploads")
    monkeypatch.setattr(main_mod.settings, "sample_exams_dir", tmp_path / "uploads" / "sample_exams")

    client = TestClient(main_mod.app)

    # First upload synthetic syllabus PDF (has sections 1.1.1, 1.1.2, 2.1, 2.1.1 — note NO 2.1.3,
    # so FL-2.1.3 tests section-prefix fallback to "2.1" while FL-1.1.2 tests exact LO match!)
    syllabus_pdf = _create_synthetic_istqb_pdf(tmp_path / "syllabus.pdf")
    with syllabus_pdf.open("rb") as f:
        syl_resp = client.post(
            "/upload", files={"file": ("ISTQB_CTFL_v4.0.1.pdf", f, "application/pdf")}
        )
    assert syl_resp.status_code == 200, syl_resp.text

    # Upload ISTQB sample exam pair
    q_pdf, a_pdf = _create_istqb_style_sample_pdfs(tmp_path)
    with q_pdf.open("rb") as qf, a_pdf.open("rb") as af:
        up_resp = client.post(
            "/api/sample-exams/upload",
            data={"title": "ISTQB CTFL v4.0.1 Sample Exam A"},
            files={
                "questions_pdf": (q_pdf.name, qf, "application/pdf"),
                "answers_pdf": (a_pdf.name, af, "application/pdf"),
            },
        )
    assert up_resp.status_code == 200, up_resp.text
    up_data = up_resp.json()
    assert up_data["parsed_count"] == 3
    exam_id = up_data["exam"]["exam_id"]

    # List exams
    list_resp = client.get("/api/sample-exams")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["exams"]) == 1
    assert list_resp.json()["exams"][0]["attempts_count"] == 0
    assert list_resp.json()["exams"][0]["best_score_percent"] is None

    # (b) GET /api/sample-exams/{exam_id} MUST NOT leak correct_option or official_explanation
    detail_resp = client.get(f"/api/sample-exams/{exam_id}")
    assert detail_resp.status_code == 200
    detail_data = detail_resp.json()
    assert len(detail_data["questions"]) == 3
    for q in detail_data["questions"]:
        assert "correct_option" not in q
        assert "official_explanation" not in q
        assert set(q["options"].keys()) == {"A", "B", "C", "D"}

    # Verify page image endpoint returns PNG
    img_resp = client.get(f"/api/sample-exams/{exam_id}/page-image/1")
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"] == "image/png"
    assert img_resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    # (c) First submit: 1/3 correct (33.3% -> FAIL < 65%), failing Q#1 (FL-1.1.2) and Q#3 (FL-2.1.3)
    fail_submit = client.post(
        f"/api/sample-exams/{exam_id}/submit",
        json={
            "elapsed_seconds": 420,
            "answers": [
                {"question_number": 1, "selected_option": "A"},  # WRONG (key is B, FL-1.1.2 -> exact 1.1.2)
                {"question_number": 2, "selected_option": "A"},  # CORRECT (key is A, FL-1.1.1)
                {"question_number": 3, "selected_option": None}, # UNANSWERED / WRONG (key is C, FL-2.1.3 -> fallback 2.1)
            ],
        },
    )
    assert fail_submit.status_code == 200, fail_submit.text
    fail_data = fail_submit.json()
    assert fail_data["total_questions"] == 3
    assert fail_data["answered_questions"] == 2
    assert fail_data["correct_count"] == 1
    assert fail_data["failed_count"] == 2
    assert fail_data["score_percent"] == 33.3
    assert fail_data["passed"] is False
    assert set(fail_data["newly_missed_los"]) == {"FL-1.1.2", "FL-2.1.3"}

    res_by_num = {r["question_number"]: r for r in fail_data["results"]}
    # Q1: exact LO match FL-1.1.2 -> section 1.1.2 (page 4 in synthetic syllabus)
    assert res_by_num[1]["is_correct"] is False
    assert res_by_num[1]["correct_option"] == "B"
    assert res_by_num[1]["added_to_missed_los"] is True
    assert res_by_num[1]["syllabus_section_id"] == "1.1.2"
    assert res_by_num[1]["syllabus_page_number"] == 4
    assert "debugging" in res_by_num[1]["official_explanation"].lower()

    # Q2: passed -> not added to missed LOs
    assert res_by_num[2]["is_correct"] is True
    assert res_by_num[2]["added_to_missed_los"] is False

    # Q3: prefix fallback FL-2.1.3 -> section 2.1 (page 5 in synthetic syllabus)
    assert res_by_num[3]["is_correct"] is False
    assert res_by_num[3]["correct_option"] == "C"
    assert res_by_num[3]["added_to_missed_los"] is True
    assert res_by_num[3]["syllabus_section_id"] == "2.1"
    assert res_by_num[3]["syllabus_page_number"] == 5

    # Verify BOTH failed LOs persisted into the EXISTING shared Missed LOs table (`GET /missed-los`)
    missed_resp = client.get("/missed-los")
    assert missed_resp.status_code == 200
    missed_codes = {item["lo_code"] for item in missed_resp.json()["items"]}
    assert {"FL-1.1.2", "FL-2.1.3"}.issubset(missed_codes)

    # Second submit: 2/3 correct (66.7% -> PASS >= 65%)
    pass_submit = client.post(
        f"/api/sample-exams/{exam_id}/submit",
        json={
            "elapsed_seconds": 300,
            "answers": [
                {"question_number": 1, "selected_option": "B"},  # CORRECT
                {"question_number": 2, "selected_option": "A"},  # CORRECT
                {"question_number": 3, "selected_option": "D"},  # WRONG
            ],
        },
    )
    assert pass_submit.status_code == 200
    pass_data = pass_submit.json()
    assert pass_data["correct_count"] == 2
    assert pass_data["failed_count"] == 1
    assert pass_data["score_percent"] == 66.7
    assert pass_data["passed"] is True

    # List endpoint reflects attempts_count == 2 and best_score_percent == 66.7 (PASS)
    list_after = client.get("/api/sample-exams").json()["exams"][0]
    assert list_after["attempts_count"] == 2
    assert list_after["best_score_percent"] == 66.7
    assert list_after["best_passed"] is True

    # DELETE removes DB rows & saved PDF directory
    del_resp = client.delete(f"/api/sample-exams/{exam_id}")
    assert del_resp.status_code == 200
    assert client.get(f"/api/sample-exams/{exam_id}").status_code == 404
    assert not (tmp_path / "uploads" / "sample_exams" / exam_id).exists()


def _create_astqb_v3_layout_synthetic_pdfs(tmp_path: Path) -> tuple[Path, Path]:
    """Build purely synthetic PDFs mirroring the exact structural layout of ASTQB Sample Exam 3.

    Structural characteristics covered (all dummy text, zero real exam wording):
    - Cover page followed by numbered questions (1., 2., ...) with lowercase a.-d. options
    - Repeated running footers (Copyright ASTQB, - N -, All Rights Reserved, Sample Exam #3 ...)
    - Answers PDF repeating each question stem + options a.-d. (with wrapped option d. lines)
      before prose rationale ("C is correct per the syllabus.", lowercase "a is correct.",
      and direct-assertion style "D is a project factor. The other three are product factors.")
    - Question stem starting with "3. A metric ..." (regression guard against matching article "A")
    - Wrapped option d. continuation starting with "e.g.," (regression guard against fake option E)
    - Line-wrapped Learning Objective code ("FL-\\n1.1.2 (K2)")
    """
    q_path = tmp_path / "Synthetic_ASTQB_Layout_Questions.pdf"
    a_path = tmp_path / "Synthetic_ASTQB_Layout_Answers.pdf"

    def _add_astqb_footer(page: fitz.Page, page_label: int, doc_label: str) -> None:
        page.insert_text((50, 748), f"ISTQB Foundation Level v4.0.1 Sample Exam #3 {doc_label}", fontsize=8)
        page.insert_text((50, 762), "Copyright ASTQB,", fontsize=8)
        page.insert_text((280, 762), f"- {page_label} -", fontsize=8)
        page.insert_text((450, 762), "All Rights Reserved", fontsize=8)

    # --- Questions PDF ---
    qdoc = fitz.open()
    cover = qdoc.new_page()
    cover.insert_text((72, 180), "ISTQB Foundation Level v4.0.1 Sample Exam #3 Questions", fontsize=14)
    cover.insert_text((72, 210), "40 questions, 40 points", fontsize=11)

    qp1 = qdoc.new_page()
    y = 78
    qp1.insert_text((72, y), "1. Dummy stem one asking about alpha concepts?", fontsize=10.5)
    y += 22
    qp1.insert_text((90, y), "a. Alpha option one", fontsize=10)
    y += 18
    qp1.insert_text((90, y), "b. Alpha option two", fontsize=10)
    y += 18
    qp1.insert_text((90, y), "c. Alpha option three", fontsize=10)
    y += 18
    qp1.insert_text((90, y), "d. Alpha option four with wrapped line", fontsize=10)
    y += 14
    qp1.insert_text((104, y), "e.g., synthetic example continuation text", fontsize=10)

    y += 38
    qp1.insert_text((72, y), "2. Dummy stem two asking about beta concepts?", fontsize=10.5)
    y += 22
    qp1.insert_text((90, y), "a. Beta option one", fontsize=10)
    y += 18
    qp1.insert_text((90, y), "b. Beta option two", fontsize=10)
    y += 18
    qp1.insert_text((90, y), "c. Beta option three", fontsize=10)
    y += 18
    qp1.insert_text((90, y), "d. Beta option four", fontsize=10)
    _add_astqb_footer(qp1, 2, "Questions")

    qp2 = qdoc.new_page()
    y = 78
    qp2.insert_text((72, y), "3. A metric measuring synthetic gamma counts belongs where?", fontsize=10.5)
    y += 22
    qp2.insert_text((90, y), "a. Gamma stage one", fontsize=10)
    y += 18
    qp2.insert_text((90, y), "b. Gamma stage two", fontsize=10)
    y += 18
    qp2.insert_text((90, y), "c. Gamma stage three", fontsize=10)
    y += 18
    qp2.insert_text((90, y), "d. Gamma stage four", fontsize=10)

    y += 38
    qp2.insert_text((72, y), "4. Which synthetic delta item represents a project factor?", fontsize=10.5)
    y += 22
    qp2.insert_text((90, y), "a. Delta product item one", fontsize=10)
    y += 18
    qp2.insert_text((90, y), "b. Delta product item two", fontsize=10)
    y += 18
    qp2.insert_text((90, y), "c. Delta product item three", fontsize=10)
    y += 18
    qp2.insert_text((90, y), "d. Delta project item four", fontsize=10)
    _add_astqb_footer(qp2, 3, "Questions")

    qdoc.save(str(q_path))
    qdoc.close()

    # --- Answers PDF (ASTQB repeated stem + options + prose rationale layout) ---
    adoc = fitz.open()
    acover = adoc.new_page()
    acover.insert_text((72, 180), "ISTQB Foundation Level v4.0.1 Sample Exam #3 Answers", fontsize=14)
    acover.insert_text((72, 210), "40 questions, 40 points", fontsize=11)

    ap1 = adoc.new_page()
    y = 78
    ap1.insert_text((72, y), "1.", fontsize=10.5)
    y += 18
    ap1.insert_text((72, y), "Dummy stem one asking about alpha concepts?", fontsize=10.5)
    y += 20
    ap1.insert_text((90, y), "a. Alpha option one", fontsize=10)
    y += 16
    ap1.insert_text((90, y), "b. Alpha option two", fontsize=10)
    y += 16
    ap1.insert_text((90, y), "c. Alpha option three", fontsize=10)
    y += 16
    ap1.insert_text((90, y), "d. Alpha option four with wrapped line", fontsize=10)
    y += 13
    ap1.insert_text((104, y), "e.g., synthetic example continuation text", fontsize=10)
    y += 28
    ap1.insert_text((72, y), "C is correct per the syllabus. Dummy rationale explaining why option C fits.", fontsize=10)
    y += 15
    ap1.insert_text((72, y), "FL-1.1.1 (K1) Synthetic learning objective description one", fontsize=10)

    y += 42
    ap1.insert_text((72, y), "2.", fontsize=10.5)
    y += 18
    ap1.insert_text((72, y), "Dummy stem two asking about beta concepts?", fontsize=10.5)
    y += 20
    ap1.insert_text((90, y), "a. Beta option one", fontsize=10)
    y += 16
    ap1.insert_text((90, y), "b. Beta option two", fontsize=10)
    y += 16
    ap1.insert_text((90, y), "c. Beta option three", fontsize=10)
    y += 16
    ap1.insert_text((90, y), "d. Beta option four", fontsize=10)
    y += 28
    ap1.insert_text((72, y), "a is correct. Lowercase leading rationale letter and wrapped LO code FL-", fontsize=10)
    y += 15
    ap1.insert_text((72, y), "1.1.2 (K2) Synthetic learning objective description two", fontsize=10)
    _add_astqb_footer(ap1, 2, "Answers")

    ap2 = adoc.new_page()
    y = 78
    ap2.insert_text((72, y), "3. A metric measuring synthetic gamma counts belongs where?", fontsize=10.5)
    y += 20
    ap2.insert_text((90, y), "a. Gamma stage one", fontsize=10)
    y += 16
    ap2.insert_text((90, y), "b. Gamma stage two", fontsize=10)
    y += 16
    ap2.insert_text((90, y), "c. Gamma stage three", fontsize=10)
    y += 16
    ap2.insert_text((90, y), "d. Gamma stage four", fontsize=10)
    y += 28
    ap2.insert_text((72, y), "C is correct. Leading article A in the question stem must not override C.", fontsize=10)
    y += 15
    ap2.insert_text((72, y), "FL-2.1.1 (K1) Synthetic learning objective description three", fontsize=10)

    y += 42
    ap2.insert_text((72, y), "4. Which synthetic delta item represents a project factor?", fontsize=10.5)
    y += 20
    ap2.insert_text((90, y), "a. Delta product item one", fontsize=10)
    y += 16
    ap2.insert_text((90, y), "b. Delta product item two", fontsize=10)
    y += 16
    ap2.insert_text((90, y), "c. Delta product item three", fontsize=10)
    y += 16
    ap2.insert_text((90, y), "d. Delta project item four", fontsize=10)
    y += 28
    ap2.insert_text((72, y), "D is a project factor. The other three are product factors. FL-2.1.2 (K2)", fontsize=10)
    y += 15
    ap2.insert_text((72, y), "Synthetic learning objective description four", fontsize=10)
    _add_astqb_footer(ap2, 3, "Answers")

    adoc.save(str(a_path))
    adoc.close()
    return q_path, a_path


def test_astqb_v3_repeated_options_layout_parsing(tmp_path: Path) -> None:
    """Verify ASTQB Sample Exam 3 structural layout (repeated options, footers, edge cases)."""
    q_pdf, a_pdf = _create_astqb_v3_layout_synthetic_pdfs(tmp_path)
    parsed = parse_sample_exam_pair(q_pdf, a_pdf)

    assert len(parsed["questions"]) == 4
    assert parsed["warnings"] == []

    by_num = {q["question_number"]: q for q in parsed["questions"]}

    # Q1: standard "C is correct per the syllabus." + "e.g.," continuation must NOT create option E
    assert by_num[1]["correct_option"] == "C"
    assert by_num[1]["lo_code"] == "FL-1.1.1"
    assert by_num[1]["k_level"] == "K1"
    assert set(by_num[1]["options"].keys()) == {"A", "B", "C", "D"}
    assert "e.g., synthetic example" in by_num[1]["options"]["D"]
    assert by_num[1]["official_explanation"].startswith("C is correct per the syllabus.")
    assert "a. Alpha option one" not in by_num[1]["official_explanation"]

    # Q2: lowercase "a is correct." + line-wrapped "FL-\n1.1.2"
    assert by_num[2]["correct_option"] == "A"
    assert by_num[2]["lo_code"] == "FL-1.1.2"
    assert by_num[2]["k_level"] == "K2"
    assert by_num[2]["official_explanation"].startswith("a is correct.")

    # Q3: stem starting with "3. A metric ..." must still parse answer C (not article "A")
    assert by_num[3]["correct_option"] == "C"
    assert by_num[3]["lo_code"] == "FL-2.1.1"
    assert by_num[3]["k_level"] == "K1"

    # Q4: direct assertion without the word "correct" ("D is a project factor.")
    assert by_num[4]["correct_option"] == "D"
    assert by_num[4]["lo_code"] == "FL-2.1.2"
    assert by_num[4]["k_level"] == "K2"
    assert by_num[4]["official_explanation"].startswith("D is a project factor.")

    # Verify running ASTQB footers never leak into stems, options, or explanations
    for q in parsed["questions"]:
        combined = " ".join([q["stem"], q["official_explanation"], *q["options"].values()])
        assert "Copyright ASTQB" not in combined
        assert "All Rights Reserved" not in combined
        assert "- 2 -" not in combined
        assert "- 3 -" not in combined


def _create_multi_select_five_option_pdfs(tmp_path: Path) -> tuple[Path, Path]:
    """Build synthetic 5-option (A-E) + 'Select TWO options' Questions and Answers PDFs."""
    q_path = tmp_path / "Synthetic_MultiSelect_Questions.pdf"
    a_path = tmp_path / "Synthetic_MultiSelect_Answers.pdf"

    qdoc = fitz.open()
    p1 = qdoc.new_page()
    y = 90
    p1.insert_text((50, y), "Question #1 (1 Point)", fontsize=12, fontname="hebo")
    y += 18
    p1.insert_text((50, y), "Which TWO of the following dummy items are valid?", fontsize=10)
    y += 18
    p1.insert_text((60, y), "a) First valid item", fontsize=10)
    y += 15
    p1.insert_text((60, y), "b) Invalid distractor one", fontsize=10)
    y += 15
    p1.insert_text((60, y), "c) Invalid distractor two", fontsize=10)
    y += 15
    p1.insert_text((60, y), "d) Invalid distractor three", fontsize=10)
    y += 15
    p1.insert_text((60, y), "e) Second valid item", fontsize=10)
    y += 16
    p1.insert_text((50, y), "Select TWO options.", fontsize=9.5)

    y += 32
    p1.insert_text((50, y), "Question #2 (1 Point)", fontsize=12, fontname="hebo")
    y += 18
    p1.insert_text((50, y), "Which single dummy item is correct?", fontsize=10)
    y += 18
    p1.insert_text((60, y), "a) Wrong one", fontsize=10)
    y += 15
    p1.insert_text((60, y), "b) Wrong two", fontsize=10)
    y += 15
    p1.insert_text((60, y), "c) Right answer", fontsize=10)
    y += 15
    p1.insert_text((60, y), "d) Wrong three", fontsize=10)
    y += 16
    p1.insert_text((50, y), "Select ONE option.", fontsize=9.5)
    qdoc.save(str(q_path))
    qdoc.close()

    # Bordered table Answers PDF with multi-select cell "a, e"
    adoc = fitz.open()
    ap1 = adoc.new_page()
    col_xs = [45, 95, 155, 415, 485, 550]
    row_ys = [90, 120, 195, 265]
    for y_line in row_ys:
        ap1.draw_line((col_xs[0], y_line), (col_xs[-1], y_line))
    for x_line in col_xs:
        ap1.draw_line((x_line, row_ys[0]), (x_line, row_ys[-1]))

    rows = [
        ["Question #", "Correct Answer", "Explanation / Rationale", "LO", "K-Level"],
        ["1", "a, e", "A and E are correct because both are valid synthetic items.", "FL-1.1.1", "K2"],
        ["2", "c", "c) Is correct because it is the single valid item.", "FL-1.1.2", "K1"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, cell in enumerate(row):
            rect = fitz.Rect(col_xs[c_idx] + 3, row_ys[r_idx] + 4, col_xs[c_idx + 1] - 3, row_ys[r_idx + 1] - 4)
            ap1.insert_textbox(rect, cell, fontsize=8.5)
    adoc.save(str(a_path))
    adoc.close()
    return q_path, a_path


def test_five_option_and_multi_select_parsing_and_grading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify A-E 5-option extraction, Select TWO multi-select API contract, and exact-set grading."""
    import app.main as main_mod

    test_db = WorkbenchDB(db_path=tmp_path / "multiselect_test.sqlite")
    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod.settings, "sample_exams_dir", tmp_path / "uploads" / "sample_exams")

    q_pdf, a_pdf = _create_multi_select_five_option_pdfs(tmp_path)
    parsed = parse_sample_exam_pair(q_pdf, a_pdf)
    assert len(parsed["questions"]) == 2
    assert parsed["warnings"] == []
    assert set(parsed["questions"][0]["options"].keys()) == {"A", "B", "C", "D", "E"}
    assert parsed["questions"][0]["correct_option"] == "A, E"
    assert parsed["questions"][0]["select_count"] == 2
    assert set(parsed["questions"][1]["options"].keys()) == {"A", "B", "C", "D"}
    assert parsed["questions"][1]["correct_option"] == "C"
    assert parsed["questions"][1]["select_count"] == 1

    # Also test ASTQB prose multi-select extraction ("B and E are correct")
    astqb_q = tmp_path / "astqb_ms_q.pdf"
    astqb_a = tmp_path / "astqb_ms_a.pdf"
    qd = fitz.open()
    qp = qd.new_page()
    qp.insert_text((72, 80), "1. Pick TWO synthetic options:", fontsize=10)
    for idx, ch in enumerate(["a", "b", "c", "d", "e"]):
        qp.insert_text((90, 105 + idx * 16), f"{ch}. Synthetic choice {ch}", fontsize=10)
    qd.save(str(astqb_q))
    qd.close()
    ad = fitz.open()
    ap = ad.new_page()
    ap.insert_text((72, 80), "1. Pick TWO synthetic options:", fontsize=10)
    for idx, ch in enumerate(["a", "b", "c", "d", "e"]):
        ap.insert_text((90, 105 + idx * 16), f"{ch}. Synthetic choice {ch}", fontsize=10)
    ap.insert_text((72, 210), "B and E are correct. The other three are incorrect. FL-2.1.1 (K2)", fontsize=10)
    ad.save(str(astqb_a))
    ad.close()
    astqb_ms = parse_sample_exam_pair(astqb_q, astqb_a)
    assert len(astqb_ms["questions"]) == 1
    assert astqb_ms["questions"][0]["correct_option"] == "B, E"
    assert astqb_ms["questions"][0]["select_count"] == 2

    # End-to-end API upload -> GET (select_count exposed, answer hidden) -> POST submit grading
    client = TestClient(main_mod.app)
    with q_pdf.open("rb") as qf, a_pdf.open("rb") as af:
        up = client.post(
            "/api/sample-exams/upload",
            data={"title": "Synthetic Multi-Select Exam"},
            files={
                "questions_pdf": (q_pdf.name, qf, "application/pdf"),
                "answers_pdf": (a_pdf.name, af, "application/pdf"),
            },
        )
    assert up.status_code == 200, up.text
    exam_id = up.json()["exam"]["exam_id"]

    detail = client.get(f"/api/sample-exams/{exam_id}").json()
    assert detail["questions"][0]["select_count"] == 2
    assert set(detail["questions"][0]["options"].keys()) == {"A", "B", "C", "D", "E"}
    assert "correct_option" not in detail["questions"][0]
    assert detail["questions"][1]["select_count"] == 1
    assert set(detail["questions"][1]["options"].keys()) == {"A", "B", "C", "D"}

    # Partial multi-select ["A"] fails and records FL-1.1.1 as missed
    partial_sub = client.post(
        f"/api/sample-exams/{exam_id}/submit",
        json={
            "answers": [
                {"question_number": 1, "selected_options": ["A"]},
                {"question_number": 2, "selected_option": "C"},
            ]
        },
    )
    assert partial_sub.status_code == 200, partial_sub.text
    pdata = partial_sub.json()
    assert pdata["correct_count"] == 1
    assert pdata["failed_count"] == 1
    assert pdata["results"][0]["is_correct"] is False
    assert pdata["results"][0]["correct_option"] == "A, E"
    assert pdata["results"][0]["correct_options"] == ["A", "E"]
    assert pdata["results"][0]["selected_options"] == ["A"]
    assert pdata["newly_missed_los"] == ["FL-1.1.1"]

    # Full match regardless of order (["E", "A"]) passes!
    full_sub = client.post(
        f"/api/sample-exams/{exam_id}/submit",
        json={
            "answers": [
                {"question_number": 1, "selected_options": ["E", "A"]},
                {"question_number": 2, "selected_options": ["C"]},
            ]
        },
    )
    assert full_sub.status_code == 200, full_sub.text
    fdata = full_sub.json()
    assert fdata["correct_count"] == 2
    assert fdata["failed_count"] == 0
    assert fdata["passed"] is True
    assert fdata["results"][0]["is_correct"] is True
    assert fdata["results"][0]["selected_option"] == "A, E"
    assert fdata["results"][0]["selected_options"] == ["A", "E"]


def _make_dummy_png_bytes(width: int = 320, height: int = 140) -> bytes:
    """Create a synthetic solid-color PNG image in memory using PyMuPDF (no external deps)."""
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width, height), False)
    pix.clear_with(235)
    return pix.tobytes("png")


def test_astqb_v4_edge_cases_hash_header_space_lo_and_graphical_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Synthetic coverage for Sample Exam 4 quirks: '#N.' answer header, 'FL X.Y.Z' space LO, and multi-page graphical options."""
    import app.main as main_mod

    q_path = tmp_path / "Synthetic_ASTQB4_Questions.pdf"
    a_path = tmp_path / "Synthetic_ASTQB4_Answers.pdf"
    dummy_img = _make_dummy_png_bytes(320, 140)

    # --- Questions PDF ---
    qdoc = fitz.open()
    # Page 1: Q1 (normal text options)
    p1 = qdoc.new_page()
    p1.insert_text((72, 80), "1. Dummy question one with space-separated LO in answer key?", fontsize=10.5)
    p1.insert_text((90, 108), "a. First dummy option", fontsize=10)
    p1.insert_text((90, 126), "b. Second dummy option", fontsize=10)
    p1.insert_text((90, 144), "c. Third dummy option", fontsize=10)
    p1.insert_text((90, 162), "d. Fourth dummy option", fontsize=10)

    # Page 2: Q2 stem + graphical option a.
    p2 = qdoc.new_page()
    p2.insert_text((72, 80), "2. Which synthetic graphical table matches the dummy rules?", fontsize=10.5)
    p2.insert_text((90, 115), "a.", fontsize=10)
    p2.insert_image(fitz.Rect(110, 110, 430, 250), stream=dummy_img)

    # Page 3: Q2 graphical options b., c., d.
    p3 = qdoc.new_page()
    p3.insert_text((90, 90), "b.", fontsize=10)
    p3.insert_image(fitz.Rect(110, 80, 430, 220), stream=dummy_img)
    p3.insert_text((90, 255), "c.", fontsize=10)
    p3.insert_image(fitz.Rect(110, 245, 430, 385), stream=dummy_img)
    p3.insert_text((90, 420), "d.", fontsize=10)
    p3.insert_image(fitz.Rect(110, 410, 430, 550), stream=dummy_img)

    # Page 4: Q3 and Q4 (Q4 will have '#4.' in the Answers PDF)
    p4 = qdoc.new_page()
    p4.insert_text((72, 80), "3. Dummy question three preceding a hash-prefixed answer?", fontsize=10.5)
    p4.insert_text((90, 108), "a. Choice alpha", fontsize=10)
    p4.insert_text((90, 126), "b. Choice beta", fontsize=10)
    p4.insert_text((90, 144), "c. Choice gamma", fontsize=10)
    p4.insert_text((90, 162), "d. Choice delta", fontsize=10)

    p4.insert_text((72, 240), "4. Dummy question four with hash-prefixed answer key?", fontsize=10.5)
    p4.insert_text((90, 268), "a. Value 10", fontsize=10)
    p4.insert_text((90, 286), "b. Value 20", fontsize=10)
    p4.insert_text((90, 304), "c. Value 30", fontsize=10)
    p4.insert_text((90, 322), "d. Value 40", fontsize=10)
    qdoc.save(str(q_path))
    qdoc.close()

    # --- Answers PDF ---
    adoc = fitz.open()
    ap1 = adoc.new_page()
    ap1.insert_text((72, 80), "1. Dummy question one with space-separated LO in answer key?", fontsize=10.5)
    ap1.insert_text((90, 104), "a. First dummy option", fontsize=10)
    ap1.insert_text((90, 120), "b. Second dummy option", fontsize=10)
    ap1.insert_text((90, 136), "c. Third dummy option", fontsize=10)
    ap1.insert_text((90, 152), "d. Fourth dummy option", fontsize=10)
    ap1.insert_text((90, 190), "C is correct. Dummy explanation one. FL 1.1.2 (K2) Dummy LO summary", fontsize=10)

    ap1.insert_text((72, 260), "2. Which synthetic graphical table matches the dummy rules?", fontsize=10.5)
    ap1.insert_text((90, 286), "B is correct. Graphical table B satisfies all synthetic rules. FL-4.2.3 (K3)", fontsize=10)

    ap2 = adoc.new_page()
    ap2.insert_text((72, 80), "3. Dummy question three preceding a hash-prefixed answer?", fontsize=10.5)
    ap2.insert_text((90, 104), "a. Choice alpha", fontsize=10)
    ap2.insert_text((90, 120), "b. Choice beta", fontsize=10)
    ap2.insert_text((90, 136), "c. Choice gamma", fontsize=10)
    ap2.insert_text((90, 152), "d. Choice delta", fontsize=10)
    ap2.insert_text((90, 190), "B is correct. Only B applies to question three. FL-5.4.1 (K2)", fontsize=10)

    ap3 = adoc.new_page()
    ap3.insert_text((72, 80), "#4. Dummy question four with hash-prefixed answer key?", fontsize=10.5)
    ap3.insert_text((90, 104), "a. Value 10", fontsize=10)
    ap3.insert_text((90, 120), "b. Value 20", fontsize=10)
    ap3.insert_text((90, 136), "c. Value 30", fontsize=10)
    ap3.insert_text((90, 152), "d. Value 40", fontsize=10)
    ap3.insert_text((90, 190), "C is correct. Hash-prefixed item four parses independently. FL-5.1.4 (K3)", fontsize=10)
    adoc.save(str(a_path))
    adoc.close()

    parsed = parse_sample_exam_pair(q_path, a_path)
    assert len(parsed["questions"]) == 4
    assert parsed["warnings"] == []

    by_num = {q["question_number"]: q for q in parsed["questions"]}
    # Q1: space-separated "FL 1.1.2" normalized to "FL-1.1.2"
    assert by_num[1]["correct_option"] == "C"
    assert by_num[1]["lo_code"] == "FL-1.1.2"
    assert by_num[1]["k_level"] == "K2"
    assert by_num[1]["has_graphical_options"] is False

    # Q2: multi-page graphical options (p. 2 for A, p. 3 for B/C/D)
    assert by_num[2]["correct_option"] == "B"
    assert by_num[2]["lo_code"] == "FL-4.2.3"
    assert by_num[2]["k_level"] == "K3"
    assert by_num[2]["has_graphical_options"] is True
    assert by_num[2]["page_number"] == 2
    assert by_num[2]["page_numbers"] == [2, 3]
    assert by_num[2]["options"]["A"] == "Option A (see original PDF page 2)"
    assert by_num[2]["options"]["B"] == "Option B (see original PDF page 3)"
    assert by_num[2]["options"]["C"] == "Option C (see original PDF page 3)"
    assert by_num[2]["options"]["D"] == "Option D (see original PDF page 3)"

    # Q3 and #4 must NOT bleed into each other
    assert by_num[3]["correct_option"] == "B"
    assert by_num[3]["select_count"] == 1
    assert by_num[3]["lo_code"] == "FL-5.4.1"

    assert by_num[4]["correct_option"] == "C"
    assert by_num[4]["select_count"] == 1
    assert by_num[4]["lo_code"] == "FL-5.1.4"
    assert by_num[4]["k_level"] == "K3"

    # End-to-end API persistence & exposure of graphical metadata
    test_db = WorkbenchDB(db_path=tmp_path / "astqb4_edge_test.sqlite")
    monkeypatch.setattr(main_mod, "db", test_db)
    monkeypatch.setattr(main_mod.settings, "sample_exams_dir", tmp_path / "uploads" / "sample_exams")
    client = TestClient(main_mod.app)

    with q_path.open("rb") as qf, a_path.open("rb") as af:
        up = client.post(
            "/api/sample-exams/upload",
            data={"title": "Synthetic ASTQB 4 Edge Exam"},
            files={
                "questions_pdf": (q_path.name, qf, "application/pdf"),
                "answers_pdf": (a_path.name, af, "application/pdf"),
            },
        )
    assert up.status_code == 200, up.text
    up_data = up.json()
    assert up_data["parsed_count"] == 4
    assert up_data["warnings"] == []
    exam_id = up_data["exam"]["exam_id"]

    detail = client.get(f"/api/sample-exams/{exam_id}").json()
    q2_pub = next(q for q in detail["questions"] if q["question_number"] == 2)
    assert q2_pub["has_graphical_options"] is True
    assert q2_pub["page_numbers"] == [2, 3]
    assert "correct_option" not in q2_pub

    sub = client.post(
        f"/api/sample-exams/{exam_id}/submit",
        json={
            "answers": [
                {"question_number": 1, "selected_option": "C"},
                {"question_number": 2, "selected_option": "B"},
                {"question_number": 3, "selected_option": "B"},
                {"question_number": 4, "selected_option": "C"},
            ]
        },
    )
    assert sub.status_code == 200, sub.text
    sdata = sub.json()
    assert sdata["correct_count"] == 4
    assert sdata["passed"] is True
    q2_res = next(r for r in sdata["results"] if r["question_number"] == 2)
    assert q2_res["has_graphical_options"] is True
    assert q2_res["page_numbers"] == [2, 3]
