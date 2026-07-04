"""Live integration checks for graph-rag (manual script, not run by pytest CI).

Requires running services:
  - FalkorDB on redis://localhost:6380 (docker compose up -d falkordb)
  - The LLM provider configured via .env / environment (see docs/configuration.md)

Covers:
  1. LLM routing — which provider/model is active, plus a one-token probe
  2. FalkorDB connectivity
  3. Document ingestion (entity extraction through the unified LLM layer)
  4. Schema verification
  5. Full-text graph search
  6. Graph listing

Run directly:  python test/test_integration.py
"""

from __future__ import annotations

import os
import sys
import logging
from pathlib import Path

# ---------------------------------------------------------------------------
# Bootstrap: load .env BEFORE any backend imports touch get_settings()
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

env_path = ROOT / ".env"
if env_path.exists():
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip())

from backend.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from backend.core.llm import create_llm_client  # noqa: E402
from backend.services.graph_store import GraphStore  # noqa: E402
from backend.services.llm_extractor import LLMExtractor  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)


def section(title: str) -> None:
    print(f"\n{'─' * 60}")
    print(f"  {title}")
    print("─" * 60)


# ---------------------------------------------------------------------------
# 1. LLM routing + probe
# ---------------------------------------------------------------------------

def check_llm() -> None:
    section("1. LLM routing check")
    settings = get_settings()
    print(f"  provider : {settings.llm_provider}")
    print(f"  model    : {settings.llm_model}")
    print(f"  base_url : {settings.llm_base_url or '(provider default)'}")
    print(f"  api key  : {'SET ✅' if settings.llm_api_key else 'not set'}")

    client = create_llm_client()
    print(f"\n  Probing {client.provider}/{client.model} ...")
    reply = client.complete_text("Reply with the single word: hello", max_tokens=1000)
    print(f"  Response: {reply!r}")
    assert "hello" in reply.lower(), f"Unexpected response: {reply}"
    print("✅ LLM probe passed")


# ---------------------------------------------------------------------------
# 2–6. FalkorDB + ingestion + search
# ---------------------------------------------------------------------------

def run_graph_verification() -> None:
    section("2. FalkorDB connectivity")
    falkordb_url = os.getenv("FALKORDB_URL", "redis://localhost:6380")
    print(f"  Connecting to {falkordb_url} ...")
    store = GraphStore(falkordb_url, use_falkordb=True)
    assert store.backend_name == "falkordb", f"Expected falkordb, got {store.backend_name}"
    assert store.ping() is True, "FalkorDB ping failed"
    print("✅ Connected to FalkorDB!")

    graph_name = "verify_test_graph"

    section("3. Clear test graph")
    store.clear(graph_name)
    assert store.schema(graph_name)["node_count"] == 0, "Graph was not cleared correctly"
    print(f"✅ Graph '{graph_name}' cleared")

    section("4. Document ingestion (LLM entity extraction)")
    content = (
        "Alice is a software engineer. She works at Google. "
        "Google is located in Mountain View. Bob is friends with Alice."
    )
    llm = LLMExtractor()
    print(f"  LLM extractor available : {llm.is_available()}")

    nodes, edges = store.ingest_document(
        source_file="test_doc.txt",
        title="Test Document",
        content=content,
        metadata={"category": "test"},
        records=None,
        llm_extractor=llm,
        graph_name=graph_name,
    )
    print(f"  Ingested: {len(nodes)} nodes, {len(edges)} edges")

    section("5. Schema verification")
    schema_after = store.schema(graph_name)
    print("  Schema:", schema_after)
    assert schema_after["node_count"] > 0, "Expected nodes to be created"
    assert schema_after["edge_count"] > 0, "Expected edges to be created"
    print("✅ Ingestion & schema verification passed!")

    section("6. Graph full-text search")
    search_res = store.search("Who is Alice?", graph_name=graph_name)
    print("  Answer :", search_res["answer"])
    node_names = [n.properties.get("name") for n in search_res["graph"]["nodes"]]
    print("  Nodes  :", node_names)
    assert len(search_res["graph"]["nodes"]) > 0, "Search returned no nodes"
    print("✅ Search verification passed!")

    section("7. List graphs")
    graphs = store.list_graphs()
    print("  Available graphs:", graphs)
    assert graph_name in graphs, f"'{graph_name}' not found in graph list"
    print("✅ list_graphs verification passed!")

    store.clear(graph_name)
    print("\n🎉 All graph verification steps completed successfully!")


def main() -> None:
    check_llm()
    run_graph_verification()


if __name__ == "__main__":
    main()
