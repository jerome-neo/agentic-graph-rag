from pathlib import Path
from typing import Any

import pandas as pd

from backend.services.graph_store import GraphStore
from backend.services.tabular_schema import TableSchema, sanitize_records, sanitize_schema

# 1. Define the Schema Layout
pokemon_schema: TableSchema = {
    "primary_label": "Pokemon",
    "id_column": "pokedex_number",
    "name_column": "name",
    "categorical_nodes": {
        "type_1": "Type",
        "type_2": "Type",
        "generation": "Generation",
        "ability_1": "Ability",
        "ability_2": "Ability",
        "ability_hidden": "Ability",
        "status": "Status",
        "growth_rate": "GrowthRate"
    },
    "relationship_types": {
        "type_1": "HAS_TYPE",
        "type_2": "HAS_TYPE",
        "generation": "BELONGS_TO_GENERATION",
        "ability_1": "HAS_ABILITY",
        "ability_2": "HAS_ABILITY",
        "ability_hidden": "HAS_HIDDEN_ABILITY",
        "status": "HAS_STATUS",
        "growth_rate": "HAS_GROWTH_RATE"
    }
}

evolution_schema: TableSchema = {
    "primary_label": "Pokemon",  # The starting point row is a Pokemon
    "id_column": "Evolving_from",  # We identify the source node by its name column
    "name_column": "Evolving_from",  # Display name matches the source

    # We treat the target column as a branch-off node pointing to another 'Pokemon'
    "categorical_nodes": {
        "Evolving_to": "Pokemon"
    },

    # We map that structural link to your EVOLVES_TO edge
    "relationship_types": {
        "Evolving_to": "EVOLVES_TO"
    }
}

def ingest_csv_file(
        graph_store: Any,
        relative_path: str,
        title: str,
        schema: dict[str, Any],
        graph_name: str = "pokemon"
) -> None:
    """Safely loads, deeply cleans, and ingests a CSV file into FalkorDB."""
    base_dir = Path(__file__).resolve().parent
    file_path = (base_dir / relative_path).resolve()

    if not file_path.exists():
        raise FileNotFoundError(f"Target ingestion file not found at: {file_path}")

    print(f"[{title}] Starting data processing for: {file_path.name}...")

    # Load file with pandas, ensuring no spaces are left around column names
    df = pd.read_csv(file_path, skipinitialspace=True)

    sanitized_rows = sanitize_records(df.to_dict(orient="records"))
    sanitized_schema = sanitize_schema(schema)

    # Pipeline ingestion handoff
    nodes, edges = graph_store.ingest_tabular_document(
        source_file=str(file_path),
        title=title,
        records=sanitized_rows,
        schema=sanitized_schema,  # Pass the aligned sanitized configurations
        graph_name=graph_name
    )

    print(f"[{title}] Successfully processed {len(sanitized_rows)} records into "
          f"{len(nodes)} nodes and {len(edges)} edges.\n")


if __name__ == "__main__":
    graph = GraphStore(
        "redis://localhost:6380",
        use_falkordb=True
    )

    ingestion_jobs = [
        {
            "relative_path": "../test_data/pokedex_(Update_05.20).csv",
            "title": "Pokedex",
            "schema": pokemon_schema,
        },
        {
            "relative_path": "../test_data/evolution_long.csv",
            "title": "Pokemon Evolution",
            "schema": evolution_schema,
        }
    ]

    print("Initiating batch graph ingestion data pipeline...\n")
    for job in ingestion_jobs:
        try:
            ingest_csv_file(
                graph_store=graph,
                relative_path=job["relative_path"],
                title=job["title"],
                schema=job["schema"],
                graph_name="pokemon"
            )
        except Exception as e:
            print(f"🚨 Critical Failure while processing job '{job['title']}': {e}")
