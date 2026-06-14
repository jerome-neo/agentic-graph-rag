from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseMemory(ABC):
    """Abstract base class for agent memory."""

    @abstractmethod
    def get_context(self) -> str:
        """Format the memory context for model injection."""
        pass

    @abstractmethod
    def get_messages(self) -> list[dict[str, str]]:
        """Return the raw list of messages."""
        pass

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


class InMemoryMemory(BaseMemory):
    """In-memory implementation of agent memory."""

    def __init__(self, title: str = "New Chat") -> None:
        self.messages: list[dict[str, str]] = []
        self.title = title

    def get_context(self) -> str:
        if not self.messages:
            return "No previous conversation history."
        
        context_parts = []
        for msg in self.messages:
            role = msg["role"].capitalize()
            content = msg["content"]
            context_parts.append(f"{role}: {content}")
        return "\n".join(context_parts)

    def get_messages(self) -> list[dict[str, str]]:
        return self.messages

    def add_message(self, role: str, content: str) -> None:
        self.messages.append({"role": role, "content": content})

    def clear(self) -> None:
        self.messages.clear()

    def get_title(self) -> str:
        return self.title

    def set_title(self, title: str) -> None:
        self.title = title


class MemoryManager:
    """Manager to organize memories across multiple session IDs."""

    def __init__(self) -> None:
        self.memories: dict[str, BaseMemory] = {}

    def get_memory(self, session_id: str) -> BaseMemory:
        """Retrieve memory for a session ID. Creates one if it doesn't exist."""
        if session_id not in self.memories:
            self.memories[session_id] = InMemoryMemory(title=f"Chat {session_id[:8]}")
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
