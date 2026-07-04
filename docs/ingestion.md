# Ingestion pipelines

`POST /upload` accepts multiple files and routes each one through the pipeline
that fits its shape. You are not limited to one data type: tabular files,
office documents, ebooks, markup, and plain text all land in the same graph and
can be queried together.

## Supported formats

`csv`, `xlsx`, `json`, `pdf`, `docx`, `pptx`, `md`, `html`, `xml`, `epub`,
`azw3`, `txt` (anything else with readable text falls back to generic text
extraction).

## Pipeline routing (`ingest_mode`)

| Mode | Behaviour |
|---|---|
| `auto` (default) | CSV/XLSX/JSON-array files with ≥2 rows go through the **tabular** pipeline; everything else goes through the **document** pipeline |
| `tabular` | Force schema-inferred entity graphs |
| `document` | Force chunking + entity extraction |

## Tabular pipeline (CSV, XLSX, JSON arrays)

Rows are deep-sanitised (column names normalised to valid Cypher identifiers,
empty cells dropped, numpy scalars coerced), then a **graph schema is inferred**:

1. **LLM inference** (when `llm_extraction` is on): the model sees the column
   names and a few sample rows and proposes a `TableSchema` — the entity label
   each row represents, its id/name columns, which columns should be promoted
   to shared **categorical nodes**, and the relationship name for each.
2. **Heuristic fallback**: id/name columns are detected by naming patterns, and
   low-cardinality string columns become categorical nodes with
   `HAS_<COLUMN>` relationships.

The result is a typed graph rather than a bag of rows:

```
(:Document {name: "employees"})
   -[:HAS_RECORD]-> (:Employee {name: "Ada", salary: 120000, ...})
                        -[:IN_DEPARTMENT]-> (:Department {name: "Research"})
                        -[:HAS_LOCATION]->  (:Location {name: "London"})
```

Shared category values are merged into single nodes, so "everyone in Research"
is one hop.

### Explicit schemas

For full control, define a `TableSchema` yourself and call
`GraphStore.ingest_tabular_document` directly —
`scripts/ingest_pokemon_data.py` is a complete example that maps a Pokédex CSV
onto `(:Pokemon)-[:HAS_TYPE]->(:Type)`, `-[:HAS_ABILITY]->(:Ability)`,
evolution chains, and more.

```python
from backend.services.tabular_schema import TableSchema

schema: TableSchema = {
    "primary_label": "Pokemon",
    "id_column": "pokedex_number",
    "name_column": "name",
    "categorical_nodes": {"type_1": "Type", "generation": "Generation"},
    "relationship_types": {"type_1": "HAS_TYPE", "generation": "BELONGS_TO_GENERATION"},
}
```

## Document pipeline (PDF, DOCX, PPTX, MD, HTML, EPUB, TXT, …)

1. Text is extracted per format (pypdf, python-docx, python-pptx,
   BeautifulSoup, ebooklib, …).
2. The document becomes a `Document` node; the text is chunked (~900 chars,
   paragraph-aware) into `Chunk` nodes linked by `CONTAINS`.
3. With LLM enrichment on, each chunk is analysed for **entities and
   relationships** (Person, Organization, Location, Concept, …), producing
   typed nodes linked to the chunks that `MENTION` them and to each other via
   extracted relationships (`WORKS_FOR`, `LOCATED_IN`, `PART_OF`, …).

```
(:Document) -[:CONTAINS]-> (:Chunk) -[:MENTIONS]-> (:Person {name: "Ada Lovelace"})
                                                       -[:WORKS_FOR]-> (:Organization {name: "Analytical Engine Co"})
```

## Multi-graph isolation

Every upload and query takes a `graph_name`; each name is an isolated FalkorDB
graph. Use separate graphs per domain/dataset, and switch between them in the
frontend sidebar.
