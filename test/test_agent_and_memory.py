"""Unit tests for session memory and the agent loop (no live services needed)."""

import json
import unittest
from typing import Any, Optional
from unittest.mock import MagicMock

from backend.core.llm import (
    ChatMessage,
    LLMClient,
    LLMResponse,
    ToolCall,
    ToolSpec,
    ToolsNotSupportedError,
)
from backend.services.agent import AgentEngine
from backend.services.memory import InMemoryMemory, MemoryManager


class TestMemory(unittest.TestCase):
    def test_in_memory_memory(self):
        memory = InMemoryMemory(title="Test Chat")
        self.assertEqual(memory.get_title(), "Test Chat")
        self.assertIn("No previous conversation", memory.get_context())

        memory.add_message("user", "Hello graph")
        memory.add_message("assistant", "Hello human")
        self.assertEqual(len(memory.get_messages()), 2)
        self.assertIn("User: Hello graph", memory.get_context())
        self.assertIn("Assistant: Hello human", memory.get_context())

        memory.clear()
        self.assertEqual(len(memory.get_messages()), 0)

    def test_rolling_summarization(self):
        seen: list[str] = []

        def summarizer(text: str) -> str:
            seen.append(text)
            return "SUMMARY: earlier chat about pokemon"

        memory = InMemoryMemory(summarizer=summarizer, keep_recent=4)
        for i in range(8):
            memory.add_message("user" if i % 2 == 0 else "assistant", f"message {i}")

        # Recent window stays bounded; older turns are folded into the summary.
        self.assertEqual(len(memory.get_messages()), 4)
        self.assertEqual(len(memory.get_all_messages()), 8)
        self.assertIn("SUMMARY", memory.get_summary())
        self.assertIn("SUMMARY", memory.get_context())
        self.assertIn("message 7", memory.get_context())
        self.assertTrue(seen)  # summarizer actually ran

    def test_summarizer_failure_falls_back_to_truncation(self):
        def broken(_: str) -> str:
            raise RuntimeError("model offline")

        memory = InMemoryMemory(summarizer=broken, keep_recent=2)
        for i in range(6):
            memory.add_message("user", f"fact number {i}")
        self.assertEqual(len(memory.get_messages()), 2)
        self.assertIn("fact number", memory.get_summary())  # truncation fallback

    def test_memory_manager(self):
        manager = MemoryManager()
        mem = manager.get_memory("session123")
        self.assertEqual(mem.get_title(), "Chat session1")

        manager.set_session_title("session123", "Ingestion Chat")
        self.assertEqual(mem.get_title(), "Ingestion Chat")

        sessions = manager.list_sessions()
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["session_id"], "session123")

        manager.delete_session("session123")
        self.assertEqual(len(manager.list_sessions()), 0)


class ScriptedClient(LLMClient):
    """Fake LLM client that plays back scripted responses."""

    provider = "scripted"

    def __init__(self, responses: list[LLMResponse], reject_tools: bool = False):
        super().__init__(model="scripted-model")
        self.responses = list(responses)
        self.reject_tools = reject_tools
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        system: Optional[str] = None,
        tools: Optional[list[ToolSpec]] = None,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        if self.reject_tools and tools:
            raise ToolsNotSupportedError("model does not support tools")
        self.calls.append({"messages": messages, "tools": tools, "json_mode": json_mode})
        return self.responses.pop(0)


def make_graph_mock() -> MagicMock:
    graph = MagicMock()
    graph.use_falkordb = False  # skips linking-edge fetch
    graph.schema_for_llm.return_value = {
        "nodes": {"Pokemon": ["id", "name"]},
        "relationships": [{"from": "Pokemon", "type": "HAS_TYPE", "to": "Type"}],
    }
    result = MagicMock()
    result.result_set = [["pikachu"], ["raichu"]]
    graph.execute_validated_query.return_value = result
    return graph


class TestAgentEngine(unittest.TestCase):
    def _run(self, client: LLMClient) -> list[dict[str, Any]]:
        agent = AgentEngine(llm_client=client)
        memory = InMemoryMemory()
        graph = make_graph_mock()
        return list(agent.run_generator("Which pokemon are electric?", graph, "pokemon", memory))

    def test_native_tool_loop(self):
        client = ScriptedClient([
            LLMResponse(
                text="I should check the schema first.",
                tool_calls=[ToolCall(id="t1", name="get_schema", input={})],
                stop_reason="tool_use",
            ),
            LLMResponse(
                text="",
                tool_calls=[ToolCall(
                    id="t2",
                    name="execute_cypher",
                    input={"query": "MATCH (p:Pokemon) RETURN p.name LIMIT 5"},
                )],
                stop_reason="tool_use",
            ),
            LLMResponse(text="Pikachu and Raichu are electric.", stop_reason="end_turn"),
        ])
        events = self._run(client)
        kinds = [e["type"] for e in events]

        self.assertIn("thought", kinds)
        self.assertEqual(kinds.count("tool_start"), 2)
        self.assertEqual(kinds.count("tool_output"), 2)
        final = next(e for e in events if e["type"] == "final_answer")
        self.assertIn("Pikachu", final["content"])
        self.assertEqual(events[-1]["type"], "graph")

        # The conversation state was accumulated: last call carries tool results.
        last_messages = client.calls[-1]["messages"]
        self.assertTrue(any(m.tool_results for m in last_messages))

    def test_rejected_write_query_is_reported_as_error(self):
        client = ScriptedClient([
            LLMResponse(
                text="",
                tool_calls=[ToolCall(
                    id="t1",
                    name="execute_cypher",
                    input={"query": "CREATE (n:Hack) RETURN n"},
                )],
                stop_reason="tool_use",
            ),
            LLMResponse(text="I cannot modify the graph.", stop_reason="end_turn"),
        ])
        events = self._run(client)
        outputs = [e for e in events if e["type"] == "tool_output"]
        self.assertIn("Error", str(outputs[0]["output"]))

    def test_json_fallback_for_models_without_tools(self):
        plans = [
            {"thought": "Get the schema", "tool": "get_schema", "tool_input": {}},
            {
                "thought": "Query electric pokemon",
                "tool": "execute_cypher",
                "tool_input": {"query": "MATCH (p:Pokemon) RETURN p.name LIMIT 5"},
            },
            {"thought": "Done", "tool": "none", "final_answer": "Pikachu is electric."},
        ]
        client = ScriptedClient(
            [LLMResponse(text=json.dumps(plan)) for plan in plans],
            reject_tools=True,
        )
        events = self._run(client)
        kinds = [e["type"] for e in events]
        self.assertEqual(kinds.count("tool_start"), 2)
        final = next(e for e in events if e["type"] == "final_answer")
        self.assertIn("Pikachu", final["content"])

    def test_memory_updated_after_answer(self):
        client = ScriptedClient([
            LLMResponse(text="There are two electric pokemon.", stop_reason="end_turn"),
        ])
        agent = AgentEngine(llm_client=client)
        memory = InMemoryMemory()
        list(agent.run_generator("How many?", make_graph_mock(), "pokemon", memory))
        messages = memory.get_messages()
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(messages[1]["role"], "assistant")


if __name__ == "__main__":
    unittest.main()
