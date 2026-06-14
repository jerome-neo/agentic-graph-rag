from typing import TypedDict, List, Optional


class TableSchema(TypedDict):
    primary_label: str  # e.g., "Pokemon", "Employee", "Product"
    id_column: str  # e.g., "pokedex_number", "employee_id", "sku"
    name_column: str  # e.g., "name", "full_name", "title"

    # Columns that should branch off into their own unique nodes (Categorical/Shared attributes)
    # Maps column name -> Desired Graph Node Label (e.g., {"type_1": "Type", "generation": "Generation"})
    categorical_nodes: dict[str, str]

    # Edges to draw from primary entity to categorical nodes (e.g., {"type_1": "HAS_TYPE"})
    relationship_types: dict[str, str]