"""Agentic GraphRAG engine.

The agent answers natural-language questions by planning against the live
graph schema and executing read-only Cypher, using the model's **native tool
calling** through the provider-agnostic LLM layer. Models that don't support
tool calling (e.g. some small local models) transparently fall back to a
structured-JSON planning loop with identical behaviour and streaming events.

Streamed events (SSE payloads consumed by the frontend):
    {"type": "thought", "content": str}
    {"type": "tool_start", "name": str, "input": dict}
    {"type": "tool_output", "name": str, "output": Any}
    {"type": "final_answer", "content": str}
    {"type": "graph", "content": {"nodes": [...], "edges": [...]}}
    {"type": "error", "content": str}
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Generator, Optional

from backend.core.llm import (
    ChatMessage,
    LLMClient,
    ToolCall,
    ToolResult,
    ToolSpec,
    ToolsNotSupportedError,
    create_llm_client,
)
from backend.helper.cypher_helper import validate_cypher
from backend.services.graph_store import GraphStore
from backend.services.memory import BaseMemory

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 15
MAX_CYPHER_FAILURES = 5
MAX_OBSERVATION_CHARS = 8000


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------

@dataclass
class AgentTool:
    spec: ToolSpec
    handler: Callable[["AgentContext", dict[str, Any]], Any]


@dataclass
class AgentContext:
    """Per-run state shared by tool handlers."""

    graph: GraphStore
    graph_name: str
    nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    edges: dict[str, dict[str, Any]] = field(default_factory=dict)
    cypher_failures: int = 0
    executed_cypher: list[str] = field(default_factory=list)


def _get_schema(ctx: AgentContext, _: dict[str, Any]) -> Any:
    return ctx.graph.schema_for_llm(ctx.graph_name)


def _execute_cypher(ctx: AgentContext, tool_input: dict[str, Any]) -> Any:
    query = (tool_input.get("query") or "").strip()
    if not query:
        raise ValueError("No Cypher query provided. Pass {'query': '<MATCH ...>'}")
    validate_cypher(query)
    result = ctx.graph.execute_validated_query(query, ctx.graph_name)
    if result is None:
        raise ConnectionError("Graph database is not connected; Cypher execution is unavailable.")
    ctx.executed_cypher.append(query)
    return _serialize_result_set(ctx, result)


def _serialize_result_set(ctx: AgentContext, result: Any) -> list[list[str]]:
    """Render a FalkorDB result set to text rows, capturing nodes/edges for viz."""
    rows: list[list[str]] = []
    for row in result.result_set:
        cells: list[str] = []
        for col in row:
            if hasattr(col, "labels") and hasattr(col, "properties"):
                node_id = col.properties.get("id") or str(col.id)
                label = col.labels[0] if col.labels else "Node"
                ctx.nodes.setdefault(node_id, {
                    "id": node_id,
                    "label": label,
                    "properties": col.properties,
                })
                cells.append(f"Node(id={node_id}, label={label}, props={col.properties})")
            elif hasattr(col, "relation_type") and hasattr(col, "properties"):
                src, dest = str(col.src_node_id), str(col.dest_node_id)
                edge_id = col.properties.get("id") or f"{src}-{dest}-{col.relation_type}"
                ctx.edges.setdefault(edge_id, {
                    "id": edge_id,
                    "source": src,
                    "target": dest,
                    "type": col.relation_type,
                    "properties": col.properties,
                })
                cells.append(f"Relationship({src})-[:{col.relation_type}]->({dest})")
            else:
                cells.append(str(col))
        rows.append(cells)
    return rows


AGENT_TOOLS: list[AgentTool] = [
    AgentTool(
        spec=ToolSpec(
            name="get_schema",
            description=(
                "Return the schema of the active graph: node labels with their "
                "property keys, and relationship patterns (from)-[type]->(to). "
                "Call this once before writing any Cypher."
            ),
            input_schema={"type": "object", "properties": {}, "required": []},
        ),
        handler=_get_schema,
    ),
    AgentTool(
        spec=ToolSpec(
            name="execute_cypher",
            description=(
                "Execute a read-only Cypher query against FalkorDB and return the "
                "matching rows. Only MATCH...RETURN queries are allowed; writes are "
                "rejected. FalkorDB requires directed relationship patterns: use "
                "(a)-[r]->(b), never (a)-[r]-(b)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The Cypher query, e.g. MATCH (n:Label) RETURN n LIMIT 10",
                    }
                },
                "required": ["query"],
            },
        ),
        handler=_execute_cypher,
    ),
]

TOOLS_BY_NAME = {tool.spec.name: tool for tool in AGENT_TOOLS}


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a GraphRAG assistant that answers questions by querying a FalkorDB \
graph database with Cypher.

Workflow:
1. Call get_schema first (once) to learn the labels, properties, and relationship patterns.
2. Write the smallest Cypher query that answers the question and run it with execute_cypher. \
Expand only if needed.
3. When you have the facts, reply with the final answer. Base it strictly on retrieved data; \
if nothing was found, say so plainly.

Cypher rules for FalkorDB:
- Labels, relationship types, and property names are CASE-SENSITIVE — copy them exactly from the schema. Never invent them.
- Relationships must be directed: (a)-[r:TYPE]->(b). Undirected patterns are not supported.
- Compare user-provided strings case-insensitively: WHERE toLower(n.name) = toLower('value'). \
Never lowercase labels or relationship types.
- Use LIMIT unless the user asks for everything; return only the fields you need.
- If a query fails, read the error, fix only the failing part, and never retry an identical query.

Return entire nodes (RETURN n) when the user asks about entities so results can be visualised.
Answer with human-readable values (names, titles) — never internal ids or hashes."""

JSON_FALLBACK_INSTRUCTIONS = """You cannot call tools natively. Instead, on every turn respond \
with ONE JSON object (no markdown, no prose) matching:
{
  "thought": "your reasoning about the next step",
  "tool": "get_schema" | "execute_cypher" | "none",
  "tool_input": {"query": "<cypher, only for execute_cypher>"},
  "final_answer": "<your answer — only when tool is 'none'>"
}"""


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------

class AgentEngine:
    """Runs the agent loop and streams progress events."""

    def __init__(self, llm_client: Optional[LLMClient] = None, runtime: Any = None) -> None:
        # ``runtime`` (an LLMRuntime) wins over a fixed client, so provider/model
        # switches from the UI take effect on the next question without restart.
        self._llm_client = llm_client
        self._runtime = runtime

    def _client(self) -> LLMClient:
        if self._runtime is not None:
            return self._runtime.client()
        if self._llm_client is None:
            self._llm_client = create_llm_client()
        return self._llm_client

    def run_generator(
        self,
        question: str,
        graph: GraphStore,
        graph_name: str,
        memory: BaseMemory,
        max_iterations: int = MAX_ITERATIONS,
    ) -> Generator[dict[str, Any], None, None]:
        logger.info("Agent run started: %r on graph %r", question, graph_name)
        try:
            client = self._client()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to initialise LLM client")
            yield {"type": "error", "content": f"LLM client initialisation error: {exc}"}
            return

        ctx = AgentContext(graph=graph, graph_name=graph_name)
        messages = self._build_history(memory)
        messages.append(ChatMessage(role="user", content=question))

        system = SYSTEM_PROMPT
        # Hand the model the live schema up front. Small local models often
        # skip the get_schema call and hallucinate labels without this.
        try:
            schema = graph.schema_for_llm(graph_name)
            system += (
                "\n\nCurrent graph schema (labels, properties, relationships):\n"
                + json.dumps(schema, ensure_ascii=False, default=str)[:4000]
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not prefetch schema: %s", exc)
        summary = memory.get_summary()
        if summary:
            system += f"\n\nSummary of the earlier conversation with this user:\n{summary}"

        final_answer = ""
        try:
            runner = self._run_tool_loop(client, ctx, messages, max_iterations, system=system)
            for event in runner:
                if event["type"] == "final_answer":
                    final_answer = event["content"]
                yield event
        except ToolsNotSupportedError:
            logger.info("Model %s rejected native tools; using JSON planning fallback", client.model)
            for event in self._run_json_loop(client, ctx, question, memory, max_iterations,
                                             system=system):
                if event["type"] == "final_answer":
                    final_answer = event["content"]
                yield event
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent loop failed")
            yield {"type": "error", "content": str(exc)}
            return

        if final_answer:
            memory.add_message("user", question)
            memory.add_message("assistant", final_answer)

        self._fetch_linking_edges(ctx)
        yield {
            "type": "graph",
            "content": {"nodes": list(ctx.nodes.values()), "edges": list(ctx.edges.values())},
        }

    # -- Native tool-calling loop -------------------------------------------

    def _run_tool_loop(
        self,
        client: LLMClient,
        ctx: AgentContext,
        messages: list[ChatMessage],
        max_iterations: int,
        system: str = SYSTEM_PROMPT,
    ) -> Generator[dict[str, Any], None, None]:
        tools = [tool.spec for tool in AGENT_TOOLS]

        for iteration in range(1, max_iterations + 1):
            logger.debug("Agent iteration %d/%d", iteration, max_iterations)
            response = client.complete(messages, system=system, tools=tools)

            if response.stop_reason == "refusal":
                yield {"type": "final_answer",
                       "content": "The model declined to answer this request."}
                return

            if response.text.strip():
                event_type = "thought" if response.tool_calls else "final_answer"
                yield {"type": event_type, "content": response.text.strip()}
                if not response.tool_calls:
                    return

            if not response.tool_calls:
                yield {"type": "final_answer",
                       "content": "I could not derive an answer from the graph."}
                return

            messages.append(ChatMessage(
                role="assistant",
                content=response.text,
                tool_calls=response.tool_calls,
            ))
            results: list[ToolResult] = []
            for call in response.tool_calls:
                result, events = self._execute(ctx, call)
                for event in events:
                    yield event
                results.append(result)
            messages.append(ChatMessage(role="user", tool_results=results))

            if ctx.cypher_failures >= MAX_CYPHER_FAILURES:
                messages.append(ChatMessage(
                    role="user",
                    content=(
                        "Too many failed Cypher attempts. Stop querying and give your "
                        "best final answer from the information gathered so far."
                    ),
                ))

        yield {"type": "final_answer",
               "content": "I reached the maximum number of reasoning steps without a definitive "
                          "answer. Try narrowing the question."}

    def _execute(
        self,
        ctx: AgentContext,
        call: ToolCall,
    ) -> tuple[ToolResult, list[dict[str, Any]]]:
        """Run one tool call; returns the result plus the events to stream."""
        events: list[dict[str, Any]] = [
            {"type": "tool_start", "name": call.name, "input": call.input}
        ]
        tool = TOOLS_BY_NAME.get(call.name)
        if tool is None:
            observation = f"Error: unknown tool {call.name!r}"
            is_error = True
        else:
            try:
                output = tool.handler(ctx, call.input)
                observation = json.dumps(output, ensure_ascii=False, default=str)
                is_error = False
            except Exception as exc:  # noqa: BLE001
                if call.name == "execute_cypher":
                    ctx.cypher_failures += 1
                observation = f"Error executing {call.name}: {exc}"
                is_error = True
                logger.warning("Tool %s failed: %s", call.name, exc)

        if len(observation) > MAX_OBSERVATION_CHARS:
            observation = observation[:MAX_OBSERVATION_CHARS] + "... [truncated]"
        events.append({
            "type": "tool_output",
            "name": call.name,
            "output": observation if is_error else _safe_load(observation),
        })
        return ToolResult(tool_call_id=call.id, content=observation, is_error=is_error), events

    # -- JSON planning fallback (models without native tool calling) --------

    def _run_json_loop(
        self,
        client: LLMClient,
        ctx: AgentContext,
        question: str,
        memory: BaseMemory,
        max_iterations: int,
        system: str = SYSTEM_PROMPT,
    ) -> Generator[dict[str, Any], None, None]:
        steps: list[str] = []
        system = f"{system}\n\n{JSON_FALLBACK_INSTRUCTIONS}"

        for _ in range(max_iterations):
            context_parts = [f"Conversation history:\n{memory.get_context()}"]
            if steps:
                context_parts.append("Steps so far:\n" + "\n\n".join(steps))
            prompt = "\n\n".join(context_parts) + f"\n\nUser question: {question}"

            try:
                plan = client.complete_json(prompt, system=system)
            except Exception as exc:  # noqa: BLE001
                steps.append(f"Planner output was invalid JSON ({exc}). Output valid JSON only.")
                yield {"type": "thought", "content": "Retrying with a corrected plan format..."}
                continue

            thought = str(plan.get("thought", "")).strip()
            tool_name = plan.get("tool", "none")
            if thought:
                yield {"type": "thought", "content": thought}

            if tool_name not in TOOLS_BY_NAME:
                answer = str(plan.get("final_answer") or "").strip()
                yield {"type": "final_answer",
                       "content": answer or "I could not derive an answer from the graph."}
                return

            tool_input = plan.get("tool_input") or {}
            call = ToolCall(id=f"json-{len(steps)}", name=tool_name, input=tool_input)
            result, events = self._execute(ctx, call)
            for event in events:
                yield event
            steps.append(
                f"Thought: {thought}\nTool: {tool_name}\nInput: {json.dumps(tool_input)}\n"
                f"Observation: {result.content}"
            )
            if ctx.cypher_failures >= MAX_CYPHER_FAILURES:
                steps.append("Too many failed Cypher attempts — produce a final answer now.")

        yield {"type": "final_answer",
               "content": "I reached the maximum number of reasoning steps without a definitive "
                          "answer. Try narrowing the question."}

    # -- Helpers -------------------------------------------------------------

    @staticmethod
    def _build_history(memory: BaseMemory) -> list[ChatMessage]:
        history: list[ChatMessage] = []
        for msg in memory.get_messages():
            role = msg.get("role", "user")
            if role in ("user", "assistant") and msg.get("content"):
                history.append(ChatMessage(role=role, content=msg["content"]))
        return history

    @staticmethod
    def _fetch_linking_edges(ctx: AgentContext) -> None:
        """Fetch edges between retrieved nodes so the visual graph is connected."""
        if not ctx.nodes or not (ctx.graph.use_falkordb and ctx.graph._falkordb is not None):
            return
        try:
            g = ctx.graph._falkordb.select_graph(ctx.graph_name)
            result = g.query(
                "MATCH (a)-[r]->(b) WHERE a.id IN $ids AND b.id IN $ids "
                "RETURN a.id, b.id, type(r), r",
                {"ids": list(ctx.nodes.keys())},
            )
            for src, dest, r_type, rel in result.result_set:
                edge_id = rel.properties.get("id") or f"{src}-{dest}-{r_type}"
                ctx.edges.setdefault(edge_id, {
                    "id": edge_id,
                    "source": src,
                    "target": dest,
                    "type": r_type,
                    "properties": rel.properties,
                })
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not fetch linking edges: %s", exc)


def _safe_load(payload: str) -> Any:
    try:
        return json.loads(payload)
    except (json.JSONDecodeError, TypeError):
        return payload
