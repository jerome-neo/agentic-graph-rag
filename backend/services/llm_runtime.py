"""Runtime-switchable LLM configuration.

The application starts with the provider/model resolved from environment
variables (see :mod:`backend.core.config`), but the active configuration can
be changed while the server is running — from the UI's model selector — via
:meth:`LLMRuntime.configure`. Every component that talks to the model
(agent, extractor, memory summarizer, autolabel) pulls its client from here,
so a switch takes effect on the next call with no restart.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional

import requests

from backend.core.config import SUPPORTED_PROVIDERS, get_settings
from backend.core.llm import LLMClient, LLMError, build_llm_client

logger = logging.getLogger(__name__)

# Default base URLs shown to the UI when switching providers.
DEFAULT_BASE_URLS = {
    "ollama": "http://localhost:11434",
    "openai": None,
    "anthropic": None,
    "openai_compatible": None,
}


class LLMRuntime:
    """Holds the active LLM configuration and hands out clients."""

    def __init__(self) -> None:
        settings = get_settings()
        self._lock = threading.Lock()
        self._provider = settings.llm_provider
        self._model = settings.llm_model
        self._api_key = settings.llm_api_key
        self._base_url = settings.llm_base_url
        self._max_tokens = settings.llm_max_tokens
        self._client: Optional[LLMClient] = None

    # -- Client access -------------------------------------------------------

    def client(self) -> LLMClient:
        """Return a client for the current configuration (cached until it changes)."""
        with self._lock:
            if self._client is None:
                self._client = build_llm_client(
                    provider=self._provider,
                    model=self._model,
                    api_key=self._api_key,
                    base_url=self._base_url,
                    max_tokens=self._max_tokens,
                )
            return self._client

    # -- Configuration --------------------------------------------------------

    def configure(
        self,
        provider: str,
        model: str,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> dict[str, Any]:
        """Switch the active provider/model. Returns the new (non-secret) config.

        ``api_key``/``base_url`` are optional: when omitted and the provider is
        unchanged, the existing values are kept, so the UI can switch models
        without re-entering credentials.
        """
        provider = (provider or "").strip().lower()
        if provider not in SUPPORTED_PROVIDERS:
            raise LLMError(
                f"Unknown provider {provider!r}. Supported: {', '.join(SUPPORTED_PROVIDERS)}"
            )
        model = (model or "").strip()
        if not model:
            raise LLMError("A model name is required")

        with self._lock:
            same_provider = provider == self._provider
            if api_key is not None and api_key.strip():
                new_key = api_key.strip()
            elif same_provider:
                new_key = self._api_key
            else:
                new_key = None
            if base_url is not None and base_url.strip():
                new_url = base_url.strip().rstrip("/")
            elif same_provider and self._base_url:
                new_url = self._base_url
            else:
                new_url = DEFAULT_BASE_URLS.get(provider)

            # Build first so an invalid config never clobbers a working one.
            client = build_llm_client(
                provider=provider,
                model=model,
                api_key=new_key,
                base_url=new_url,
                max_tokens=self._max_tokens,
            )
            self._provider = provider
            self._model = model
            self._api_key = new_key
            self._base_url = new_url
            self._client = client
        logger.info("LLM runtime switched to %s/%s", provider, model)
        return self.describe()

    def describe(self) -> dict[str, Any]:
        """Non-secret view of the active configuration."""
        return {
            "provider": self._provider,
            "model": self._model,
            "base_url": self._base_url,
            "has_api_key": bool(self._api_key),
            "supported_providers": list(SUPPORTED_PROVIDERS),
        }

    # -- Discovery -------------------------------------------------------------

    def list_ollama_models(self, base_url: Optional[str] = None) -> list[str]:
        """List models installed on an Ollama server (empty list on failure)."""
        url = base_url
        if not url and self._provider == "ollama":
            url = self._base_url
        url = (url or DEFAULT_BASE_URLS["ollama"]).rstrip("/").removesuffix("/v1")
        try:
            response = requests.get(f"{url}/api/tags", timeout=3)
            response.raise_for_status()
            return sorted(m["name"] for m in response.json().get("models", []))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not list Ollama models from %s: %s", url, exc)
            return []

    def summarize(self, text: str, max_tokens: int = 600) -> str:
        """Summarize text with the active model (used by conversation memory)."""
        return self.client().complete_text(
            "Summarize the following conversation excerpt in a compact paragraph. "
            "Preserve concrete facts, names, numbers, and any decisions or answers given. "
            "Return only the summary text.\n\n" + text,
            max_tokens=max_tokens,
        )
