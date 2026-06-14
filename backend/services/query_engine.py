from __future__ import annotations

import json
import logging
import re
from typing import Any

from openai import OpenAI

from backend.core.config import Settings
from backend.models import GraphResponse, QueryResponse
from backend.services.graph_store import GraphStore
from backend.core.llm_client import get_llm_client

logger = logging.getLogger(__name__)

GRAPH_QA_TEMPLATE = """You are a graph-analysis assistant. Use the following extracted Graph Context (Entities and Relationships) to answer the user's question.

Graph Context:
{graph_context}

Question:
{question}

Answer concisely based strictly on the nodes and connections provided above:
"""

CYPHER_TEMPLATE = """You are a FalkorDB Cypher expert.
Use ONLY labels, relationships, and properties present in the schema.
Return ONLY valid Cypher.
Do not explain.
Do not use markdown.
Do not wrap the answer in triple backticks.
Do generate a query based on the schema that will help with the question.

Example:
MATCH (p:Pokemon {{name: "Bulbasaur"}})-[:HAS_TYPE]->(t:Type)<-[:HAS_TYPE]-(peer:Pokemon)
WHERE peer.name <> "Bulbasaur"
RETURN peer.name, t.type_1 AS SharedType

Schema:
{schema}

Question:
{question}
"""

RESPONSE_TEMPLATE = """
Question:
{question}

Graphed relation:
{graph_context}

Instruction:
Give your best answer based on the graph.
"""


def _strip_code_fences(text: str) -> str:
    text = re.sub(r"```[a-zA-Z]*", "", text)
    text = text.replace("```", "")
    return text.strip()


def _json_safe(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "__dict__") and not isinstance(value, (str, int, float, bool)):
        try:
            return {k: _json_safe(v) for k, v in value.__dict__.items() if not k.startswith("_")}
        except Exception:
            return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return value


def _safe_json_dumps(value: Any, indent: int = 2) -> str:
    return json.dumps(_json_safe(value), indent=indent, ensure_ascii=False, default=str)


def _extract_graph_payload(result: Any) -> dict[str, Any]:
    """
    Normalize whatever the graph layer returns into:
    {
        "nodes": [...],
        "edges": [...]
    }
    """
    if result is None:
        return {"nodes": [], "edges": []}

    if hasattr(result, "model_dump"):
        dumped = result.model_dump()
        if isinstance(dumped, dict) and "graph" in dumped:
            graph = dumped["graph"]
            if isinstance(graph, dict):
                return {
                    "nodes": graph.get("nodes", []),
                    "edges": graph.get("edges", []),
                }
        if isinstance(dumped, dict) and "nodes" in dumped and "edges" in dumped:
            return {
                "nodes": dumped.get("nodes", []),
                "edges": dumped.get("edges", []),
            }

    if isinstance(result, dict):
        if "graph" in result and isinstance(result["graph"], dict):
            return {
                "nodes": result["graph"].get("nodes", []),
                "edges": result["graph"].get("edges", []),
            }
        if "nodes" in result and "edges" in result:
            return {
                "nodes": result.get("nodes", []),
                "edges": result.get("edges", []),
            }

    return {"nodes": [], "edges": []}


def _source_files_from_nodes(nodes: list[Any]) -> list[str]:
    source_files: set[str] = set()

    for node in nodes:
        if hasattr(node, "model_dump"):
            node = node.model_dump()
        if not isinstance(node, dict):
            continue

        props = node.get("properties", {})
        if isinstance(props, dict):
            source_file = props.get("source_file")
            if source_file:
                source_files.add(str(source_file))

    return sorted(source_files)


class UniversalQueryEngine:
    def __init__(self, base_url: str = "http://host.docker.internal:11434/v1", model: str = "gemma3:4b"):
        try:
            self.client, self.model = get_llm_client()
            logger.info("Successfully initialized query engine client with model=%s", self.model)
        except Exception as e:
            logger.exception("Failed to initialize query engine client: %s", e)

    def query(self, prompt_template: str, variables: dict[str, Any], label: str = "llm") -> str:
        try:
            filled_prompt = prompt_template.format(**variables)
            logger.info("[%s] Sending prompt to model=%s", label, self.model)
            logger.debug("[%s] Prompt:\n%s", label, filled_prompt)

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a careful assistant that follows instructions exactly.",
                    },
                    {"role": "user", "content": filled_prompt},
                ],
            )

            content = response.choices[0].message.content or ""
            content = content.strip()

            logger.info("[%s] Received response from model=%s", label, self.model)
            logger.debug("[%s] Raw response:\n%s", label, content)

            return content
        except Exception as e:
            logger.exception("[%s] LLM query failed: %s", label, e)
            return f"Error: {e}"


query_engine = UniversalQueryEngine()


def _get_schema_for_llm(graph: GraphStore, graph_name: str) -> str:
    """
    Prefer a dedicated schema-for-LLM method if available.
    Fall back to a generic schema method if that is what the store exposes.
    """
    # if hasattr(graph, "schema_for_llm") and callable(getattr(graph, "schema_for_llm")):
    #     logger.info("Fetching schema via graph.schema_for_llm(%s)", graph_name)
    #     schema = graph.schema_for_llm(graph_name)
    #     return schema if isinstance(schema, str) else _safe_json_dumps(schema)

    if hasattr(graph, "schema") and callable(getattr(graph, "schema")):
        logger.info("Fetching schema via graph.schema(%s)", graph_name)
        schema = graph.schema(graph_name)
        return schema if isinstance(schema, str) else _safe_json_dumps(schema)

    logger.warning("No schema method found on GraphStore.")
    return "No graph schema available."


def generate_cypher(graph: GraphStore, question: str, graph_name: str) -> str:
    schema = _get_schema_for_llm(graph, graph_name)
    logger.info("Generating Cypher for question=%r", question)

    cypher = query_engine.query(
        prompt_template=CYPHER_TEMPLATE,
        variables={"schema": schema, "question": question},
        label="cypher_generation",
    )

    cypher = _strip_code_fences(cypher)
    logger.info("Generated Cypher:\n%s", cypher)

    return cypher


def generate_coherent_response(graph_context: Any, question: str) -> str:
    graph_context_text = (
        _safe_json_dumps(graph_context)
        if not isinstance(graph_context, str)
        else graph_context
    )

    logger.info("Generating final coherent response from graph context.")
    logger.debug("Final answer graph context:\n%s", graph_context_text)

    return query_engine.query(
        prompt_template=RESPONSE_TEMPLATE,
        variables={
            "graph_context": graph_context_text,
            "question": question,
        },
        label="answer_synthesis",
    )


def answer_question(
    graph: GraphStore,
    question: str,
    prompt_template: str = GRAPH_QA_TEMPLATE,
    graph_name: str = "graph_rag",
) -> QueryResponse:
    """
    Synchronous entrypoint for compatibility. Runs the AgentEngine loop to completion.
    """
    from backend.services.agent import AgentEngine
    from backend.services.memory import InMemoryMemory

    logger.info("============================================================")
    logger.info("answer_question (agentic sync) called for question=%r", question)

    memory = InMemoryMemory()
    agent = AgentEngine()

    final_answer = ""
    graph_payload = {"nodes": [], "edges": []}
    cyphers = []

    for event in agent.run_generator(question, graph, graph_name, memory):
        if event["type"] == "final_answer":
            final_answer = event["content"]
        elif event["type"] == "tool_start" and event["name"] == "execute_cypher":
            cyphers.append(event["input"].get("query", ""))
        elif event["type"] == "graph":
            graph_payload = event["content"]

    graph_response = GraphResponse(
        nodes=graph_payload.get("nodes", []),
        edges=graph_payload.get("edges", []),
    )

    cypher_str = "; ".join(cyphers) if cyphers else ""
    source_files = _source_files_from_nodes(graph_payload.get("nodes", []))

    response = QueryResponse(
        question=question,
        answer=final_answer,
        cypher=cypher_str,
        graph=graph_response,
        matched_terms=[],
        source_files=source_files,
    )

    logger.info("Returning QueryResponse successfully.")
    logger.info("============================================================")
    return response