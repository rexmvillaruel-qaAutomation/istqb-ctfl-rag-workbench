# ISTQB CTFL v4.0.1 RAG Study Workbench

A local, dual-window **Retrieval-Augmented Generation (RAG)** study workbench and practice exam simulator designed to stay strictly grounded in the official 78-page **ISTQB Certified Tester Foundation Level (CTFL) v4.0.1** syllabus.

Built to eliminate AI hallucinations when studying technical standards—pairing a 100% verbatim syllabus reviewer with an interactive, source-verified question generator.

> **Status:** Currently running **locally** while additional features are being built and workflows are refined (not publicly deployed yet).

---

## Key Features

- **Structure-Aware Chunking:** Preserves complete syllabus sections, Learning Objectives (`FL-X.X.X`), and K-levels (K1–K3) without splitting sentences across page breaks, including landscape appendices.
- **Dual-Window Verbatim UI:** Side-by-side layout featuring:
  - **Left Window:** 100% verbatim syllabus reviewer with section navigation and full-text search.
  - **Right Window:** Official-style practice exam simulator supporting chapter drills, K-level filtering, and mock exams.
- **Zero-Hallucination Verification:** Every generated question passes an exact source-quote check (`exact_source_quote`) against the retrieved PDF chunk before appearing on screen.
- **Active Recall & Missed LO Tracker:** Persists wrong answers and missed Learning Objectives for targeted retesting.
- **Non-Destructive Key-Term Highlighting:** Visual `Highlights: ON / OFF` toggle in the reviewer that highlights high-yield ISTQB terminology and missed-LO quotes without altering the underlying verbatim text.

---

## Tech Stack

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS
- **Backend:** FastAPI (Python), SQLite, Pydantic
- **RAG & Vector Store:** FAISS, Gemini embeddings (`gemini-embedding-001`)
- **LLM:** Google Gemini (`gemini-3.5-flash-lite`, temperature `0.0`)
- **Testing:** `pytest` regression suite for pipeline verification
- **Development Workflow:** Accelerated with Google Antigravity

---

## Local Setup

### Prerequisites
- Python 3.11+
- Node.js 18+
- A Google Gemini API key (or compatible OpenAI endpoint)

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

Open `http://localhost:3000` in your browser, upload your official **ISTQB CTFL v4.0.1 PDF**, and start reviewing.

---

## Running Tests

From the `backend/` folder:
```bash
.\.venv\Scripts\pytest.exe
```

---

## Roadmap

- Multi-syllabus support with dynamic LO regex and isolated vector store namespaces for other ISTQB certifications (e.g., **CT-AI**, **CT-GenAI**).
- Enhanced scenario-based K2/K3 question generation with stem deduplication.
- Public deployment option once core features are finalized.

---

## Author

**Rex Melvin Villaruel**  
Original Concept, Architecture & Developer  
- GitHub: [@rexmvillaruel-qaAutomation](https://github.com/rexmvillaruel-qaAutomation)  
- Email: villaruelrexmelvin@gmail.com

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

> *Disclaimer: The official ISTQB® CTFL v4.0.1 Syllabus PDF is **not** included in this repository. Users must supply their own legally obtained copy for local indexing.*