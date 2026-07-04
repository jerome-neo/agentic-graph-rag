from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

SUPPORTED_PROVIDERS = ("openai", "anthropic", "ollama", "openai_compatible")

# Sensible default model per provider, used when LLM_MODEL is not set.
DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-opus-4-8",
    "ollama": "llama3.1:8b",
    "openai_compatible": "",
}


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Application settings, resolved once from environment variables."""

    app_name: str = "graph-rag"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    frontend_port: int = 8501
    falkordb_url: str = "redis://falkordb:6379/0"
    uploads_dir: Path = Path("/app/data/uploads")
    allow_origins: tuple[str, ...] = ("*",)
    use_falkordb: bool = True

    # --- LLM provider configuration ---------------------------------------
    # llm_provider: one of "openai", "anthropic", "ollama", "openai_compatible"
    llm_provider: str = "ollama"
    llm_model: str = "llama3.1:8b"
    llm_api_key: Optional[str] = None
    # Base URL for "ollama" (default http://localhost:11434) and
    # "openai_compatible" (any OpenAI-style /v1 endpoint: Groq, OpenRouter,
    # Together, vLLM, LM Studio, ...).
    llm_base_url: Optional[str] = None
    # Max output tokens per LLM call.
    llm_max_tokens: int = 8192

    # --- Ingestion ---------------------------------------------------------
    # Use the LLM to extract entities/relationships from documents and to
    # infer graph schemas for tabular data. Falls back to heuristics when off.
    llm_extraction: bool = True

    @property
    def uploads_path(self) -> Path:
        return self.uploads_dir


def _resolve_provider() -> str:
    """Resolve the active provider, honouring legacy env vars."""
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if provider in SUPPORTED_PROVIDERS:
        return provider

    # Legacy resolution: USE_LOCAL_LLM=true meant Ollama, otherwise OpenAI.
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.getenv("USE_LOCAL_LLM") is not None:
        return "ollama" if _env_bool("USE_LOCAL_LLM", "true") else "openai"
    if os.getenv("OPENAI_API_KEY") or os.getenv("OPEN_AI_KEY"):
        return "openai"
    return "ollama"


def _resolve_api_key(provider: str) -> Optional[str]:
    generic = os.getenv("LLM_API_KEY")
    if generic:
        return generic
    if provider == "anthropic":
        return os.getenv("ANTHROPIC_API_KEY")
    if provider in ("openai", "openai_compatible"):
        return os.getenv("OPENAI_API_KEY") or os.getenv("OPEN_AI_KEY")
    return None


def _resolve_base_url(provider: str) -> Optional[str]:
    base_url = os.getenv("LLM_BASE_URL") or os.getenv("LLM_URL")
    if base_url:
        return base_url.rstrip("/")
    if provider == "ollama":
        return "http://localhost:11434"
    return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    provider = _resolve_provider()
    model = os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODELS.get(provider, "")
    return Settings(
        app_name=os.getenv("APP_NAME", "graph-rag"),
        backend_host=os.getenv("BACKEND_HOST", "0.0.0.0"),
        backend_port=int(os.getenv("BACKEND_PORT", "8000")),
        frontend_port=int(os.getenv("FRONTEND_PORT", "8501")),
        falkordb_url=os.getenv("FALKORDB_URL", "redis://falkordb:6379/0"),
        uploads_dir=Path(os.getenv("UPLOADS_DIR", "/app/data/uploads")),
        allow_origins=tuple(
            origin.strip() for origin in os.getenv("BACKEND_CORS_ORIGINS", "*").split(",") if origin.strip()
        ),
        use_falkordb=_env_bool("USE_FALKORDB", "true"),
        llm_provider=provider,
        llm_model=model,
        llm_api_key=_resolve_api_key(provider),
        llm_base_url=_resolve_base_url(provider),
        llm_max_tokens=int(os.getenv("LLM_MAX_TOKENS", "8192")),
        llm_extraction=_env_bool("LLM_EXTRACTION", os.getenv("USE_LOCAL_LLM", "true")),
    )
