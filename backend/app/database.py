"""SQLite persistence layer for syllabus structure, chunks, questions, and missed LOs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkbenchDB:
    """Lightweight SQLite store for verbatim syllabus data, generated exams, and LO mastery."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.sqlite_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode = WAL;
                PRAGMA foreign_keys = ON;

                CREATE TABLE IF NOT EXISTS syllabus_meta (
                    syllabus_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    title TEXT NOT NULL,
                    version TEXT NOT NULL,
                    total_pages INTEGER NOT NULL,
                    total_chapters INTEGER NOT NULL,
                    total_sections INTEGER NOT NULL,
                    total_los INTEGER NOT NULL,
                    total_chunks INTEGER NOT NULL,
                    embedding_provider TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sections (
                    section_id TEXT PRIMARY KEY,
                    sort_order INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    level INTEGER NOT NULL,
                    chapter INTEGER NOT NULL,
                    chapter_title TEXT NOT NULL,
                    parent_section_id TEXT,
                    page_start INTEGER NOT NULL,
                    page_end INTEGER NOT NULL,
                    verbatim_text TEXT NOT NULL,
                    page_segments_json TEXT NOT NULL,
                    lo_codes_json TEXT NOT NULL,
                    k_levels_json TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS learning_objectives (
                    lo_code TEXT PRIMARY KEY,
                    k_level TEXT NOT NULL,
                    description TEXT NOT NULL,
                    chapter INTEGER NOT NULL,
                    section_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    chunk_index INTEGER NOT NULL,
                    chapter INTEGER NOT NULL,
                    chapter_title TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    section_title TEXT NOT NULL,
                    parent_section_id TEXT,
                    lo_code TEXT NOT NULL,
                    lo_codes_json TEXT NOT NULL,
                    k_level TEXT NOT NULL,
                    k_levels_json TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    page_end INTEGER NOT NULL,
                    token_count INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    page_segments_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS generated_questions (
                    question_id TEXT PRIMARY KEY,
                    exam_set_id TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    stem TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    correct_option TEXT NOT NULL,
                    lo_code TEXT NOT NULL,
                    k_level TEXT NOT NULL,
                    chapter INTEGER NOT NULL,
                    chapter_title TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    section_title TEXT NOT NULL,
                    exact_source_quote TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    option_breakdowns_json TEXT NOT NULL,
                    verification_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS lo_performance (
                    lo_code TEXT PRIMARY KEY,
                    k_level TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    chapter INTEGER NOT NULL,
                    section_id TEXT NOT NULL,
                    section_title TEXT NOT NULL DEFAULT '',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    correct_count INTEGER NOT NULL DEFAULT 0,
                    missed_count INTEGER NOT NULL DEFAULT 0,
                    consecutive_correct INTEGER NOT NULL DEFAULT 0,
                    needs_review INTEGER NOT NULL DEFAULT 0,
                    missed_quotes_json TEXT NOT NULL DEFAULT '[]',
                    last_missed_at TEXT,
                    last_attempted_at TEXT
                );

                CREATE TABLE IF NOT EXISTS exam_sessions (
                    session_id TEXT PRIMARY KEY,
                    exam_set_id TEXT,
                    mode TEXT NOT NULL,
                    total_questions INTEGER NOT NULL,
                    correct_count INTEGER NOT NULL,
                    score_percent REAL NOT NULL,
                    passed INTEGER NOT NULL,
                    elapsed_seconds INTEGER,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sample_exams (
                    exam_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    questions_filename TEXT NOT NULL,
                    answers_filename TEXT NOT NULL,
                    questions_pdf_path TEXT NOT NULL,
                    answers_pdf_path TEXT NOT NULL,
                    total_pages INTEGER NOT NULL,
                    question_count INTEGER NOT NULL,
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sample_exam_questions (
                    question_id TEXT PRIMARY KEY,
                    exam_id TEXT NOT NULL,
                    question_number INTEGER NOT NULL,
                    stem TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    page_numbers_json TEXT NOT NULL DEFAULT '[]',
                    has_graphical_options INTEGER NOT NULL DEFAULT 0,
                    correct_option TEXT NOT NULL,
                    official_explanation TEXT NOT NULL DEFAULT '',
                    lo_code TEXT NOT NULL DEFAULT '',
                    k_level TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (exam_id) REFERENCES sample_exams(exam_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS sample_exam_attempts (
                    attempt_id TEXT PRIMARY KEY,
                    exam_id TEXT NOT NULL,
                    total_questions INTEGER NOT NULL,
                    answered_questions INTEGER NOT NULL,
                    correct_count INTEGER NOT NULL,
                    failed_count INTEGER NOT NULL,
                    score_percent REAL NOT NULL,
                    passed INTEGER NOT NULL,
                    elapsed_seconds INTEGER,
                    answers_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (exam_id) REFERENCES sample_exams(exam_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_sections_chapter ON sections(chapter);
                CREATE INDEX IF NOT EXISTS idx_chunks_section ON chunks(section_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_chapter ON chunks(chapter);
                CREATE INDEX IF NOT EXISTS idx_chunks_lo ON chunks(lo_code);
                CREATE INDEX IF NOT EXISTS idx_questions_exam_set ON generated_questions(exam_set_id);
                CREATE INDEX IF NOT EXISTS idx_lo_perf_review ON lo_performance(needs_review);
                CREATE INDEX IF NOT EXISTS idx_sample_q_exam ON sample_exam_questions(exam_id, question_number);
                CREATE INDEX IF NOT EXISTS idx_sample_att_exam ON sample_exam_attempts(exam_id);
                """
            )
            # Non-destructive schema migration for existing SQLite databases
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(lo_performance)").fetchall()
            }
            if "missed_quotes_json" not in cols:
                conn.execute(
                    "ALTER TABLE lo_performance ADD COLUMN missed_quotes_json TEXT NOT NULL DEFAULT '[]'"
                )
            sample_q_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(sample_exam_questions)").fetchall()
            }
            if "page_numbers_json" not in sample_q_cols:
                conn.execute(
                    "ALTER TABLE sample_exam_questions ADD COLUMN page_numbers_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "has_graphical_options" not in sample_q_cols:
                conn.execute(
                    "ALTER TABLE sample_exam_questions ADD COLUMN has_graphical_options INTEGER NOT NULL DEFAULT 0"
                )

    # ------------------------------------------------------------------
    # Syllabus & Sections
    # ------------------------------------------------------------------

    def replace_syllabus(
        self,
        meta: dict[str, Any],
        sections: list[dict[str, Any]],
        learning_objectives: list[dict[str, Any]],
        chunks: list[dict[str, Any]],
    ) -> None:
        """Replace active syllabus data while preserving historical LO tracker if desired."""
        with self._connect() as conn:
            conn.execute("DELETE FROM syllabus_meta")
            conn.execute("DELETE FROM sections")
            conn.execute("DELETE FROM learning_objectives")
            conn.execute("DELETE FROM chunks")

            conn.execute(
                """
                INSERT INTO syllabus_meta (
                    syllabus_id, filename, title, version, total_pages,
                    total_chapters, total_sections, total_los, total_chunks,
                    embedding_provider, uploaded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    meta["syllabus_id"],
                    meta["filename"],
                    meta["title"],
                    meta["version"],
                    meta["total_pages"],
                    meta["total_chapters"],
                    meta["total_sections"],
                    meta["total_los"],
                    meta["total_chunks"],
                    meta["embedding_provider"],
                    meta["uploaded_at"],
                ),
            )

            conn.executemany(
                """
                INSERT INTO sections (
                    section_id, sort_order, title, level, chapter, chapter_title,
                    parent_section_id, page_start, page_end, verbatim_text,
                    page_segments_json, lo_codes_json, k_levels_json, chunk_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s["section_id"],
                        idx,
                        s["title"],
                        s["level"],
                        s["chapter"],
                        s["chapter_title"],
                        s.get("parent_section_id"),
                        s["page_start"],
                        s["page_end"],
                        s["verbatim_text"],
                        json.dumps(s.get("page_segments", []), ensure_ascii=False),
                        json.dumps(s.get("lo_codes", []), ensure_ascii=False),
                        json.dumps(s.get("k_levels", []), ensure_ascii=False),
                        s.get("chunk_count", 0),
                    )
                    for idx, s in enumerate(sections)
                ],
            )

            conn.executemany(
                """
                INSERT OR REPLACE INTO learning_objectives (
                    lo_code, k_level, description, chapter, section_id, page_number
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        lo["lo_code"],
                        lo["k_level"],
                        lo["description"],
                        lo["chapter"],
                        lo["section_id"],
                        lo["page_number"],
                    )
                    for lo in learning_objectives
                ],
            )

            conn.executemany(
                """
                INSERT INTO chunks (
                    chunk_id, chunk_index, chapter, chapter_title, section_id,
                    section_title, parent_section_id, lo_code, lo_codes_json,
                    k_level, k_levels_json, page_number, page_end, token_count,
                    text, page_segments_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c["chunk_id"],
                        c["chunk_index"],
                        c["chapter"],
                        c["chapter_title"],
                        c["section_id"],
                        c["section_title"],
                        c.get("parent_section_id"),
                        c["lo_code"],
                        json.dumps(c.get("lo_codes", []), ensure_ascii=False),
                        c["k_level"],
                        json.dumps(c.get("k_levels", []), ensure_ascii=False),
                        c["page_number"],
                        c["page_end"],
                        c["token_count"],
                        c["text"],
                        json.dumps(c.get("page_segments", []), ensure_ascii=False),
                    )
                    for c in chunks
                ],
            )

    def get_syllabus_meta(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM syllabus_meta LIMIT 1").fetchone()
            return dict(row) if row else None

    def get_learning_objectives(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM learning_objectives ORDER BY chapter, lo_code"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_lo_by_code(self, lo_code: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM learning_objectives WHERE lo_code = ?", (lo_code,)
            ).fetchone()
            return dict(row) if row else None

    def get_sections(
        self,
        chapter: int | None = None,
        k_level: str | None = None,
        search: str | None = None,
        include_text: bool = True,
    ) -> list[dict[str, Any]]:
        lo_list = self.get_learning_objectives()
        los_by_section: dict[str, list[dict[str, Any]]] = {}
        for lo in lo_list:
            los_by_section.setdefault(lo["section_id"], []).append(lo)

        with self._connect() as conn:
            query = "SELECT * FROM sections"
            conditions: list[str] = []
            params: list[Any] = []

            if chapter is not None:
                conditions.append("chapter = ?")
                params.append(chapter)

            if search:
                like = f"%{search}%"
                conditions.append(
                    "(title LIKE ? OR section_id LIKE ? OR verbatim_text LIKE ? OR lo_codes_json LIKE ?)"
                )
                params.extend([like, like, like, like])

            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY sort_order ASC"

            rows = conn.execute(query, params).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["lo_codes"] = json.loads(item.pop("lo_codes_json"))
            item["k_levels"] = json.loads(item.pop("k_levels_json"))
            page_segments = json.loads(item.pop("page_segments_json"))
            item["learning_objectives"] = los_by_section.get(item["section_id"], [])

            if k_level and k_level != "ALL":
                if k_level not in item["k_levels"]:
                    continue

            if include_text:
                item["page_segments"] = page_segments
            else:
                item["verbatim_text"] = None
                item["page_segments"] = []

            results.append(item)
        return results

    def get_section(self, section_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sections WHERE section_id = ?", (section_id,)
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["lo_codes"] = json.loads(item.pop("lo_codes_json"))
            item["k_levels"] = json.loads(item.pop("k_levels_json"))
            item["page_segments"] = json.loads(item.pop("page_segments_json"))

            lo_rows = conn.execute(
                "SELECT * FROM learning_objectives WHERE section_id = ? ORDER BY lo_code",
                (section_id,),
            ).fetchall()
            item["learning_objectives"] = [dict(r) for r in lo_rows]
            return item

    def get_chunks(
        self,
        chapter: int | None = None,
        section_id: str | None = None,
        lo_codes: list[str] | None = None,
        k_level: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            query = "SELECT * FROM chunks"
            conditions: list[str] = []
            params: list[Any] = []

            if chapter is not None:
                conditions.append("chapter = ?")
                params.append(chapter)

            if section_id is not None:
                conditions.append(
                    "(section_id = ? OR parent_section_id = ? OR section_id LIKE ?)"
                )
                params.extend([section_id, section_id, f"{section_id}.%"])

            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY chunk_index ASC"
            rows = conn.execute(query, params).fetchall()

        chunks: list[dict[str, Any]] = []
        lo_filter_set = {code.upper() for code in lo_codes} if lo_codes else None

        for row in rows:
            item = dict(row)
            item["lo_codes"] = json.loads(item.pop("lo_codes_json"))
            item["k_levels"] = json.loads(item.pop("k_levels_json"))
            item["page_segments"] = json.loads(item.pop("page_segments_json"))

            if lo_filter_set:
                chunk_los = {c.upper() for c in item["lo_codes"]}
                if item["lo_code"]:
                    chunk_los.add(item["lo_code"].upper())
                # Also match via section_id prefix derived from FL-X.Y.Z -> X.Y.Z
                lo_section_prefixes = {
                    code.replace("FL-", "") for code in lo_filter_set if code.startswith("FL-")
                }
                if not (
                    chunk_los & lo_filter_set
                    or item["section_id"] in lo_section_prefixes
                    or any(item["section_id"].startswith(p + ".") for p in lo_section_prefixes)
                ):
                    continue

            if k_level and k_level != "ALL":
                if k_level not in item["k_levels"] and item["k_level"] != k_level:
                    continue

            chunks.append(item)
        return chunks

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        placeholders = ",".join("?" for _ in chunk_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM chunks WHERE chunk_id IN ({placeholders})",
                chunk_ids,
            ).fetchall()
        by_id: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = dict(row)
            item["lo_codes"] = json.loads(item.pop("lo_codes_json"))
            item["k_levels"] = json.loads(item.pop("k_levels_json"))
            item["page_segments"] = json.loads(item.pop("page_segments_json"))
            by_id[item["chunk_id"]] = item
        return [by_id[cid] for cid in chunk_ids if cid in by_id]

    # ------------------------------------------------------------------
    # Generated Questions
    # ------------------------------------------------------------------

    def save_generated_questions(
        self,
        exam_set_id: str,
        mode: str,
        questions: list[dict[str, Any]],
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO generated_questions (
                    question_id, exam_set_id, mode, stem, options_json,
                    correct_option, lo_code, k_level, chapter, chapter_title,
                    section_id, section_title, exact_source_quote, page_number,
                    option_breakdowns_json, verification_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        q["question_id"],
                        exam_set_id,
                        mode,
                        q["stem"],
                        json.dumps(q["options"], ensure_ascii=False),
                        q["correct_option"],
                        q["lo_code"],
                        q["k_level"],
                        q["chapter"],
                        q["chapter_title"],
                        q["section_id"],
                        q["section_title"],
                        q["exact_source_quote"],
                        q["page_number"],
                        json.dumps(q["option_breakdowns"], ensure_ascii=False),
                        json.dumps(q["verification"], ensure_ascii=False),
                        now,
                    )
                    for q in questions
                ],
            )

    def get_questions_by_ids(self, question_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not question_ids:
            return {}
        placeholders = ",".join("?" for _ in question_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM generated_questions WHERE question_id IN ({placeholders})",
                question_ids,
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = dict(row)
            item["options"] = json.loads(item.pop("options_json"))
            item["option_breakdowns"] = json.loads(item.pop("option_breakdowns_json"))
            item["verification"] = json.loads(item.pop("verification_json"))
            out[item["question_id"]] = item
        return out

    # ------------------------------------------------------------------
    # Missed Learning Objectives & Exam Sessions
    # ------------------------------------------------------------------

    def record_lo_attempt(
        self,
        lo_code: str,
        is_correct: bool,
        k_level: str,
        chapter: int,
        section_id: str,
        section_title: str,
        exact_source_quote: str | None = None,
        page_number: int | None = None,
    ) -> None:
        if not lo_code or lo_code == "N/A":
            return

        lo_meta = self.get_lo_by_code(lo_code)
        description = lo_meta["description"] if lo_meta else ""
        now = utc_now_iso()
        clean_quote = (exact_source_quote or "").strip()

        def _merge_missed_quotes(existing_json: str | None, clear: bool) -> str:
            if clear:
                return "[]"
            try:
                quotes = json.loads(existing_json or "[]")
                if not isinstance(quotes, list):
                    quotes = []
            except Exception:
                quotes = []
            if not is_correct and clean_quote:
                norm_new = " ".join(clean_quote.split()).lower()
                already = any(
                    isinstance(q, dict)
                    and " ".join(str(q.get("quote", "")).split()).lower() == norm_new
                    for q in quotes
                )
                if not already:
                    quotes.append(
                        {
                            "quote": clean_quote,
                            "page_number": page_number,
                            "section_id": section_id,
                        }
                    )
                quotes = quotes[-12:]
            return json.dumps(quotes, ensure_ascii=False)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM lo_performance WHERE lo_code = ?", (lo_code,)
            ).fetchone()

            if existing is None:
                attempts = 1
                correct_count = 1 if is_correct else 0
                missed_count = 0 if is_correct else 1
                consecutive_correct = 1 if is_correct else 0
                needs_review = 0 if is_correct else 1
                last_missed_at = None if is_correct else now
                missed_quotes_json = _merge_missed_quotes("[]", clear=bool(is_correct))

                conn.execute(
                    """
                    INSERT INTO lo_performance (
                        lo_code, k_level, description, chapter, section_id,
                        section_title, attempts, correct_count, missed_count,
                        consecutive_correct, needs_review, missed_quotes_json,
                        last_missed_at, last_attempted_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lo_code,
                        k_level,
                        description,
                        chapter,
                        section_id,
                        section_title,
                        attempts,
                        correct_count,
                        missed_count,
                        consecutive_correct,
                        needs_review,
                        missed_quotes_json,
                        last_missed_at,
                        now,
                    ),
                )
            else:
                attempts = existing["attempts"] + 1
                correct_count = existing["correct_count"] + (1 if is_correct else 0)
                missed_count = existing["missed_count"] + (0 if is_correct else 1)
                consecutive_correct = (existing["consecutive_correct"] + 1) if is_correct else 0
                # Clear from "needs_review" once answered correctly twice in a row
                if not is_correct:
                    needs_review = 1
                elif existing["needs_review"] and consecutive_correct >= 2:
                    needs_review = 0
                else:
                    needs_review = existing["needs_review"]
                last_missed_at = existing["last_missed_at"] if is_correct else now
                missed_quotes_json = _merge_missed_quotes(
                    existing["missed_quotes_json"] if "missed_quotes_json" in existing.keys() else "[]",
                    clear=(needs_review == 0),
                )

                conn.execute(
                    """
                    UPDATE lo_performance
                    SET k_level = ?,
                        description = CASE WHEN ? != '' THEN ? ELSE description END,
                        chapter = ?,
                        section_id = ?,
                        section_title = CASE WHEN ? != '' THEN ? ELSE section_title END,
                        attempts = ?,
                        correct_count = ?,
                        missed_count = ?,
                        consecutive_correct = ?,
                        needs_review = ?,
                        missed_quotes_json = ?,
                        last_missed_at = ?,
                        last_attempted_at = ?
                    WHERE lo_code = ?
                    """,
                    (
                        k_level,
                        description,
                        description,
                        chapter,
                        section_id,
                        section_title,
                        section_title,
                        attempts,
                        correct_count,
                        missed_count,
                        consecutive_correct,
                        needs_review,
                        missed_quotes_json,
                        last_missed_at,
                        now,
                        lo_code,
                    ),
                )

    def get_missed_los(self, only_needs_review: bool = True) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if only_needs_review:
                rows = conn.execute(
                    """
                    SELECT * FROM lo_performance
                    WHERE needs_review = 1
                    ORDER BY missed_count DESC, last_missed_at DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM lo_performance
                    ORDER BY needs_review DESC, missed_count DESC, lo_code ASC
                    """
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["needs_review"] = bool(item["needs_review"])
            raw_quotes = item.pop("missed_quotes_json", "[]")
            try:
                parsed_quotes = json.loads(raw_quotes or "[]")
                item["missed_quotes"] = parsed_quotes if isinstance(parsed_quotes, list) else []
            except Exception:
                item["missed_quotes"] = []
            out.append(item)
        return out

    def clear_missed_lo(self, lo_code: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE lo_performance SET needs_review = 0, missed_quotes_json = '[]' WHERE lo_code = ?",
                (lo_code,),
            )
            return cur.rowcount > 0

    def reset_missed_los(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM lo_performance")

    def save_exam_session(
        self,
        session_id: str,
        exam_set_id: str | None,
        mode: str,
        total_questions: int,
        correct_count: int,
        score_percent: float,
        passed: bool,
        elapsed_seconds: int | None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_sessions (
                    session_id, exam_set_id, mode, total_questions,
                    correct_count, score_percent, passed, elapsed_seconds, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    exam_set_id,
                    mode,
                    total_questions,
                    correct_count,
                    score_percent,
                    1 if passed else 0,
                    elapsed_seconds,
                    utc_now_iso(),
                ),
            )

    # ------------------------------------------------------------------
    # Syllabus LO Cross-Link Resolver & Official Sample Exams Store
    # ------------------------------------------------------------------

    def resolve_lo_to_syllabus(self, lo_code: str | None) -> dict[str, Any]:
        """Map an LO code (e.g. FL-2.1.3) to its matching syllabus section_id & page_number.

        Resolution order:
        1. Exact LO match in loaded `learning_objectives` table -> returns the body section's
           `section_id`, `section_title`, `page_start` (actual prose page), and `chapter`.
        2. Direct section prefix derived from `FL-X.Y.Z` -> tries `X.Y.Z`, then `X.Y`, then `X`.
        Returns None fields cleanly if no syllabus is loaded or no match exists.
        """
        empty = {
            "section_id": None,
            "section_title": None,
            "page_number": None,
            "chapter": None,
        }
        code = (lo_code or "").strip().upper()
        if not code or code == "N/A":
            return empty

        with self._connect() as conn:
            # 1. Exact LO match against loaded syllabus metadata
            lo_row = conn.execute(
                "SELECT * FROM learning_objectives WHERE UPPER(lo_code) = ?",
                (code,),
            ).fetchone()
            if lo_row is not None:
                sec_row = conn.execute(
                    "SELECT section_id, title, page_start, chapter FROM sections WHERE section_id = ?",
                    (lo_row["section_id"],),
                ).fetchone()
                if sec_row is not None:
                    return {
                        "section_id": str(sec_row["section_id"]),
                        "section_title": str(sec_row["title"]),
                        "page_number": int(sec_row["page_start"]),
                        "chapter": int(sec_row["chapter"]),
                    }
                return {
                    "section_id": str(lo_row["section_id"]),
                    "section_title": "",
                    "page_number": int(lo_row["page_number"]),
                    "chapter": int(lo_row["chapter"]),
                }

            # 2. Section prefix fallback (e.g. FL-2.1.3 -> 2.1.3 -> 2.1 -> 2)
            raw_sec = code[3:] if code.startswith("FL-") else code
            parts = [p for p in raw_sec.split(".") if p.isdigit()]
            candidates: list[str] = []
            for length in range(len(parts), 0, -1):
                candidates.append(".".join(parts[:length]))

            for cand_id in candidates:
                sec_row = conn.execute(
                    "SELECT section_id, title, page_start, chapter FROM sections WHERE section_id = ?",
                    (cand_id,),
                ).fetchone()
                if sec_row is not None:
                    return {
                        "section_id": str(sec_row["section_id"]),
                        "section_title": str(sec_row["title"]),
                        "page_number": int(sec_row["page_start"]),
                        "chapter": int(sec_row["chapter"]),
                    }

        return empty

    def create_sample_exam(
        self,
        exam_id: str,
        title: str,
        questions_filename: str,
        answers_filename: str,
        questions_pdf_path: str,
        answers_pdf_path: str,
        total_pages: int,
        questions: list[dict[str, Any]],
        warnings: list[str],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sample_exams (
                    exam_id, title, questions_filename, answers_filename,
                    questions_pdf_path, answers_pdf_path, total_pages,
                    question_count, warnings_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exam_id,
                    title,
                    questions_filename,
                    answers_filename,
                    questions_pdf_path,
                    answers_pdf_path,
                    total_pages,
                    len(questions),
                    json.dumps(warnings, ensure_ascii=False),
                    now,
                ),
            )
            conn.executemany(
                """
                INSERT INTO sample_exam_questions (
                    question_id, exam_id, question_number, stem, options_json,
                    page_number, page_numbers_json, has_graphical_options,
                    correct_option, official_explanation, lo_code, k_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        f"{exam_id}-q{q['question_number']}",
                        exam_id,
                        int(q["question_number"]),
                        q["stem"],
                        json.dumps(q["options"], ensure_ascii=False),
                        int(q["page_number"]),
                        json.dumps(
                            q.get("page_numbers") or [int(q["page_number"])],
                            ensure_ascii=False,
                        ),
                        1 if q.get("has_graphical_options") else 0,
                        q["correct_option"],
                        q.get("official_explanation", ""),
                        q.get("lo_code", ""),
                        q.get("k_level", ""),
                    )
                    for q in questions
                ],
            )
        return {
            "exam_id": exam_id,
            "title": title,
            "questions_filename": questions_filename,
            "answers_filename": answers_filename,
            "total_pages": total_pages,
            "question_count": len(questions),
            "attempts_count": 0,
            "best_score_percent": None,
            "best_passed": None,
            "warnings": warnings,
            "created_at": now,
        }

    def list_sample_exams(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    e.*,
                    COUNT(a.attempt_id) AS attempts_count,
                    MAX(a.score_percent) AS best_score_percent,
                    MAX(a.passed) AS best_passed
                FROM sample_exams e
                LEFT JOIN sample_exam_attempts a ON a.exam_id = e.exam_id
                GROUP BY e.exam_id
                ORDER BY e.created_at DESC
                """
            ).fetchall()

        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["warnings"] = json.loads(item.pop("warnings_json", "[]") or "[]")
            item["attempts_count"] = int(item.get("attempts_count") or 0)
            best_score = item.get("best_score_percent")
            item["best_score_percent"] = float(best_score) if best_score is not None else None
            best_passed = item.get("best_passed")
            item["best_passed"] = bool(best_passed) if best_passed is not None else None
            out.append(item)
        return out

    def get_sample_exam(self, exam_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    e.*,
                    COUNT(a.attempt_id) AS attempts_count,
                    MAX(a.score_percent) AS best_score_percent,
                    MAX(a.passed) AS best_passed
                FROM sample_exams e
                LEFT JOIN sample_exam_attempts a ON a.exam_id = e.exam_id
                WHERE e.exam_id = ?
                GROUP BY e.exam_id
                """,
                (exam_id,),
            ).fetchone()
            if not row:
                return None

            q_rows = conn.execute(
                """
                SELECT * FROM sample_exam_questions
                WHERE exam_id = ?
                ORDER BY question_number ASC
                """,
                (exam_id,),
            ).fetchall()

        item = dict(row)
        item["warnings"] = json.loads(item.pop("warnings_json", "[]") or "[]")
        item["attempts_count"] = int(item.get("attempts_count") or 0)
        best_score = item.get("best_score_percent")
        item["best_score_percent"] = float(best_score) if best_score is not None else None
        best_passed = item.get("best_passed")
        item["best_passed"] = bool(best_passed) if best_passed is not None else None

        questions: list[dict[str, Any]] = []
        for qr in q_rows:
            qd = dict(qr)
            qd["options"] = json.loads(qd.pop("options_json"))
            raw_pages = qd.pop("page_numbers_json", "[]")
            try:
                parsed_pages = json.loads(raw_pages or "[]")
                qd["page_numbers"] = (
                    [int(p) for p in parsed_pages]
                    if isinstance(parsed_pages, list) and parsed_pages
                    else [int(qd["page_number"])]
                )
            except Exception:
                qd["page_numbers"] = [int(qd["page_number"])]
            qd["has_graphical_options"] = bool(qd.get("has_graphical_options")) or any(
                "see original pdf page" in str(v).lower() for v in qd["options"].values()
            )
            questions.append(qd)
        item["questions"] = questions
        return item

    def save_sample_exam_attempt(
        self,
        attempt_id: str,
        exam_id: str,
        total_questions: int,
        answered_questions: int,
        correct_count: int,
        failed_count: int,
        score_percent: float,
        passed: bool,
        elapsed_seconds: int | None,
        answers_map: dict[str, str | None],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sample_exam_attempts (
                    attempt_id, exam_id, total_questions, answered_questions,
                    correct_count, failed_count, score_percent, passed,
                    elapsed_seconds, answers_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    exam_id,
                    total_questions,
                    answered_questions,
                    correct_count,
                    failed_count,
                    score_percent,
                    1 if passed else 0,
                    elapsed_seconds,
                    json.dumps(answers_map, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

    def delete_sample_exam(self, exam_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            row = conn.execute(
                "SELECT * FROM sample_exams WHERE exam_id = ?", (exam_id,)
            ).fetchone()
            if not row:
                return None
            exam_dict = dict(row)
            conn.execute("DELETE FROM sample_exam_questions WHERE exam_id = ?", (exam_id,))
            conn.execute("DELETE FROM sample_exam_attempts WHERE exam_id = ?", (exam_id,))
            conn.execute("DELETE FROM sample_exams WHERE exam_id = ?", (exam_id,))
            return exam_dict


db = WorkbenchDB()
