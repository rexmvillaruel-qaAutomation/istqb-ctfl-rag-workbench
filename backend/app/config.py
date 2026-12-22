"""Application configuration loaded from backend/.env and root .env."""

from pathlib import Path
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime settings for the ISTQB CTFL v4.0.1 RAG Workbench."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM configuration
    llm_provider: Literal["auto", "openai", "gemini", "openai_compatible"] = "auto"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_base_url: str = ""

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_fallback_models: str = "gemini-2.5-flash,gemini-2.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"

    # Embedding mode
    embedding_provider: Literal["auto", "openai", "gemini", "local"] = "auto"

    # Structure-aware chunking parameters
    chunk_target_tokens: int = 1100
    chunk_max_tokens: int = 1250
    chunk_overlap_tokens: int = 200

    # Server & CORS
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Storage paths (inside backend/)
    uploads_dir: Path = BACKEND_DIR / "uploads"
    sample_exams_dir: Path = BACKEND_DIR / "uploads" / "sample_exams"
    data_dir: Path = BACKEND_DIR / "data"
    faiss_dir: Path = BACKEND_DIR / "data" / "faiss_index"
    sqlite_path: Path = BACKEND_DIR / "data" / "workbench.sqlite"

    def ensure_dirs(self) -> None:
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.sample_exams_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.faiss_dir.mkdir(parents=True, exist_ok=True)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def gemini_candidate_models(self) -> list[str]:
        """Ordered, deduplicated Gemini model chain: primary GEMINI_MODEL then GEMINI_FALLBACK_MODELS."""
        raw_models = [self.gemini_model] + self.gemini_fallback_models.split(",")
        candidates: list[str] = []
        seen: set[str] = set()
        for item in raw_models:
            name = item.strip()
            if name and name not in seen:
                seen.add(name)
                candidates.append(name)
        return candidates

    @property
    def active_llm_provider(self) -> str | None:
        """Resolve which LLM provider is configured and ready."""
        has_openai = bool(self.openai_api_key and not self.openai_api_key.startswith("your_"))
        has_gemini = bool(self.gemini_api_key and not self.gemini_api_key.startswith("your_"))

        if self.llm_provider == "openai":
            return "openai" if has_openai else None
        if self.llm_provider == "openai_compatible":
            return "openai_compatible" if (has_openai or self.openai_base_url) else None
        if self.llm_provider == "gemini":
            return "gemini" if has_gemini else None

        # auto
        if has_openai:
            return "openai"
        if has_gemini:
            return "gemini"
        if self.openai_base_url:
            return "openai_compatible"
        return None

    @property
    def active_llm_model(self) -> str | None:
        provider = self.active_llm_provider
        if provider in ("openai", "openai_compatible"):
            return self.openai_model
        if provider == "gemini":
            return self.gemini_model
        return None

    @property
    def active_embedding_provider(self) -> str:
        """Resolve which embedding backend to use (always falls back to local)."""
        has_openai = bool(self.openai_api_key and not self.openai_api_key.startswith("your_"))
        has_gemini = bool(self.gemini_api_key and not self.gemini_api_key.startswith("your_"))

        if self.embedding_provider == "local":
            return "local"
        if self.embedding_provider == "openai":
            return "openai" if has_openai else "local"
        if self.embedding_provider == "gemini":
            return "gemini" if has_gemini else "local"

        # auto
        if has_openai and not self.openai_base_url:
            return "openai"
        if has_gemini:
            return "gemini"
        return "local"


settings = Settings()
settings.ensure_dirs()
