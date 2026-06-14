from typing import Any

ALLOWED_CLAUSES = {
    "MATCH",
    "WHERE",
    "RETURN",
    "WITH",
    "ORDER",
    "BY",
    "LIMIT",
    "OPTIONAL",
}

class CypherValidationError(Exception):
    pass


def validate_cypher(cypher: str) -> str:
    """
    Basic Cypher safety validation.
    Restricts dangerous write operations.
    """

    normalized = " ".join(cypher.strip().upper().split())

    forbidden = [
        "CREATE ",
        "MERGE ",
        "DELETE ",
        "DETACH ",
        "SET ",
        "REMOVE ",
        "DROP ",
        "CALL ",
        "LOAD CSV",
    ]

    for keyword in forbidden:
        if keyword in normalized:
            raise CypherValidationError(
                f"Forbidden Cypher clause detected: {keyword.strip()}"
            )

    if not normalized.startswith("MATCH"):
        raise CypherValidationError(
            "Only MATCH queries are allowed"
        )

    if "RETURN" not in normalized:
        raise CypherValidationError(
            "Cypher query must contain RETURN"
        )

    return cypher


