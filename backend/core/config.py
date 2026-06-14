from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import os
from typing import Optional


@dataclass(frozen=True)
class Settings:
    app_name: str = "graph-rag"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    frontend_port: int = 8501
    falkordb_url: str = "redis://falkordb:6379/0"
    uploads_dir: Path = Path("/app/data/uploads")
    allow_origins: tuple[str, ...] = ("*")
    use_falkordb: bool = True
    use_local_llm: bool = True
    llm_url: str = "http://localhost:11434"
    llm_model: str = "gemma3:4b"
    openai_api_key: Optional[str] = None

    @property
    def uploads_path(self) -> Path:
        return self.uploads_dir


@lru_cache(maxsize=1)
def get_settings() -> Settings:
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
        use_falkordb=os.getenv("USE_FALKORDB", "true").lower() in {"1", "true", "yes", "on"},
        use_local_llm=os.getenv("USE_LOCAL_LLM", "true").lower() in {"1", "true", "yes", "on"},
        llm_url=os.getenv("LLM_URL", "http://host.docker.internal:11434"),
        llm_model=os.getenv("LLM_MODEL", "gemma4"),
        openai_api_key=os.getenv("OPENAI_API_KEY") or os.getenv("OPEN_AI_KEY"),
    )

