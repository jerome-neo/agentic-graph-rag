import json
import unittest
from unittest.mock import MagicMock, patch

from backend.services.memory import InMemoryMemory, MemoryManager
from backend.services.agent import AgentEngine
from backend.services.graph_store import GraphStore


class TestMemory(unittest.TestCase):
    def test_in_memory_memory(self):
        memory = InMemoryMemory(title="Test Chat")
        self.assertEqual(memory.get_title(), "Test Chat")
        
        # Test default empty context
        self.assertIn("No previous conversation", memory.get_context())
        
        # Test add message
        memory.add_message("user", "Hello graph")
        memory.add_message("assistant", "Hello human")
        
        self.assertEqual(len(memory.get_messages()), 2)
        self.assertIn("User: Hello graph", memory.get_context())
        self.assertIn("Assistant: Hello human", memory.get_context())
        
        # Test clear
        memory.clear()
        self.assertEqual(len(memory.get_messages()), 0)

    def test_memory_manager(self):
        manager = MemoryManager()
        
        # Create session
        mem = manager.get_memory("session123")
        self.assertEqual(mem.get_title(), "Chat session1")
        
        # Set title
        manager.set_session_title("session123", "Ingestion Chat")
        self.assertEqual(mem.get_title(), "Ingestion Chat")
        
        # List sessions
        sessions = manager.list_sessions()
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["session_id"], "session123")
        self.assertEqual(sessions[0]["title"], "Ingestion Chat")
        
        # Delete session
        manager.delete_session("session123")
        self.assertEqual(len(manager.list_sessions()), 0)


class TestAgentEngine(unittest.TestCase):
    @patch("backend.services.agent.get_llm_client")
    def test_agent_loop_success(self, mock_get_llm_client):
        # Setup mock client
        mock_client = MagicMock()
        mock_get_llm_client.return_value = (mock_client, "gemma4")
        
        # Agent responses:
        # Step 1: get_schema
        # Step 2: final_answer
        res1 = MagicMock()
        res1.message.content = json.dumps({
            "thought": "I need to fetch the schema.",
            "tool": "get_schema",
            "tool_input": {},
            "final_answer": ""
        })
        
        res2 = MagicMock()
        res2.message.content = json.dumps({
            "thought": "I know the schema now. I can answer.",
            "tool": "none",
            "tool_input": {},
            "final_answer": "This is the final response."
        })
        
        mock_client.chat.completions.create.side_effect = [
            MagicMock(choices=[res1]),
            MagicMock(choices=[res2])
        ]
        
        # Mock GraphStore
        mock_graph = MagicMock(spec=GraphStore)
        mock_graph.schema.return_value = {"labels": ["Pokemon"], "relationship_types": [], "property_keys": []}
        
        memory = InMemoryMemory()
        agent = AgentEngine()
        
        events = list(agent.run_generator("Test question", mock_graph, "test_graph", memory))
        
        # Verify events
        event_types = [e["type"] for e in events]
        self.assertIn("thought", event_types)
        self.assertIn("tool_start", event_types)
        self.assertIn("tool_output", event_types)
        self.assertIn("final_answer", event_types)
        
        final_ans_event = next(e for e in events if e["type"] == "final_answer")
        self.assertEqual(final_ans_event["content"], "This is the final response.")
        
        # Verify memory updated
        self.assertEqual(len(memory.get_messages()), 2)
        self.assertEqual(memory.get_messages()[0]["content"], "Test question")
        self.assertEqual(memory.get_messages()[1]["content"], "This is the final response.")

    @patch("backend.services.agent.get_llm_client")
    def test_agent_loop_cypher_self_correction(self, mock_get_llm_client):
        # Setup mock client
        mock_client = MagicMock()
        mock_get_llm_client.return_value = (mock_client, "gemma4")
        
        # Agent responses:
        # Step 1: execute_cypher (invalid syntax)
        # Step 2: execute_cypher (fixed syntax)
        # Step 3: final_answer
        res1 = MagicMock()
        res1.message.content = json.dumps({
            "thought": "I will run a query.",
            "tool": "execute_cypher",
            "tool_input": {"query": "MATCH (p) RETURN p"},
            "final_answer": ""
        })
        
        res2 = MagicMock()
        res2.message.content = json.dumps({
            "thought": "The query failed. I will correct it.",
            "tool": "execute_cypher",
            "tool_input": {"query": "MATCH (p:Pokemon) RETURN p"},
            "final_answer": ""
        })
        
        res3 = MagicMock()
        res3.message.content = json.dumps({
            "thought": "Now I have the data.",
            "tool": "none",
            "tool_input": {},
            "final_answer": "Pikachu is a Electric type."
        })
        
        mock_client.chat.completions.create.side_effect = [
            MagicMock(choices=[res1]),
            MagicMock(choices=[res2]),
            MagicMock(choices=[res3])
        ]
        
        # Mock GraphStore
        mock_graph = MagicMock(spec=GraphStore)
        mock_graph.use_falkordb = True
        mock_graph._falkordb = MagicMock()
        
        # First query execution fails (invalid query syntax), second succeeds
        mock_graph._falkordb.select_graph().query.side_effect = [
            Exception("Syntax error in query match format"),
            MagicMock(result_set=[])
        ]
        
        memory = InMemoryMemory()
        agent = AgentEngine()
        
        events = list(agent.run_generator("What type is Pikachu?", mock_graph, "pokemon_graph", memory))
        
        # Confirm that 2 cypher tool_start events took place
        tool_starts = [e for e in events if e["type"] == "tool_start" and e["name"] == "execute_cypher"]
        self.assertEqual(len(tool_starts), 2)
        self.assertEqual(tool_starts[0]["input"]["query"], "MATCH (p) RETURN p")
        self.assertEqual(tool_starts[1]["input"]["query"], "MATCH (p:Pokemon) RETURN p")
        
        # Verify final response
        final_event = next(e for e in events if e["type"] == "final_answer")
        self.assertEqual(final_event["content"], "Pikachu is a Electric type.")


if __name__ == "__main__":
    unittest.main()
