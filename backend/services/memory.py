from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Optional

# A summarizer takes conversation text and returns a compact summary.
# Typically LLMRuntime.summarize; memories degrade gracefully without one.
Summarizer = Callable[[str], str]


class BaseMemory(ABC):
    """Abstract base class for agent memory."""

    @abstractmethod
    def get_context(self) -> str:
        """Format the memory context for model injection."""
        pass

    @abstractmethod
    def get_messages(self) -> list[dict[str, str]]:
        """Return the messages to replay verbatim into the model conversation."""
        pass

    def get_summary(self) -> str:
        """Compact summary of history that has been folded out of get_messages()."""
        return ""

    @abstractmethod
    def add_message(self, role: str, content: str) -> None:
        """Add a message to the conversation history."""
        pass

    @abstractmethod
    def clear(self) -> None:
        """Clear all messages from the memory."""
        pass

    @abstractmethod
    def get_title(self) -> str:
        """Get the title of this session."""
        pass

    @abstractmethod
    def set_title(self, title: str) -> None:
        """Set the title of this session."""
        pass


def _format_messages(messages: list[dict[str, str]]) -> str:
    return "\n".join(f"{m['role'].capitalize()}: {m['content']}" for m in messages)


class InMemoryMemory(BaseMemory):
    """Conversation memory with rolling summarization.

    The most recent ``keep_recent`` messages are kept verbatim (and replayed
    into the model conversation). Older messages are folded into a running
    summary — produced by the ``summarizer`` when available, otherwise by
    plain truncation — so long chats keep their context without growing the
    prompt without bound.
    """

    def __init__(
        self,
        title: str = "New Chat",
        summarizer: Optional[Summarizer] = None,
        keep_recent: int = 12,
        fallback_chars: int = 4000,
    ) -> None:
        self.messages: list[dict[str, str]] = []
        self.all_messages: list[dict[str, str]] = []  # full transcript for the UI
        self.summary = ""
        self.title = title
        self.summarizer = summarizer
        self.keep_recent = max(2, keep_recent)
        self.fallback_chars = fallback_chars

    def get_context(self) -> str:
        parts = []
        if self.summary:
            parts.append(f"Summary of earlier conversation:\n{self.summary}")
        if self.messages:
            parts.append(_format_messages(self.messages))
        return "\n\n".join(parts) or "No previous conversation history."

    def get_messages(self) -> list[dict[str, str]]:
        return self.messages

    def get_all_messages(self) -> list[dict[str, str]]:
        return self.all_messages

    def get_summary(self) -> str:
        return self.summary

    def add_message(self, role: str, content: str) -> None:
        message = {"role": role, "content": content}
        self.messages.append(message)
        self.all_messages.append(message)
        self._compact()

    def _compact(self) -> None:
        overflow = self.messages[: -self.keep_recent]
        if not overflow:
            return
        text = ""
        if self.summary:
            text += f"Summary so far:\n{self.summary}\n\n"
        text += _format_messages(overflow)
        new_summary = ""
        if self.summarizer is not None:
            try:
                new_summary = (self.summarizer(text) or "").strip()
            except Exception:  # noqa: BLE001 - summarization must never break chat
                new_summary = ""
        if not new_summary:
            # Fallback: keep the tail of the raw text so recent facts survive.
            new_summary = text[-self.fallback_chars:]
        self.summary = new_summary
        self.messages = self.messages[-self.keep_recent:]

    def clear(self) -> None:
        self.messages = []
        self.all_messages = []
        self.summary = ""

    def get_title(self) -> str:
        return self.title

    def set_title(self, title: str) -> None:
        self.title = title


class MemoryManager:
    """Manager to organize memories across multiple session IDs."""

    def __init__(self, summarizer: Optional[Summarizer] = None) -> None:
        self.memories: dict[str, BaseMemory] = {}
        self.summarizer = summarizer

    def get_memory(self, session_id: str) -> BaseMemory:
        """Retrieve memory for a session ID. Creates one if it doesn't exist."""
        if session_id not in self.memories:
            self.memories[session_id] = InMemoryMemory(
                title=f"Chat {session_id[:8]}", summarizer=self.summarizer
            )
        return self.memories[session_id]

    def list_sessions(self) -> list[dict[str, str]]:
        """List all available session IDs and their titles."""
        return [
            {"session_id": sid, "title": mem.get_title()}
            for sid, mem in self.memories.items()
        ]

    def delete_session(self, session_id: str) -> None:
        """Delete a chat session."""
        if session_id in self.memories:
            del self.memories[session_id]

    def set_session_title(self, session_id: str, title: str) -> None:
        """Set the title of a specific session."""
        mem = self.get_memory(session_id)
        mem.set_title(title)
