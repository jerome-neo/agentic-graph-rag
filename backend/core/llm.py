"""Provider-agnostic LLM client layer.

Every LLM call in the application goes through :class:`LLMClient`, so swapping
models or providers is purely a configuration change:

    LLM_PROVIDER=anthropic  LLM_MODEL=claude-opus-4-8   ANTHROPIC_API_KEY=...
    LLM_PROVIDER=openai     LLM_MODEL=gpt-4o            OPENAI_API_KEY=...
    LLM_PROVIDER=ollama     LLM_MODEL=llama3.1:8b       LLM_BASE_URL=http://localhost:11434
    LLM_PROVIDER=openai_compatible  LLM_MODEL=...       LLM_BASE_URL=https://api.groq.com/openai

The abstraction exposes native tool calling (function calling) with a neutral
message format, plus JSON-mode helpers for structured extraction.
"""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from backend.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Neutral message / tool types
# --------------------------------------------------------------------------

@dataclass
class ToolSpec:
    """A tool the model may call, with a JSON-Schema for its input."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    """A tool invocation requested by the model."""

    id: str
    name: str
    input: dict[str, Any]


@dataclass
class ToolResult:
    """The result of executing a tool call, fed back to the model."""

    tool_call_id: str
    content: str
    is_error: bool = False


@dataclass
class ChatMessage:
    """Provider-neutral chat message.

    - role "user": ``content`` and/or ``tool_results`` (results for the
      assistant's previous tool calls).
    - role "assistant": ``content`` and/or ``tool_calls``.
    """

    role: str
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"  # end_turn | tool_use | max_tokens | refusal | other
    usage: dict[str, int] = field(default_factory=dict)


class LLMError(RuntimeError):
    """Raised when an LLM call fails after provider-level retries."""


class ToolsNotSupportedError(LLMError):
    """Raised when the configured model rejects native tool calling."""


# --------------------------------------------------------------------------
# Base client
# --------------------------------------------------------------------------

class LLMClient(ABC):
    """Unified chat interface implemented per provider."""

    provider: str = "unknown"

    def __init__(self, model: str, max_tokens: int = 8192) -> None:
        self.model = model
        self.max_tokens = max_tokens

    @abstractmethod
    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: Optional[str] = None,
        tools: Optional[list[ToolSpec]] = None,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        """Run one model turn over the given conversation."""

    # -- Convenience helpers -------------------------------------------------

    def complete_text(self, prompt: str, *, system: Optional[str] = None,
                      max_tokens: Optional[int] = None) -> str:
        response = self.complete(
            [ChatMessage(role="user", content=prompt)],
            system=system,
            max_tokens=max_tokens,
        )
        return response.text.strip()

    def complete_json(self, prompt: str, *, system: Optional[str] = None,
                      max_tokens: Optional[int] = None) -> dict[str, Any]:
        """Run one turn and parse the response as a JSON object."""
        response = self.complete(
            [ChatMessage(role="user", content=prompt)],
            system=system,
            json_mode=True,
            max_tokens=max_tokens,
        )
        return parse_json_object(response.text)

    def describe(self) -> dict[str, str]:
        return {"provider": self.provider, "model": self.model}


def parse_json_object(text: str) -> dict[str, Any]:
    """Extract and parse the first JSON object found in ``text``.

    Tolerates markdown fences and surrounding prose, which smaller local
    models frequently emit even in JSON mode.
    """
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        raise ValueError(f"No JSON object found in model output: {text[:200]!r}")
    parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("Model output parsed to a non-object JSON value")
    return parsed


# --------------------------------------------------------------------------
# OpenAI-compatible provider (OpenAI, Ollama, Groq, OpenRouter, vLLM, ...)
# --------------------------------------------------------------------------

_OPENAI_STOP_REASONS = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "length": "max_tokens",
    "content_filter": "refusal",
}


class OpenAICompatibleClient(LLMClient):
    """Client for any endpoint speaking the OpenAI Chat Completions dialect."""

    provider = "openai"

    def __init__(
        self,
        model: str,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        max_tokens: int = 8192,
        provider_name: str = "openai",
    ) -> None:
        super().__init__(model, max_tokens)
        from openai import OpenAI

        self.provider = provider_name
        kwargs: dict[str, Any] = {"api_key": api_key or "not-needed"}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = OpenAI(**kwargs)

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: Optional[str] = None,
        tools: Optional[list[ToolSpec]] = None,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        payload: list[dict[str, Any]] = []
        if system:
            payload.append({"role": "system", "content": system})
        for msg in messages:
            payload.extend(self._to_openai_messages(msg))

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": payload,
            "max_completion_tokens": max_tokens or self.max_tokens,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            response = self._client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001 - normalized below
            message = str(exc)
            if tools and ("tool" in message.lower() or "function" in message.lower()):
                raise ToolsNotSupportedError(message) from exc
            raise LLMError(f"{self.provider} request failed: {message}") from exc

        choice = response.choices[0]
        text = choice.message.content or ""
        tool_calls: list[ToolCall] = []
        for call in choice.message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {"_raw": call.function.arguments}
            tool_calls.append(ToolCall(id=call.id, name=call.function.name, input=arguments))

        usage = {}
        if response.usage:
            usage = {
                "input_tokens": response.usage.prompt_tokens or 0,
                "output_tokens": response.usage.completion_tokens or 0,
            }
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            stop_reason=_OPENAI_STOP_REASONS.get(choice.finish_reason or "stop", "other"),
            usage=usage,
        )

    @staticmethod
    def _to_openai_messages(msg: ChatMessage) -> list[dict[str, Any]]:
        if msg.role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": msg.content or None}
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.input, ensure_ascii=False),
                        },
                    }
                    for call in msg.tool_calls
                ]
            return [entry]

        # User turn: tool results become individual "tool" messages first.
        entries: list[dict[str, Any]] = [
            {"role": "tool", "tool_call_id": result.tool_call_id, "content": result.content}
            for result in msg.tool_results
        ]
        if msg.content:
            entries.append({"role": "user", "content": msg.content})
        return entries


# --------------------------------------------------------------------------
# Anthropic provider (official SDK)
# --------------------------------------------------------------------------

class AnthropicClient(LLMClient):
    """Client for Claude models via the official Anthropic SDK."""

    provider = "anthropic"

    def __init__(self, model: str, api_key: Optional[str] = None, max_tokens: int = 8192) -> None:
        super().__init__(model, max_tokens)
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise LLMError(
                "The 'anthropic' package is required for LLM_PROVIDER=anthropic. "
                "Install it with: pip install anthropic"
            ) from exc
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: Optional[str] = None,
        tools: Optional[list[ToolSpec]] = None,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        payload = [self._to_anthropic_message(msg) for msg in messages]
        if json_mode:
            # Claude has no generic json_object response format; an explicit
            # instruction is reliable and parse_json_object handles the rest.
            system = ((system + "\n\n") if system else "") + (
                "Respond with a single valid JSON object only. "
                "No markdown fences, no prose before or after."
            )

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens or self.max_tokens,
            "messages": payload,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]

        try:
            response = self._client.messages.create(**kwargs)
        except self._anthropic.APIError as exc:
            raise LLMError(f"Anthropic request failed: {exc}") from exc

        if response.stop_reason == "refusal":
            return LLMResponse(text="", stop_reason="refusal")

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, input=dict(block.input)))

        stop_map = {"end_turn": "end_turn", "tool_use": "tool_use", "max_tokens": "max_tokens"}
        return LLMResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            stop_reason=stop_map.get(response.stop_reason or "end_turn", "other"),
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
        )

    @staticmethod
    def _to_anthropic_message(msg: ChatMessage) -> dict[str, Any]:
        if msg.role == "assistant":
            blocks: list[dict[str, Any]] = []
            if msg.content:
                blocks.append({"type": "text", "text": msg.content})
            for call in msg.tool_calls:
                blocks.append({
                    "type": "tool_use",
                    "id": call.id,
                    "name": call.name,
                    "input": call.input,
                })
            return {"role": "assistant", "content": blocks or msg.content}

        blocks = [
            {
                "type": "tool_result",
                "tool_use_id": result.tool_call_id,
                "content": result.content,
                "is_error": result.is_error,
            }
            for result in msg.tool_results
        ]
        if msg.content:
            blocks.append({"type": "text", "text": msg.content})
        return {"role": "user", "content": blocks or msg.content}


# --------------------------------------------------------------------------
# Factory
# --------------------------------------------------------------------------

def build_llm_client(
    provider: str,
    model: str,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    max_tokens: int = 8192,
) -> LLMClient:
    """Build an LLM client from explicit parameters (runtime-switchable)."""
    if provider == "anthropic":
        return AnthropicClient(model=model, api_key=api_key, max_tokens=max_tokens)

    if provider == "ollama":
        url = (base_url or "http://localhost:11434").rstrip("/")
        if not url.endswith("/v1"):
            url = f"{url}/v1"
        return OpenAICompatibleClient(
            model=model,
            api_key="ollama",
            base_url=url,
            max_tokens=max_tokens,
            provider_name="ollama",
        )

    if provider == "openai_compatible":
        if not base_url:
            raise LLMError("A base URL is required for provider 'openai_compatible'")
        return OpenAICompatibleClient(
            model=model,
            api_key=api_key,
            base_url=base_url,
            max_tokens=max_tokens,
            provider_name="openai_compatible",
        )

    # Default: first-party OpenAI API.
    return OpenAICompatibleClient(
        model=model,
        api_key=api_key,
        max_tokens=max_tokens,
        provider_name="openai",
    )


def create_llm_client(settings: Optional[Settings] = None) -> LLMClient:
    """Build the configured LLM client from application settings."""
    settings = settings or get_settings()
    return build_llm_client(
        provider=settings.llm_provider,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        max_tokens=settings.llm_max_tokens,
    )
