# ISTQB CTFL v4.0.1 RAG Study Workbench

A local, dual-window **Retrieval-Augmented Generation (RAG)** study workbench, practice exam simulator, and official sample exam runner designed to stay strictly grounded in the official 78-page **ISTQB Certified Tester Foundation Level (CTFL) v4.0.1** syllabus.

Built to eliminate AI hallucinations when studying technical standards—pairing a 100% verbatim syllabus reviewer with an interactive, source-verified question generator and a closed-loop Missed Learning Objective (LO) tracker.

> **Status:** Currently running **locally** while additional features are being built and workflows are refined (not publicly deployed yet).

## Key Features

### 1. Verbatim Syllabus Reviewer & Structure-Aware RAG
* **Structure-Aware Chunking:** Preserves complete syllabus sections, Learning Objectives (`FL-X.Y.Z`), and K-levels (K1–K3) without splitting sentences across page breaks, including landscape appendices.
* **Dual-Window Verbatim UI:** Side-by-side layout featuring:
  * **Left Window:** 100% verbatim syllabus reviewer with chapter/section navigation and full-text search.
  * **Right Window:** Three dedicated exam modes — **Practice Mode**, **Mock Exam (40 Q · 60m)**, and **Official Sample Exams**.
* **Non-Destructive Key-Term Highlighting:** Visual `Highlights: ON / OFF` toggle in the reviewer that highlights high-yield ISTQB terminology and missed-LO quotes without altering the underlying verbatim text.

### 2. Zero-Hallucination Verification & Transparent Refusal Path
* **Exact Source-Quote Verification:** Every RAG-generated question must pass an exact `exact_source_quote` check against the retrieved PDF chunk before appearing on screen.
* **1-Retry Quote Recovery:** If a generated draft fails verification, the backend automatically performs up to 1 targeted retry, passing back the exact verbatim chunk with stricter word-for-word quote instructions.
* **Structured Refusal & "View Raw Chunk" Jump:** If a retry still fails, the unverified draft is permanently discarded and returned in structured `skipped_items` metadata (`section_id`, `page_number`, `reason`). The UI displays a clear amber notice with a one-click **View Raw Chunk** button that jumps the left-pane reviewer straight to that exact section and page for manual inspection.

### 3. Gemini API Resilience (Backoff + Model Fallback)
* **Exponential Backoff with Jitter:** Automatically retries transient `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED` high-demand errors (`2s → 4s → 8s`).
* **Automatic Model Fallback:** Configurable `GEMINI_FALLBACK_MODELS` chain (e.g., `gemini-2.5-flash,gemini-2.5-flash-lite`) so study sessions continue smoothly even when the primary model experiences traffic spikes, returning clean user-friendly messages if all models are temporarily unavailable.

### 4. Official Sample Exams Module (ASTQB & ISTQB) & Aligned Mock Exams
* **Paired PDF Ingestion:** Upload official **ASTQB Sample Exams (3 & 4)** and **ISTQB Sample Exams (A–D)** as paired Questions PDF + Answers PDF locally—zero LLM API cost and immune to API rate limits.
* **Full Format Support:** Parses 4-option (`A–D`), 5-option (`A–E`), and `"Select TWO options"` multi-select questions, along with official rationales, `FL-X.Y.Z` LO codes, and K-levels.
* **Inline Graphical PDF Page Preview:** Automatically detects graphical/table-based K3 questions (e.g., decision tables, state transition diagrams spanning multiple pages) and renders the original PDF page(s) at 150 DPI inline inside the question card with a full-size zoom lightbox.
* **Batch Submission & Closed-Loop Review (Both Mock Exam & Official Sample Exams):**
  * Answers remain strictly hidden until full exam submission (with optional 60-minute countdown timer and progress tracker).
  * Post-submission scorecard displays **Score**, **Percentage**, **PASS/FAIL (65% threshold)**, **Correct**, and **Failed** counts with an **All / Failed Only** filter.
  * Every failed question automatically syncs its `FL-X.Y.Z` LO to the shared SQLite **Missed LOs Tracker** (for targeted retesting in Practice Mode) and provides a **"Check in Syllabus"** button that jumps the Left Window directly to the matching syllabus section.

## Tech Stack

* **Frontend:** Next.js, React, TypeScript, Tailwind CSS
* **Backend:** FastAPI (Python), SQLite, Pydantic, PyMuPDF (`fitz`)
* **RAG & Vector Store:** FAISS, Gemini embeddings (`gemini-embedding-001`)
* **LLM:** Google Gemini (`gemini-3.5-flash-lite` with configurable `GEMINI_FALLBACK_MODELS`, temperature `0.0`)
* **Testing:** `pytest` regression suite (11 tests covering ingestion, chunking, 1-retry quote recovery, refusal paths, 503 backoff/fallback, ASTQB/ISTQB paired PDF parsing, multi-select grading, and LO-to-syllabus mapping)
* **Development Workflow:** Accelerated with Google Antigravity

## Local Setup

### Prerequisites
* Python 3.11+
* Node.js 18+
* A Google Gemini API key (or compatible OpenAI endpoint)

### 1. Backend Setup (`backend/`)
```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Create `backend/.env` and configure your keys:
```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODELS=gemini-2.5-flash,gemini-2.5-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_PROVIDER=gemini

CHUNK_TARGET_TOKENS=1100
CHUNK_MAX_TOKENS=1250
CHUNK_OVERLAP_TOKENS=200

BACKEND_HOST=127.0.0.1
BACKEND_PORT=8000
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

Start the FastAPI server:
```bash
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend Setup (`frontend/`)
Open a second terminal:
```bash
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

Open `http://localhost:3000` in your browser, upload your official **ISTQB CTFL v4.0.1 Syllabus PDF** (and optionally any paired **ASTQB / ISTQB Sample Exam PDFs** in the **Official Sample Exams** tab), and start reviewing.

## Running Tests

From the `backend/` folder:
```bash
.\.venv\Scripts\pytest.exe -v
```

## Roadmap
* Multi-syllabus support with dynamic LO regex and isolated vector store namespaces for other ISTQB certifications (e.g., **CT-AI**, **CT-GenAI**).
* Enhanced scenario-based K2/K3 question generation with stem deduplication.
* Public deployment option once core features are finalized.

## Author

**Rex Melvin Villaruel**  
Original Concept, Architecture & Developer
* GitHub: [@rexmvillaruel-qaAutomation](https://github.com/rexmvillaruel-qaAutomation)
* Email: villaruelrexmelvin@gmail.com

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

> *Disclaimer: Neither the official ISTQB® CTFL v4.0.1 Syllabus PDF nor any ASTQB/ISTQB Sample Exam PDFs are included in this repository (`backend/uploads/sample_exams/` and local databases are gitignored). Users must supply their own legally obtained copies for local study.*