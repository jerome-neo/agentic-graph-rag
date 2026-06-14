"""
Integration test suite for graph-rag.

Covers:
  1. LLM routing — shows which backend (Ollama or OpenAI) is currently active
  2. OpenAI API key probe — validates the key independently using o4-mini
  3. FalkorDB connectivity
  4. Document ingestion (entity extraction via gemma4 / unified client)
  5. Graph schema verification
  6. Full-text graph search
  7. Graph listing

HOW TO SWITCH BETWEEN OLLAMA AND OPENAI:
  Edit .env before running:

  # --- Local (default, gemma4 on Ollama) ---
  USE_LOCAL_LLM=true
  LLM_MODEL=gemma4
  LLM_URL=http://host.docker.internal:11434

  # --- OpenAI ---
  USE_LOCAL_LLM=false
  LLM_MODEL=gpt-4o-mini   # any OpenAI model name for the main app
  OPEN_AI_KEY=sk-...

NOTE: The OpenAI probe (section 2) ALWAYS runs when OPEN_AI_KEY is set,
regardless of USE_LOCAL_LLM.  It uses the fixed model 'o4-mini' just
to validate the key — it does NOT use LLM_MODEL.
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

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=True)
except ImportError:
    # Fallback: parse .env manually so we don't need python-dotenv installed
    env_path = ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                os.environ.setdefault(key.strip(), val.strip())

# Clear lru_cache so get_settings() picks up the freshly-loaded env vars
from backend.core.config import get_settings  # noqa: E402
get_settings.cache_clear()

from backend.core.llm_client import get_llm_client   # noqa: E402
from backend.services.graph_store import GraphStore   # noqa: E402
from backend.services.llm_extractor import LLMExtractor  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
OPENAI_PROBE_MODEL = "o4-mini"   # used ONLY to validate the key, never for app
# ─────────────────────────────────────────────────────────────────────────────


def section(title: str) -> None:
    print(f"\n{'─' * 60}")
    print(f"  {title}")
    print("─" * 60)


# ---------------------------------------------------------------------------
# 1. Show active LLM routing (informational)
# ---------------------------------------------------------------------------

def check_llm_routing() -> None:
    section("1. LLM routing check")
    settings = get_settings()
    print(f"  use_local_llm : {settings.use_local_llm}")
    print(f"  llm_url       : {settings.llm_url}")
    print(f"  llm_model     : {settings.llm_model}")
    print(f"  openai_api_key: {'SET ✅' if settings.openai_api_key else 'not set ❌'}")

    client, model = get_llm_client()
    # Detect routing target by inspecting the base_url of the client
    base = str(getattr(client, "base_url", "") or "")
    if "openai.com" in base:
        backend = f"OpenAI API  (model: {model})"
    else:
        backend = f"Local Ollama  {settings.llm_url}  (model: {model})"

    print(f"\n  ➜ Active backend : {backend}")
    print("✅ LLM routing check complete")


# ---------------------------------------------------------------------------
# 2. OpenAI API key probe  (always runs if key is present)
# ---------------------------------------------------------------------------

def probe_openai() -> None:
    section("2. OpenAI API key probe  [model: o4-mini]")
    settings = get_settings()

    if not settings.openai_api_key:
        print("  OPEN_AI_KEY not set — skipping OpenAI probe.")
        return

    # We always validate with a dedicated OpenAI model, NOT with LLM_MODEL.
    # This separates "is my key valid?" from "what model does the app use?".
    from openai import OpenAI
    client = OpenAI(api_key=settings.openai_api_key)

    print(f"  Calling OpenAI with probe model: {OPENAI_PROBE_MODEL} ...")
    try:
        resp = client.chat.completions.create(
            model=OPENAI_PROBE_MODEL,
            messages=[{"role": "user", "content": "Reply with the single word: hello"}],
            max_tokens=10,
        )
        answer = (resp.choices[0].message.content or "").strip().lower()
        print(f"  OpenAI response: {repr(answer)}")
        assert "hello" in answer, f"Unexpected response: {answer}"
        print(f"✅ OPEN_AI_KEY is valid — {OPENAI_PROBE_MODEL} responded correctly")
    except Exception as exc:
        print(f"❌ OpenAI probe failed: {exc}")
        raise


# ---------------------------------------------------------------------------
# 3–7. FalkorDB + ingestion + search
# ---------------------------------------------------------------------------

def run_graph_verification() -> None:
    # ── 3. Connect ────────────────────────────────────────────────────────
    section("3. FalkorDB connectivity")
    print("  Connecting to redis://localhost:6380 ...")
    store = GraphStore("redis://localhost:6380", use_falkordb=True)
    assert store.backend_name == "falkordb", (
        f"Expected backend=falkordb, got {store.backend_name}"
    )
    assert store.ping() is True, "FalkorDB ping failed"
    print("✅ Connected to FalkorDB!")

    graph_name = "verify_test_graph"

    # ── 4. Clear ──────────────────────────────────────────────────────────
    section("4. Clear test graph")
    store.clear(graph_name)
    schema_before = store.schema(graph_name)
    assert schema_before["node_count"] == 0, "Graph was not cleared correctly"
    print(f"✅ Graph '{graph_name}' cleared")

    # ── 5. Ingest ─────────────────────────────────────────────────────────
    section("5. Document ingestion  (LLM entity extraction)")
    content = (
        "Alice is a software engineer. She works at Google. "
        "Google is located in Mountain View. Bob is friends with Alice."
    )

    # LLMExtractor calls get_llm_client() internally, so it automatically
    # uses whichever backend is configured in .env (gemma4 on Ollama or OpenAI).
    llm = LLMExtractor()
    print(f"  LLM extractor available : {llm.is_available()}")
    print(f"  Model in use            : {llm.model}")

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

    # ── 6. Schema check ───────────────────────────────────────────────────
    section("6. Schema verification")
    schema_after = store.schema(graph_name)
    print("  Schema:", schema_after)
    assert schema_after["node_count"] > 0, "Expected nodes to be created"
    assert schema_after["edge_count"] > 0, "Expected edges to be created"
    print("✅ Ingestion & Schema verification passed!")

    # ── 7. Full-text search ───────────────────────────────────────────────
    section("7. Graph full-text search")
    search_res = store.search("Who is Alice?", graph_name=graph_name)
    print("  Answer :", search_res["answer"])
    print("  Cypher :", search_res["cypher"])
    node_names = [n.properties.get("name") for n in search_res["graph"]["nodes"]]
    print("  Nodes  :", node_names)
    assert len(search_res["graph"]["nodes"]) > 0, "Search returned no nodes"
    print("✅ Search verification passed!")

    # ── 8. List graphs ────────────────────────────────────────────────────
    section("8. List graphs")
    graphs = store.list_graphs()
    print("  Available graphs:", graphs)
    assert graph_name in graphs, f"'{graph_name}' not found in graph list"
    print("✅ list_graphs verification passed!")

    # ── Cleanup ───────────────────────────────────────────────────────────
    store.clear(graph_name)
    print("\n🎉 All graph verification steps completed successfully!")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    check_llm_routing()
    probe_openai()
    run_graph_verification()


if __name__ == "__main__":
    main()
