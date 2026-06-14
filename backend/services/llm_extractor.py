from __future__ import annotations

import json
import logging
from typing import Any
from dataclasses import dataclass

from backend.core.llm_client import get_llm_client

logger = logging.getLogger(__name__)


@dataclass
class ExtractedEntity:
    name: str
    entity_type: str
    properties: dict[str, Any]


@dataclass
class ExtractedRelationship:
    source: str
    target: str
    relationship_type: str
    properties: dict[str, Any]


class LLMExtractor:
    """Extract entities and relationships from text using a local LLM or OpenAI."""

    def __init__(self, ollama_url: str = "http://localhost:11434", model: str = "gemma3:4b") -> None:
        self.ollama_url = ollama_url
        self.model = model
        self.client = None
        self._connected = False
        self._ensure_connection()

    def _ensure_connection(self) -> None:
        try:
            self.client, self.model = get_llm_client()
            # Test connection if it is local Ollama or OpenAI
            # For simplicity, we just check that client is not None
            if self.client is not None:
                self._connected = True
                logger.info(f"Initialized LLM client using model {self.model}")
        except Exception as e:
            logger.warning(f"Failed to initialize LLM client: {e}. Entity extraction will be skipped.")
            self.client = None
            self._connected = False

    def is_available(self) -> bool:
        """Check if LLM extraction is available."""
        return self._connected and self.client is not None

    def extract_entities_and_relationships(
        self, text: str, max_length: int = 1000
    ) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
        """Extract entities and relationships from text using LLM.

        Args:
            text: Input text to extract from
            max_length: Maximum length of text to process

        Returns:
            Tuple of (entities, relationships)
        """
        if not self.is_available():
            return [], []

        try:
            # Truncate text if too long
            truncated_text = text[:max_length] if len(text) > max_length else text

            prompt = self._build_extraction_prompt(truncated_text)
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert entity and relationship extractor. You always output valid raw JSON matching the requested structure.",
                    },
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
            )

            result_text = response.choices[0].message.content or ""
            entities, relationships = self._parse_extraction_result(result_text)
            return entities, relationships

        except Exception as e:
            logger.error(f"Error during entity extraction: {e}")
            return [], []

    def _build_extraction_prompt(self, text: str) -> str:
        """Build the prompt for entity and relationship extraction."""
        return f"""Analyze the following text and extract entities and relationships in JSON format.

Text:
{text}

Extract information in this JSON format (return only valid JSON, no markdown):
{{
  "entities": [
    {{"name": "entity_name", "type": "entity_type", "properties": {{"key": "value"}}}}
  ],
  "relationships": [
    {{"source": "entity1", "target": "entity2", "type": "relationship_type", "properties": {{"key": "value"}}}}
  ]
}}

Common entity types: Person, Organization, Location, Product, Concept, Event, Document
Common relationship types: KNOWS, WORKS_FOR, LOCATED_IN, OWNS, MENTIONS, REFERENCES, PART_OF

Be concise and extract only the most important entities and relationships. Return valid JSON only."""

    def _parse_extraction_result(self, result_text: str) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
        """Parse the LLM response to extract entities and relationships."""
        entities: list[ExtractedEntity] = []
        relationships: list[ExtractedRelationship] = []

        try:
            # Try to find JSON in the response
            import re
            json_match = re.search(r'\{[\s\S]*}', result_text)
            if not json_match:
                return [], []

            json_str = json_match.group(0)
            data = json.loads(json_str)

            # Parse entities
            for entity_data in data.get("entities", []):
                if isinstance(entity_data, dict) and "name" in entity_data and "type" in entity_data:
                    entity = ExtractedEntity(
                        name=str(entity_data["name"]).strip(),
                        entity_type=str(entity_data["type"]).strip(),
                        properties=dict(entity_data.get("properties", {}))
                    )
                    if entity.name and entity.entity_type:  # Only add valid entities
                        entities.append(entity)

            # Parse relationships
            for rel_data in data.get("relationships", []):
                if isinstance(rel_data, dict) and all(k in rel_data for k in ["source", "target", "type"]):
                    relationship = ExtractedRelationship(
                        source=str(rel_data["source"]).strip(),
                        target=str(rel_data["target"]).strip(),
                        relationship_type=str(rel_data["type"]).strip(),
                        properties=dict(rel_data.get("properties", {}))
                    )
                    if relationship.source and relationship.target and relationship.relationship_type:
                        relationships.append(relationship)

        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.debug(f"Failed to parse LLM extraction result: {e}")

        return entities, relationships


def create_extractor(ollama_url: str = "http://localhost:11434", model: str = "gemma3:4b") -> LLMExtractor:
    """Factory function to create an LLM extractor instance."""
    return LLMExtractor(ollama_url=ollama_url, model=model)


