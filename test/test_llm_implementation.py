#!/usr/bin/env python
"""
Test script to verify the local LLM entity extraction implementation.
This tests both the LLM extractor functionality and the ingestion pipeline.
"""

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def test_config():
    """Test that config properly loads LLM settings."""
    from backend.core.config import get_settings

    settings = get_settings()

    assert hasattr(settings, "use_local_llm"), "Config missing use_local_llm"
    assert hasattr(settings, "llm_url"), "Config missing llm_url"
    assert hasattr(settings, "llm_model"), "Config missing llm_model"

    logger.info("✓ Config test passed")
    logger.info(f"  - use_local_llm: {settings.use_local_llm}")
    logger.info(f"  - ollama_url: {settings.llm_url}")
    logger.info(f"  - ollama_model: {settings.llm_model}")


def test_llm_extractor():
    """Test LLM extractor initialization and availability check."""
    from backend.services.llm_extractor import LLMExtractor

    extractor = LLMExtractor(ollama_url="http://localhost:11434", model="gemma3:4b")

    assert isinstance(extractor, LLMExtractor), "Failed to create LLMExtractor"
    assert hasattr(extractor, "is_available"), "LLMExtractor missing is_available method"
    assert hasattr(extractor, "extract_entities_and_relationships"), "LLMExtractor missing extract method"

    is_available = extractor.is_available()
    logger.info("✓ LLM extractor test passed")
    logger.info(f"  - LLM available: {is_available}")
    if not is_available:
        logger.warning("  - Ollama not running (this is expected in test environment)")


def test_llm_extractor_prompt_generation():
    """Test that the LLM extractor generates proper prompts."""
    from backend.services.llm_extractor import LLMExtractor

    extractor = LLMExtractor()
    test_text = "John works at Google. Mary is an engineer."

    prompt = extractor._build_extraction_prompt(test_text)
    assert isinstance(prompt, str), "Prompt should be a string"
    assert "entities" in prompt.lower(), "Prompt should mention entities"
    assert "relationships" in prompt.lower(), "Prompt should mention relationships"
    assert test_text in prompt, "Prompt should contain input text"

    logger.info("✓ LLM prompt generation test passed")


def test_graph_store_ingest_with_llm():
    """Test that graph store can accept llm_extractor parameter."""
    from backend.services.graph_store import GraphStore
    from backend.services.llm_extractor import LLMExtractor

    graph = GraphStore("redis://localhost:6379/0", use_falkordb=False)
    extractor = LLMExtractor()

    nodes, edges = graph.ingest_document(
        source_file="test.txt",
        title="Test Document",
        content="This is a test document about computers.",
        records=[],
        llm_extractor=extractor,
    )

    # Should at least have Document node
    assert len(nodes) > 0, "Should have created at least one node"
    assert any(n.label == "Document" for n in nodes), "Should have Document node"

    logger.info("✓ Graph store ingest test passed")
    logger.info(f"  - Created {len(nodes)} nodes")
    logger.info(f"  - Created {len(edges)} edges")
    if any(n.label not in ["Document", "Chunk", "Record"] for n in nodes):
        logger.info("  - LLM extracted additional entities!")


def test_ingestion_with_llm_flag():
    """Test that ingest_file accepts llm_extractor parameter."""
    from backend.services.graph_store import GraphStore
    from backend.services.ingestion import ingest_file
    from backend.services.llm_extractor import LLMExtractor

    graph = GraphStore("redis://localhost:6379/0", use_falkordb=False)
    extractor = LLMExtractor()

    # Create a temporary test file
    with NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        f.write("Apple is a technology company. Steve Jobs founded it.")
        temp_path = Path(f.name)

    try:
        result = ingest_file(graph, temp_path, "test.txt", llm_extractor=extractor)

        assert result["status"] == "ok", f"Ingestion failed: {result}"
        assert result["nodes_created"] > 0, "Should have created nodes"

        logger.info("✓ Ingestion with LLM test passed")
        logger.info(f"  - Created {result['nodes_created']} nodes")
        logger.info(f"  - Created {result['edges_created']} edges")
    finally:
        temp_path.unlink()


def test_ingestion_without_llm():
    """Test that ingest_file works without llm_extractor (fallback)."""
    from backend.services.graph_store import GraphStore
    from backend.services.ingestion import ingest_file

    graph = GraphStore("redis://localhost:6379/0", use_falkordb=False)

    # Create a temporary test file
    with NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        f.write("Basic document without LLM extraction.")
        temp_path = Path(f.name)

    try:
        result = ingest_file(graph, temp_path, "test.txt", llm_extractor=None)

        assert result["status"] == "ok", f"Ingestion failed: {result}"
        assert result["nodes_created"] > 0, "Should have created nodes"

        logger.info("✓ Ingestion fallback test passed (without LLM)")
        logger.info(f"  - Created {result['nodes_created']} nodes")
    finally:
        temp_path.unlink()


def test_models():
    """Test that models are properly defined."""
    from backend.models import QueryRequest, HealthResponse

    # Test QueryRequest
    qr = QueryRequest(question="test question")
    assert qr.question == "test question"

    # Test HealthResponse
    hr = HealthResponse(status="ok", backend="test", datastore="memory", datastore_connected=True)
    assert hr.status == "ok"

    logger.info("✓ Models test passed")


def main():
    """Run all tests."""
    print("\n" + "="*60)
    print("Testing Local LLM Entity Extraction Implementation")
    print("="*60 + "\n")

    tests = [
        ("Config", test_config),
        ("LLM Extractor", test_llm_extractor),
        ("LLM Prompt Generation", test_llm_extractor_prompt_generation),
        ("Graph Store with LLM", test_graph_store_ingest_with_llm),
        ("Ingestion with LLM", test_ingestion_with_llm_flag),
        ("Ingestion without LLM (Fallback)", test_ingestion_without_llm),
        ("Models", test_models),
    ]

    passed = 0
    failed = 0

    for test_name, test_func in tests:
        try:
            print(f"Running: {test_name}...")
            test_func()
            passed += 1
        except Exception as e:
            logger.error(f"✗ {test_name} failed: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
        print()

    print("="*60)
    print(f"Results: {passed} passed, {failed} failed")
    print("="*60 + "\n")

    if failed == 0:
        print("✓ All tests passed!")
        return 0
    else:
        print(f"✗ {failed} test(s) failed")
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main())

