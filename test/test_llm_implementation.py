"""Unit tests for the LLM layer, extraction parsing, and ingestion pipelines.

Everything here runs offline: no FalkorDB, no model endpoints.
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.core.config import get_settings
from backend.core.llm import parse_json_object
from backend.services.graph_store import GraphStore
from backend.services.ingestion import ingest_file
from backend.services.llm_extractor import LLMExtractor
from backend.services.tabular_schema import (
    clean_label,
    clean_property_key,
    clean_relationship,
    heuristic_table_schema,
    sanitize_records,
    sanitize_schema,
)


class TestConfig(unittest.TestCase):
    def test_llm_settings_present(self):
        settings = get_settings()
        self.assertIn(settings.llm_provider, ("openai", "anthropic", "ollama", "openai_compatible"))
        self.assertTrue(settings.llm_model)
        self.assertGreater(settings.llm_max_tokens, 0)


class TestJsonParsing(unittest.TestCase):
    def test_plain_object(self):
        self.assertEqual(parse_json_object('{"a": 1}'), {"a": 1})

    def test_markdown_fences(self):
        self.assertEqual(parse_json_object('```json\n{"a": 1}\n```'), {"a": 1})

    def test_surrounding_prose(self):
        self.assertEqual(parse_json_object('Sure! {"a": 1} hope that helps'), {"a": 1})

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_json_object("no json here")


class TestExtractionParsing(unittest.TestCase):
    def test_parse_extraction(self):
        data = {
            "entities": [
                {"name": "Alice", "type": "Person", "properties": {"role": "engineer"}},
                {"name": "", "type": "Person"},  # dropped: empty name
            ],
            "relationships": [
                {"source": "Alice", "target": "Google", "type": "WORKS_FOR"},
                {"source": "Alice", "target": "", "type": "KNOWS"},  # dropped
            ],
        }
        entities, relationships = LLMExtractor._parse_extraction(data)
        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0].properties["role"], "engineer")
        self.assertEqual(len(relationships), 1)
        self.assertEqual(relationships[0].relationship_type, "WORKS_FOR")


class TestTabularSchema(unittest.TestCase):
    def test_key_label_relationship_cleaning(self):
        self.assertEqual(clean_property_key("Total Points (Max)"), "Total_Points_Max")
        self.assertEqual(clean_label("growth rate"), "GrowthRate")
        self.assertEqual(clean_relationship("has type!"), "HAS_TYPE")

    def test_sanitize_records(self):
        rows = sanitize_records([
            {"Name ": " Ada ", "Salary": 120000, "Dept": "nan", "Note": None},
            {"Name ": "", "Salary": None},
        ])
        self.assertEqual(rows, [{"Name": "Ada", "Salary": 120000}])

    def test_sanitize_schema(self):
        schema = sanitize_schema({
            "primary_label": "employee record",
            "id_column": "Employee ID",
            "name_column": "Full Name",
            "categorical_nodes": {"Dept Name": "department"},
            "relationship_types": {"Dept Name": "in department"},
        })
        self.assertEqual(schema["primary_label"], "EmployeeRecord")
        self.assertEqual(schema["id_column"], "Employee_ID")
        self.assertEqual(schema["categorical_nodes"], {"Dept_Name": "Department"})
        self.assertEqual(schema["relationship_types"], {"Dept_Name": "IN_DEPARTMENT"})

    def test_heuristic_inference(self):
        records = sanitize_records([
            {"employee_id": i, "name": f"person-{i}", "department": dept, "salary": 1000 + i}
            for i, dept in enumerate(["HR", "Engineering", "HR", "Sales"] * 5)
        ])
        schema = heuristic_table_schema("employees", records)
        self.assertEqual(schema["id_column"], "employee_id")
        self.assertEqual(schema["name_column"], "name")
        self.assertIn("department", schema["categorical_nodes"])
        self.assertNotIn("salary", schema["categorical_nodes"])  # numeric stays a property
        self.assertEqual(schema["primary_label"], "Employees")


class TestIngestionPipelines(unittest.TestCase):
    """End-to-end ingestion against the in-memory graph store."""

    def setUp(self):
        self.store = GraphStore("redis://nowhere:0", use_falkordb=False)
        self.tmp = TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name: str, content: str) -> Path:
        path = Path(self.tmp.name) / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_csv_goes_through_tabular_pipeline(self):
        path = self._write("team.csv", (
            "employee_id,name,department\n"
            "1,Ada,Research\n"
            "2,Grace,Research\n"
            "3,Linus,Engineering\n"
        ))
        result = ingest_file(self.store, path, "team.csv", graph_name="test")
        self.assertEqual(result["status"], "ok")
        self.assertIn("Team", result["detail"])  # primary label from title

        schema = self.store.schema("test")
        self.assertIn("Team", schema["labels"])
        self.assertIn("Department", schema["labels"])
        self.assertIn("HAS_DEPARTMENT", schema["relationship_types"])
        # Shared category values merge into single nodes: 3 rows, 2 departments.
        self.assertEqual(schema["node_count"], 1 + 3 + 2)  # Document + rows + categories

    def test_markdown_goes_through_document_pipeline(self):
        path = self._write("notes.md", "# Title\n\nA paragraph about graphs.\n\nAnother one.")
        result = ingest_file(self.store, path, "notes.md", graph_name="docs")
        self.assertEqual(result["status"], "ok")
        schema = self.store.schema("docs")
        self.assertIn("Document", schema["labels"])
        self.assertIn("Chunk", schema["labels"])
        self.assertIn("CONTAINS", schema["relationship_types"])

    def test_forced_document_mode_for_csv(self):
        path = self._write("tiny.csv", "a,b\n1,2\n3,4\n")
        ingest_file(self.store, path, "tiny.csv", graph_name="forced", mode="document")
        schema = self.store.schema("forced")
        # Document pipeline: chunked text, no typed entity nodes from rows.
        self.assertIn("Chunk", schema["labels"])
        self.assertNotIn("Tiny", schema["labels"])

    def test_unsupported_extension_rejected(self):
        path = self._write("data.bin", "x")
        with self.assertRaises(ValueError):
            ingest_file(self.store, path, "data.bin", graph_name="test")


if __name__ == "__main__":
    unittest.main()


class TestLLMRuntime(unittest.TestCase):
    def test_configure_and_describe(self):
        from backend.services.llm_runtime import LLMRuntime

        runtime = LLMRuntime()
        state = runtime.configure(provider="ollama", model="gemma3:4b")
        self.assertEqual(state["provider"], "ollama")
        self.assertEqual(state["model"], "gemma3:4b")
        self.assertIn("ollama", state["supported_providers"])

        client = runtime.client()
        self.assertEqual(client.provider, "ollama")
        self.assertEqual(client.model, "gemma3:4b")

    def test_configure_rejects_unknown_provider(self):
        from backend.core.llm import LLMError
        from backend.services.llm_runtime import LLMRuntime

        runtime = LLMRuntime()
        with self.assertRaises(LLMError):
            runtime.configure(provider="skynet", model="t-800")
        with self.assertRaises(LLMError):
            runtime.configure(provider="ollama", model="")

    def test_switch_provider_drops_stale_credentials(self):
        from backend.services.llm_runtime import LLMRuntime

        runtime = LLMRuntime()
        runtime.configure(provider="openai", model="gpt-4o", api_key="sk-test")
        self.assertTrue(runtime.describe()["has_api_key"])
        # Switching provider without a key must not silently reuse the old one.
        runtime.configure(provider="ollama", model="gemma3:4b")
        self.assertFalse(runtime.describe()["has_api_key"])
