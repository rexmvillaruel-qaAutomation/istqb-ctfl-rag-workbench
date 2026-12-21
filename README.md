# ISTQB CTFL v4.0.1 RAG Study & Exam Workbench

A strict, zero-hallucination Retrieval-Augmented Generation (RAG) study workbench designed to help QA professionals review the official **ISTQB Certified Tester Foundation Level (CTFL) Syllabus v4.0.1** verbatim and practice with official-style multiple-choice exams grounded **100% in the uploaded PDF**.

---

## Key Engineering Highlights

### 1. Structure-Aware PDF Parsing & Chunking (Calibrated to v4.0.1)
Standard fixed-size chunking splits Learning Objectives, numbered principles, and cross-page sentences mid-thought. This pipeline uses PyMuPDF (`fitz`) calibrated directly to the exact geometry and typography of the 78-page ISTQB CTFL v4.0.1 syllabus:
* **101 Sections Mapped 1-to-1:** Accurately reconstructs split-font 16pt Chapter/Appendix headings, 14pt section headers, and 12pt sub-sections matching the official Table of Contents.
* **64/64 Learning Objectives Intact:** Isolates 10pt Bold chapter-table LO group labels so they never hijack real headings, keeping every `FL-X.Y.Z` (`K1`–`K3`) Learning Objective indivisible.
* **0 Header/Footer Leaks:** Calibrated portrait and landscape margin bands (including Appendix B) eliminate running headers and page footers cleanly.
* **Cross-Page & Hyphen Repair:** Seamless sentence continuation joins across page breaks and hyphen-aware line joins (e.g., `risk-based`).
* **Exam Scope Isolation:** Scopes examinable `FL-X.Y.Z` metadata strictly to Chapters 1–6 (excluding Appendix C errata diffs).

### 2. Strict Anti-Hallucination Guardrails
* **Single Source of Truth:** All external knowledge and web search are disabled. Queries run with `temperature: 0.0` against retrieved syllabus chunks only.
* **Quote Verification Gate:** Every generated practice question must return an `exact_source_quote` and `page_number`. The backend programmatically verifies that the quote exists inside the retrieved chunk before displaying the question.
* **Verbatim Reviewer Mode:** The left pane renders unmodified PDF text directly—zero paraphrasing or summarizing of official definitions.

### 3. Dual-Window Study Interface
* **Left Window — Verbatim Syllabus Reviewer:** Hierarchical chapter/section tree, search, exact page citations, and clearly highlighted Learning Objectives (`FL-X.Y.Z`).
* **Right Window — Official-Style Practice Exam Simulator:**
  * **Practice Mode:** Immediate feedback with full breakdowns for the correct answer **and every distractor**, backed by exact PDF quotes.
  * **Mock Exam Mode:** Timed 60-minute, 40-question simulation with a 65% (26/40) passing score indicator.
  * **Targeted Drills:** Filter by Scope (Section / Chapter / Full Syllabus), Question Count, and Cognitive Level (`K1`, `K2`, `K3`).
  * **Missed LO Tracker:** Persists missed `FL-` codes locally for one-click retest drills.

---

## Tech Stack
* **Frontend:** Next.js (App Router), React, TypeScript, Tailwind CSS
* **Backend:** FastAPI (Python 3.11+)
* **PDF Parsing & RAG:** PyMuPDF (`fitz`), FAISS local vector store, LLM API (`GEMINI_API_KEY` or `OPENAI_API_KEY`)
* **Testing:** `pytest` regression suite covering chunking integrity, quote verification, and end-to-end API routes.

---

## Local Setup (Windows)

### 1. Clone the Repository
```cmd
git clone https://github.com/rexmvillaruel-qaAutomation/istqb-ctfl-rag-workbench.git
cd istqb-ctfl-rag-workbench
```

### 2. Configure the Backend (Terminal 1)
Copy the environment template and add your API key (`GEMINI_API_KEY` or `OPENAI_API_KEY`):
```cmd
copy backend\.env.example backend\.env
```
*(Note: PDF upload, verbatim browsing, and local FAISS search work even before adding an API key. A key is only required for generating practice questions.)*

Start the FastAPI server:
```cmd
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Configure & Start the Frontend (Terminal 2)
Open a second terminal from the project root:
```cmd
cd frontend
copy .env.example .env.local
npm run dev
```

### 4. Upload Your Syllabus PDF
1. Open **`http://localhost:3000`** in your browser.
2. Click **Upload Official Syllabus PDF** in the left panel.
3. Select your local copy of `ISTQB_CTFL_Syllabus_v4.0.1.pdf`.

---

## Running Verification Tests
To verify the PDF parser, chunker, anti-hallucination quote verifier, and FastAPI endpoints:
```cmd
cd backend
.\.venv\Scripts\pytest.exe -v
```

---

## Repository Hygiene & Copyright Notice
This repository does **not** include the copyrighted ISTQB CTFL Syllabus PDF, local vector indexes, or API keys. Ensure `.env`, `backend/uploads/*.pdf`, `faiss_index/`, and local study databases remain excluded via `.gitignore` before committing.

*(Built for personal exam preparation and QA/AI engineering portfolio demonstration.)*