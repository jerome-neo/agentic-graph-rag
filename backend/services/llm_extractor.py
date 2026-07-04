"""LLM-powered knowledge extraction for ingestion.

Two responsibilities, both provider-agnostic via :mod:`backend.core.llm`:

1. Entity/relationship extraction from unstructured text chunks
   (:meth:`LLMExtractor.extract_entities_and_relationships`).
2. Graph-schema inference for tabular data
   (:meth:`LLMExtractor.infer_table_schema`), with a cardinality-based
   heuristic fallback when the model is unavailable or returns garbage.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from backend.core.llm import LLMClient, create_llm_client
from backend.services.tabular_schema import (
    TableSchema,
    heuristic_table_schema,
    sanitize_schema,
)

logger = logging.getLogger(__name__)


@dataclass
class ExtractedEntity:
    name: str
    entity_type: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedRelationship:
    source: str
    target: str
    relationship_type: str
    properties: dict[str, Any] = field(default_factory=dict)


EXTRACTION_SYSTEM = (
    "You are an expert knowledge-graph extractor. You always output a single "
    "valid JSON object matching the requested structure — no markdown, no prose."
)

EXTRACTION_PROMPT = """Extract the entities and relationships from the text below.

Text:
{text}

Respond with JSON in exactly this shape:
{{
  "entities": [
    {{"name": "entity name", "type": "EntityType", "properties": {{}}}}
  ],
  "relationships": [
    {{"source": "entity name", "target": "entity name", "type": "RELATIONSHIP_TYPE", "properties": {{}}}}
  ]
}}

Guidelines:
- Common entity types: Person, Organization, Location, Product, Concept, Event, Technology
- Common relationship types: KNOWS, WORKS_FOR, LOCATED_IN, OWNS, PART_OF, RELATED_TO, CREATED
- Extract only the most important entities and relationships; be precise, not exhaustive.
- Every relationship source/target must be an entity you extracted."""

SCHEMA_INFERENCE_PROMPT = """You are designing a property-graph model for a table.

Table name: {title}
Columns: {columns}
Sample rows (JSON):
{sample}

Decide how to map rows onto a knowledge graph:
- "primary_label": PascalCase label for the entity each row represents (e.g. "Employee").
- "id_column": the column that uniquely identifies a row.
- "name_column": the column holding a human-readable name.
- "categorical_nodes": columns whose values are shared categories worth promoting to their own \
nodes (low-cardinality strings like department, type, status, country). Map column -> PascalCase \
node label. Never include free-text, numeric, or unique-per-row columns.
- "relationship_types": for each categorical column, an UPPER_SNAKE relationship name \
(e.g. "IN_DEPARTMENT", "HAS_TYPE").

Respond with JSON in exactly this shape:
{{
  "primary_label": "...",
  "id_column": "...",
  "name_column": "...",
  "categorical_nodes": {{"column": "Label"}},
  "relationship_types": {{"column": "REL_NAME"}}
}}"""


class LLMExtractor:
    """Extract graph structure from text and tables using the configured LLM."""

    def __init__(self, client: Optional[LLMClient] = None, runtime: Any = None) -> None:
        # ``runtime`` (an LLMRuntime) wins over a fixed client, so provider/model
        # switches from the UI apply to subsequent ingestions too.
        self._client = client
        self._runtime = runtime
        self._init_failed = False

    def _get_client(self) -> Optional[LLMClient]:
        if self._runtime is not None:
            try:
                return self._runtime.client()
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM extractor unavailable: %s", exc)
                return None
        if self._client is None and not self._init_failed:
            try:
                self._client = create_llm_client()
                logger.info(
                    "LLM extractor using %s/%s",
                    self._client.provider, self._client.model,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM extractor unavailable: %s", exc)
                self._init_failed = True
        return self._client

    def is_available(self) -> bool:
        return self._get_client() is not None

    # -- Unstructured text ----------------------------------------------------

    def extract_entities_and_relationships(
        self, text: str, max_length: int = 4000
    ) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
        """Extract entities and relationships from a text chunk."""
        client = self._get_client()
        if client is None or not text.strip():
            return [], []

        try:
            data = client.complete_json(
                EXTRACTION_PROMPT.format(text=text[:max_length]),
                system=EXTRACTION_SYSTEM,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("Entity extraction failed: %s", exc)
            return [], []
        return self._parse_extraction(data)

    @staticmethod
    def _parse_extraction(
        data: dict[str, Any],
    ) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
        entities: list[ExtractedEntity] = []
        relationships: list[ExtractedRelationship] = []

        for item in data.get("entities", []) or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            entity_type = str(item.get("type", "")).strip()
            if name and entity_type:
                properties = item.get("properties")
                entities.append(ExtractedEntity(
                    name=name,
                    entity_type=entity_type,
                    properties=dict(properties) if isinstance(properties, dict) else {},
                ))

        for item in data.get("relationships", []) or []:
            if not isinstance(item, dict):
                continue
            source = str(item.get("source", "")).strip()
            target = str(item.get("target", "")).strip()
            rel_type = str(item.get("type", "")).strip()
            if source and target and rel_type:
                properties = item.get("properties")
                relationships.append(ExtractedRelationship(
                    source=source,
                    target=target,
                    relationship_type=rel_type,
                    properties=dict(properties) if isinstance(properties, dict) else {},
                ))

        return entities, relationships

    # -- Tabular data ----------------------------------------------------------

    def infer_table_schema(
        self, title: str, records: list[dict[str, Any]], sample_size: int = 5
    ) -> TableSchema:
        """Infer a graph schema for a table, falling back to heuristics."""
        fallback = heuristic_table_schema(title, records)
        client = self._get_client()
        if client is None or not records:
            return fallback

        columns = list(records[0].keys())
        sample = json.dumps(records[:sample_size], ensure_ascii=False, default=str, indent=2)
        try:
            data = client.complete_json(
                SCHEMA_INFERENCE_PROMPT.format(
                    title=title, columns=", ".join(columns), sample=sample[:6000]
                ),
                system=EXTRACTION_SYSTEM,
            )
            schema = sanitize_schema({
                "primary_label": data.get("primary_label", fallback["primary_label"]),
                "id_column": data.get("id_column", fallback["id_column"]),
                "name_column": data.get("name_column", fallback["name_column"]),
                "categorical_nodes": data.get("categorical_nodes") or {},
                "relationship_types": data.get("relationship_types") or {},
            })
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM schema inference failed (%s); using heuristic schema", exc)
            return fallback

        # Validate the LLM's choices against the actual columns.
        column_set = set(columns)
        if schema["id_column"] not in column_set:
            schema["id_column"] = fallback["id_column"]
        if schema["name_column"] not in column_set:
            schema["name_column"] = fallback["name_column"]
        schema["categorical_nodes"] = {
            col: label for col, label in schema["categorical_nodes"].items() if col in column_set
        }
        schema["relationship_types"] = {
            col: rel for col, rel in schema["relationship_types"].items()
            if col in schema["categorical_nodes"]
        }
        for col in schema["categorical_nodes"]:
            schema["relationship_types"].setdefault(col, f"HAS_{col.upper()}")
        return schema


def create_extractor(client: Optional[LLMClient] = None) -> LLMExtractor:
    """Factory kept for backwards compatibility."""
    return LLMExtractor(client=client)
