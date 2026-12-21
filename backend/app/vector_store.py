"""Local FAISS vector store with OpenAI, Gemini, and offline local dense embeddings."""

from __future__ import annotations

import json
import pickle
import re
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

from app.config import settings


def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
    matrix = np.asarray(matrix, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return (matrix / norms).astype(np.float32)


class LocalDenseEmbedder:
    """Offline dense embedder (TF-IDF + TruncatedSVD) persisted alongside FAISS."""

    def __init__(self, max_dim: int = 256) -> None:
        self.max_dim = max_dim
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            sublinear_tf=True,
            max_features=12000,
            stop_words="english",
        )
        self.svd: TruncatedSVD | None = None
        self.dim: int = 0

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        tfidf = self.vectorizer.fit_transform(texts)
        n_samples, n_features = tfidf.shape
        target_dim = min(self.max_dim, n_samples - 1, n_features - 1)

        if target_dim >= 8:
            self.svd = TruncatedSVD(n_components=target_dim, random_state=42)
            dense = self.svd.fit_transform(tfidf)
        else:
            self.svd = None
            dense = tfidf.toarray()

        self.dim = int(dense.shape[1]) if dense.size else 1
        return _normalize_rows(dense)

    def transform(self, texts: list[str]) -> np.ndarray:
        tfidf = self.vectorizer.transform(texts)
        if self.svd is not None:
            dense = self.svd.transform(tfidf)
        else:
            dense = tfidf.toarray()
        return _normalize_rows(dense)


class SyllabusVectorStore:
    """Persistent local FAISS cosine-similarity index with structured metadata filtering."""

    def __init__(self, index_dir: Path | None = None) -> None:
        self.index_dir = index_dir or settings.faiss_dir
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.index_dir / "index.faiss"
        self.meta_path = self.index_dir / "metadata.json"
        self.local_embedder_path = self.index_dir / "local_embedder.pkl"

        self.index: faiss.IndexFlatIP | None = None
        self.chunk_meta: list[dict[str, Any]] = []
        self.embedding_provider: str = "local"
        self.local_embedder: LocalDenseEmbedder | None = None

        self._try_load()

    def _try_load(self) -> None:
        if not (self.index_path.exists() and self.meta_path.exists()):
            return
        try:
            self.index = faiss.read_index(str(self.index_path))
            payload = json.loads(self.meta_path.read_text(encoding="utf-8"))
            self.chunk_meta = payload.get("chunks", [])
            self.embedding_provider = payload.get("embedding_provider", "local")
            if self.embedding_provider == "local" and self.local_embedder_path.exists():
                with self.local_embedder_path.open("rb") as f:
                    self.local_embedder = pickle.load(f)
        except Exception:
            self.index = None
            self.chunk_meta = []
            self.local_embedder = None

    @staticmethod
    def _embedding_text_for_chunk(chunk: dict[str, Any]) -> str:
        """Build rich retrieval text combining hierarchy metadata + exact verbatim text."""
        los = ", ".join(chunk.get("lo_codes") or [])
        k_levels = ", ".join(chunk.get("k_levels") or [])
        header = (
            f"Chapter {chunk['chapter']} {chunk['chapter_title']} | "
            f"Section {chunk['section_id']} {chunk['section_title']} | "
            f"LO: {los or chunk['lo_code']} ({k_levels or chunk['k_level']}) | "
            f"Page {chunk['page_number']}\n"
        )
        return header + chunk["text"]

    def _embed_via_openai(self, texts: list[str]) -> np.ndarray:
        from openai import OpenAI

        client_kwargs: dict[str, Any] = {"api_key": settings.openai_api_key}
        if settings.openai_base_url:
            client_kwargs["base_url"] = settings.openai_base_url
        client = OpenAI(**client_kwargs)

        vectors: list[list[float]] = []
        batch_size = 64
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            resp = client.embeddings.create(
                model=settings.openai_embedding_model,
                input=batch,
            )
            for item in resp.data:
                vectors.append(item.embedding)
        return _normalize_rows(np.array(vectors, dtype=np.float32))

    def _embed_via_gemini(self, texts: list[str]) -> np.ndarray:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        vectors: list[list[float]] = []
        batch_size = 32
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            resp = client.models.embed_content(
                model=settings.gemini_embedding_model,
                contents=batch,
            )
            for emb in resp.embeddings:
                vectors.append(list(emb.values))
        return _normalize_rows(np.array(vectors, dtype=np.float32))

    def build_index(self, chunks: list[dict[str, Any]]) -> str:
        """Embed all syllabus chunks, persist FAISS index + metadata, and return provider used."""
        if not chunks:
            raise ValueError("Cannot build vector index from an empty chunk list.")

        texts = [self._embedding_text_for_chunk(c) for c in chunks]
        provider = settings.active_embedding_provider
        embeddings: np.ndarray | None = None

        if provider == "openai":
            try:
                embeddings = self._embed_via_openai(texts)
            except Exception:
                provider = "local"
        elif provider == "gemini":
            try:
                embeddings = self._embed_via_gemini(texts)
            except Exception:
                provider = "local"

        if provider == "local" or embeddings is None:
            provider = "local"
            self.local_embedder = LocalDenseEmbedder()
            embeddings = self.local_embedder.fit_transform(texts)
            with self.local_embedder_path.open("wb") as f:
                pickle.dump(self.local_embedder, f)
        else:
            self.local_embedder = None
            if self.local_embedder_path.exists():
                self.local_embedder_path.unlink(missing_ok=True)

        dim = int(embeddings.shape[1])
        index = faiss.IndexFlatIP(dim)
        index.add(embeddings)

        self.index = index
        self.embedding_provider = provider
        self.chunk_meta = [
            {
                "chunk_id": c["chunk_id"],
                "chapter": c["chapter"],
                "chapter_title": c["chapter_title"],
                "section_id": c["section_id"],
                "section_title": c["section_title"],
                "parent_section_id": c.get("parent_section_id"),
                "lo_code": c["lo_code"],
                "lo_codes": c.get("lo_codes", []),
                "k_level": c["k_level"],
                "k_levels": c.get("k_levels", []),
                "page_number": c["page_number"],
                "page_end": c["page_end"],
                "preview": c["text"][:420],
                "search_blob": (
                    f"{c['section_id']} {c['section_title']} "
                    f"{' '.join(c.get('lo_codes', []))} {c['text']}"
                ).lower(),
            }
            for c in chunks
        ]

        faiss.write_index(self.index, str(self.index_path))
        self.meta_path.write_text(
            json.dumps(
                {
                    "embedding_provider": self.embedding_provider,
                    "dimension": dim,
                    "chunks": self.chunk_meta,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return self.embedding_provider

    def _embed_query(self, query: str) -> np.ndarray:
        if self.embedding_provider == "openai":
            return self._embed_via_openai([query])
        if self.embedding_provider == "gemini":
            return self._embed_via_gemini([query])
        if self.local_embedder is None:
            raise RuntimeError("Local embedder is not initialized. Please re-upload the PDF.")
        return self.local_embedder.transform([query])

    def search(
        self,
        query: str,
        top_k: int = 8,
        chapter: int | None = None,
        section_id: str | None = None,
        lo_codes: list[str] | None = None,
        k_level: str | None = None,
    ) -> list[dict[str, Any]]:
        """Hybrid dense FAISS + exact metadata/keyword search strictly over uploaded chunks."""
        if self.index is None or not self.chunk_meta:
            return []

        q_clean = query.strip()
        if not q_clean:
            return []

        query_vec = self._embed_query(q_clean)
        total = len(self.chunk_meta)
        scores, indices = self.index.search(query_vec, total)

        q_lower = q_clean.lower()
        q_terms = [t for t in re.findall(r"[a-z0-9\-\.]+", q_lower) if len(t) >= 2]
        lo_filter = {c.upper() for c in lo_codes} if lo_codes else None

        scored_results: list[dict[str, Any]] = []
        for raw_score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= total:
                continue
            meta = self.chunk_meta[idx]

            # Metadata filters
            if chapter is not None and meta["chapter"] != chapter:
                continue
            if section_id is not None:
                if not (
                    meta["section_id"] == section_id
                    or meta.get("parent_section_id") == section_id
                    or meta["section_id"].startswith(f"{section_id}.")
                ):
                    continue
            if lo_filter:
                chunk_los = {c.upper() for c in meta.get("lo_codes", [])}
                if meta.get("lo_code"):
                    chunk_los.add(meta["lo_code"].upper())
                if not (chunk_los & lo_filter):
                    continue
            if k_level and k_level != "ALL":
                if k_level not in meta.get("k_levels", []) and meta.get("k_level") != k_level:
                    continue

            # Small lexical boost for exact ISTQB code/term matches (e.g. FL-1.1.1, K2, equivalence)
            blob = meta.get("search_blob", "")
            lexical_bonus = 0.0
            if q_lower in blob:
                lexical_bonus += 0.30
            elif q_terms:
                hits = sum(1 for term in q_terms if term in blob)
                lexical_bonus += 0.20 * (hits / len(q_terms))

            combined = float(raw_score) + lexical_bonus
            scored_results.append(
                {
                    "chunk_id": meta["chunk_id"],
                    "score": round(combined, 4),
                    "chapter": meta["chapter"],
                    "chapter_title": meta["chapter_title"],
                    "section_id": meta["section_id"],
                    "section_title": meta["section_title"],
                    "lo_code": meta["lo_code"],
                    "k_level": meta["k_level"],
                    "page_number": meta["page_number"],
                    "page_end": meta["page_end"],
                    "snippet": meta["preview"],
                }
            )

        scored_results.sort(key=lambda item: item["score"], reverse=True)
        return scored_results[:top_k]


vector_store = SyllabusVectorStore()
