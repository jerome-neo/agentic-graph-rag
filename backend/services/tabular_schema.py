"""Tabular-to-graph schema tooling.

A :class:`TableSchema` describes how rows of a table map onto the graph:
which column identifies the primary entity, and which columns should be
promoted to shared, categorical nodes with named relationships (e.g. a
``department`` column becoming ``(:Employee)-[:IN_DEPARTMENT]->(:Department)``).

Schemas can be inferred automatically — by the LLM when available, otherwise
by the cardinality heuristics in :func:`heuristic_table_schema` — or supplied
explicitly by callers (see ``scripts/ingest_pokemon_data.py``).
"""

from __future__ import annotations

import re
from typing import Any, TypedDict

EMPTY_VALUES = {"", "none", "nan", "null", "undefined", "n/a", "na"}


class TableSchema(TypedDict):
    primary_label: str  # e.g. "Pokemon", "Employee", "Product"
    id_column: str  # e.g. "pokedex_number", "employee_id", "sku"
    name_column: str  # e.g. "name", "full_name", "title"

    # Columns that branch off into shared nodes: column -> node label
    # (e.g. {"type_1": "Type", "generation": "Generation"})
    categorical_nodes: dict[str, str]

    # Relationship name per categorical column (e.g. {"type_1": "HAS_TYPE"})
    relationship_types: dict[str, str]


def clean_property_key(key: str) -> str:
    """Normalise a column name into a valid Cypher property identifier."""
    clean = re.sub(r"[^a-zA-Z0-9_]", "_", str(key).strip())
    clean = re.sub(r"_+", "_", clean)
    return clean.strip("_")


def clean_label(value: str, fallback: str = "Record") -> str:
    """Normalise a string into a PascalCase node label."""
    parts = re.split(r"[^a-zA-Z0-9]+", str(value).strip())
    label = "".join(part[:1].upper() + part[1:] for part in parts if part)
    label = re.sub(r"^[0-9]+", "", label)
    return label or fallback


def clean_relationship(value: str, fallback: str = "HAS_ATTRIBUTE") -> str:
    """Normalise a string into an UPPER_SNAKE relationship type."""
    rel = re.sub(r"[^a-zA-Z0-9]+", "_", str(value).strip()).strip("_").upper()
    rel = re.sub(r"^[0-9]+", "", rel)
    return rel or fallback


def sanitize_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deep-clean parsed rows so they store safely as node properties.

    Normalises keys with :func:`clean_property_key`, drops empty cells, and
    coerces numpy scalars / exotic values to native Python types.
    """
    sanitized: list[dict[str, Any]] = []
    for row in records:
        clean_row: dict[str, Any] = {}
        for raw_key, raw_value in row.items():
            key = clean_property_key(raw_key)
            if not key or raw_value is None:
                continue
            if isinstance(raw_value, str):
                value = raw_value.strip().replace("\x00", "")
                if value.lower() in EMPTY_VALUES:
                    continue
                clean_row[key] = value
            elif isinstance(raw_value, bool):
                clean_row[key] = raw_value
            elif hasattr(raw_value, "item"):  # numpy scalar
                native = raw_value.item()
                if native != native:  # NaN
                    continue
                clean_row[key] = native
            elif isinstance(raw_value, (int, float)):
                if raw_value != raw_value:  # NaN
                    continue
                clean_row[key] = raw_value
            else:
                clean_row[key] = str(raw_value)
        if clean_row:
            sanitized.append(clean_row)
    return sanitized


def sanitize_schema(schema: TableSchema) -> TableSchema:
    """Align a schema's identifiers with sanitised column keys and labels."""
    return {
        "primary_label": clean_label(schema.get("primary_label", "Record")),
        "id_column": clean_property_key(schema.get("id_column", "")),
        "name_column": clean_property_key(schema.get("name_column", "")),
        "categorical_nodes": {
            clean_property_key(col): clean_label(label)
            for col, label in (schema.get("categorical_nodes") or {}).items()
            if clean_property_key(col)
        },
        "relationship_types": {
            clean_property_key(col): clean_relationship(rel)
            for col, rel in (schema.get("relationship_types") or {}).items()
            if clean_property_key(col)
        },
    }


def heuristic_table_schema(
    title: str,
    records: list[dict[str, Any]],
    max_categorical_ratio: float = 0.8,
    max_categorical_values: int = 50,
) -> TableSchema:
    """Infer a reasonable graph schema from the data alone.

    - The primary label comes from the file title.
    - The id column prefers ``*id*``/``*number*``-style names, else the first column.
    - The name column prefers ``name``/``title``-style columns, else the id column.
    - Low-cardinality string columns become categorical nodes with
      ``HAS_<COLUMN>`` relationships.
    """
    columns: list[str] = []
    for row in records:
        for key in row.keys():
            if key not in columns:
                columns.append(key)

    def find(patterns: list[str]) -> str | None:
        for pattern in patterns:
            for col in columns:
                if re.search(pattern, col, flags=re.IGNORECASE):
                    return col
        return None

    id_column = find([r"^id$", r"_id$", r"^id_", r"number$", r"^sku$", r"^key$"]) or (
        columns[0] if columns else "id"
    )
    name_column = find([r"^name$", r"name$", r"^title$", r"title$", r"^label$"]) or id_column

    sample = records[: min(len(records), 500)]
    categorical_nodes: dict[str, str] = {}
    relationship_types: dict[str, str] = {}
    for col in columns:
        if col in (id_column, name_column):
            continue
        values = [row[col] for row in sample if col in row]
        strings = [v for v in values if isinstance(v, str)]
        if not values or len(strings) < len(values):
            continue  # numeric/mixed columns stay as node properties
        distinct = {v.strip().lower() for v in strings}
        if 1 <= len(distinct) <= max_categorical_values and (
            len(distinct) / max(len(values), 1) <= max_categorical_ratio
        ):
            categorical_nodes[col] = clean_label(col)
            relationship_types[col] = clean_relationship(f"HAS_{col}")

    return sanitize_schema({
        "primary_label": clean_label(title, fallback="Record"),
        "id_column": id_column,
        "name_column": name_column,
        "categorical_nodes": categorical_nodes,
        "relationship_types": relationship_types,
    })
