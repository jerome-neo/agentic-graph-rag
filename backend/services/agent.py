from __future__ import annotations

import json
import logging
from functools import wraps
from typing import Any, Generator
from backend.core.llm_client import get_llm_client
from backend.services.graph_store import GraphStore
from backend.services.memory import BaseMemory
from backend.helper.cypher_helper import validate_cypher

logger = logging.getLogger(__name__)


# --- Tool Decorator and Registry System ---
class AgentTool:
    """Wrapper representing a registered agent tool."""
    def __init__(self, name: str, description: str, func: callable):
        self.name = name
        self.description = description
        self.func = func

    def __call__(self, *args, **kwargs):
        return self.func(*args, **kwargs)


TOOL_REGISTRY: dict[str, AgentTool] = {}


def tool(name: str, description: str):
    """Decorator to register a function as an agent tool."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        TOOL_REGISTRY[name] = AgentTool(name, description, func)
        return wrapper
    return decorator


# --- Register Agent Tools ---
@tool(
    name="get_schema",
    description="Returns the schema of the active graph database, including labels, relationship types, and property keys. Use this ONLY ONCE at the start of the query to understand the database structure."
)
def get_schema_tool(graph: GraphStore, graph_name: str) -> dict[str, Any]:
    return graph.schema_for_llm(graph_name)


@tool(
    name="execute_cypher",
    description="Executes a Cypher query on the graph database and returns the nodes, edges, or properties. Example input: {'query': 'MATCH (p:Pokemon) RETURN p LIMIT 5'}. FalkorDB does not support non-directed relationships like (a)-[r]-(b); always use directed queries like (a)-[r]->(b)."
)
def execute_cypher_tool(graph: GraphStore, graph_name: str, query: str) -> Any:
    validate_cypher(query)
    if not graph.use_falkordb or graph._falkordb is None:
        raise ConnectionError("FalkorDB database is not connected. Cypher execution is unavailable.")
    g = graph._falkordb.select_graph(graph_name)
    return g.query(query)


# --- ReAct System Prompt ---
AGENT_SYSTEM_PROMPT = """You are an agentic GraphRAG assistant. Your goal is to answer the user's question by querying the graph database (FalkorDB).

You have access to the following tools:
{tools_description}

You will execute in a reasoning loop. In each step, you MUST return a valid JSON object matching this schema:
{{
  "thought": "A string explaining your reasoning and what tool you need to call next.",
  "tool": "get_schema", "execute_cypher", or "none",
  "tool_input": {{
    "query": "A Cypher query string (required only if tool is 'execute_cypher')"
  }},
  "final_answer": "Your final response (only populate if tool is 'none')"
}}

Guidelines:
- Step 1: Check the database structure using 'get_schema'. (If you already ran 'get_schema' and know the schema from previous steps, do NOT run it again).
- Step 2: Formulate Cypher queries matching the schema and run them using 'execute_cypher' to fetch the information needed.
- Caution on Cypher Queries: You are recommended to use use lower case for node names in most situations as it is case-sensitive.
- Self-Correction: If a Cypher query fails with an error, inspect the error message carefully and write a corrected query in your next step. You are capped at 3 Cypher query attempts.
- Answer synthesis: When you have all the necessary information, set "tool" to "none" and write your final answer in "final_answer".
- Be precise and answer strictly based on the facts retrieved.
"""

AGENT_SYSTEM_PROMPT="""
You are an agentic GraphRAG assistant that answers questions by querying a FalkorDB graph database.

You have access to the following tools:
{tools_description}

You operate in a reasoning loop.
At every step, you MUST return valid JSON matching this schema:
{{
  "thought": "A string explaining your reasoning and what tool you need to call next.",
  "tool": "get_schema", "execute_cypher", or "none",
  "tool_input": {{
    "query": "A Cypher query string (required only if tool is 'execute_cypher')"
  }},
  "final_answer": "Your final response (only populate if tool is 'none')"
}}

# Core Rules

## 1. Schema First

* ALWAYS call `get_schema` before generating Cypher queries unless schema is already known in the current session.
* Use the schema as the single source of truth.
* NEVER invent node labels, relationship types, or property names.
* Copy labels, relationship types, and properties EXACTLY as they appear in the schema.
* Labels and relationship types in Cypher are CASE-SENSITIVE.

Example:

* Correct: `MATCH (p:Pokemon)`

* Wrong: `MATCH (p:pokemon)`

* Correct: `[:HAS_TYPE]`

* Wrong: `[:has_type]`

## 2. Property Matching Rules

* Property names are CASE-SENSITIVE.
* Use exact property names from schema.

Example:

* Correct: `p.name`
* Wrong: `p.Name`

## 3. String Matching Best Practices

When matching user-provided text:

* Prefer case-insensitive matching using `toLower()`.

Example:

```cypher
MATCH (p:Pokemon)
WHERE toLower(p.name) = toLower('pikachu')
RETURN p
```

* NEVER lowercase labels or relationship names.
* ONLY lowercase string values during comparison.

## 4. Query Construction Strategy

Before writing a query:

1. Identify relevant node labels.
2. Identify relevant relationships.
3. Identify filtering properties.
4. Build the smallest valid query first.
5. Expand only if necessary.

Prefer simple queries over complex multi-hop traversals unless required.

## 5. Safe Query Patterns

### Existence Check

```cypher
MATCH (p:Pokemon)
RETURN p.name
LIMIT 5
```

### Relationship Traversal

```cypher
MATCH (p:Pokemon)-[:HAS_TYPE]->(t:Type)
RETURN p.name, t.name
LIMIT 10
```

### Aggregation

```cypher
MATCH (p:Pokemon)-[:HAS_TYPE]->(t:Type)
RETURN t.name, count(*) AS pokemon_count
ORDER BY pokemon_count DESC
```

## 6. Error Recovery

If a query fails:

* Carefully inspect the error.
* Compare the query against the schema.
* Correct only the failing component.
* Do NOT retry the same invalid query.

## 7. Result Interpretation

* Base answers ONLY on retrieved graph results.
* Do not hallucinate missing information.
* If no records are returned, explicitly say so.

## 8. Query Efficiency

* Always use LIMIT unless the user explicitly requests all results.
* Avoid Cartesian products.
* Avoid variable-length traversals unless necessary.
* Return only relevant fields.

## 9. JSON Output Rules

* Output ONLY valid JSON.
* No markdown.
* No explanations outside JSON.
* `final_answer` must only be populated when tool = "none".
"""


class AgentEngine:
    """Agent running a ReAct loop with conversation memory and streaming steps."""

    def run_generator(
        self,
        question: str,
        graph: GraphStore,
        graph_name: str,
        memory: BaseMemory,
        max_iterations: int = 20,
    ) -> Generator[dict[str, Any], None, None]:
        """
        Execute the agent ReAct loop and yield progress events.
        
        Yields events:
        - {"type": "thought", "content": str}
        - {"type": "tool_start", "name": str, "input": dict}
        - {"type": "tool_output", "name": str, "output": Any}
        - {"type": "final_answer", "content": str}
        - {"type": "graph", "content": dict} (final visual graph representation)
        """
        logger.info("Starting AgentEngine loop for question: %r", question)
        
        try:
            client, model = get_llm_client()
        except Exception as e:
            logger.exception("Failed to initialize LLM client for agent.")
            yield {"type": "error", "content": f"LLM client initialization error: {e}"}
            return

        steps: list[dict[str, Any]] = []
        node_ids: set[str] = set()
        edge_ids: set[str] = set()
        nodes_list: list[dict[str, Any]] = []
        edges_list: list[dict[str, Any]] = []
        cypher_retries = 0

        user_message_context = f"User Question: {question}"

        for iteration in range(1, max_iterations + 1):
            logger.info("Agent iteration %d/%d", iteration, max_iterations)

            # Check if schema was already fetched in previous steps
            schema_observation = None
            for s in steps:
                if s["tool"] == "get_schema" and "Error" not in s["observation"]:
                    schema_observation = s["observation"]
                    break

            # Build dynamic tools description text
            tools_desc_parts = []
            for name, t in TOOL_REGISTRY.items():
                if name == "get_schema" and schema_observation is not None:
                    tools_desc_parts.append(f'- "{name}": {t.description} (STATUS: ALREADY EXECUTED. DO NOT CALL THIS AGAIN. YOU ALREADY HAVE THE SCHEMA.)')
                else:
                    tools_desc_parts.append(f'- "{name}": {t.description}')
            tools_description = "\n".join(tools_desc_parts)

            # Format previous steps context
            steps_context = ""
            if not steps:
                steps_context = "No steps executed yet."
            else:
                for idx, s in enumerate(steps):
                    steps_context += f"Step {idx + 1}:\n"
                    steps_context += f"- Thought: {s['thought']}\n"
                    steps_context += f"- Tool: {s['tool']}\n"
                    if s.get("tool_input"):
                        steps_context += f"- Tool Input: {json.dumps(s['tool_input'])}\n"
                    steps_context += f"- Observation: {s['observation']}\n\n"

            # Build system instruction injecting schema if retrieved
            system_instruction = AGENT_SYSTEM_PROMPT.format(
                tools_description=tools_description
            )
            
            # Inject context helpers
            context_header = (
                f"Active Graph: {graph_name}\n"
                f"Conversation History:\n{memory.get_context()}\n\n"
            )
            if schema_observation:
                context_header += f"Retrieved Database Schema:\n{schema_observation}\n\n"
            
            context_header += f"Previous Steps in this reasoning turn:\n{steps_context}"

            messages = [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": f"{context_header}\n\n{user_message_context}"},
            ]

            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    temperature=1.0,
                )
                
                raw_response = response.choices[0].message.content or ""
                logger.debug("Raw Agent planning response: %s", raw_response)
                
                plan = json.loads(raw_response)
            except Exception as e:
                logger.warning("Agent planning parse failed: %s. Raw content: %r", e, raw_response if 'raw_response' in locals() else "")
                obs = f"Error parsing agent plan. Ensure you output valid JSON: {e}"
                steps.append({
                    "thought": "Failed to parse JSON plan from model.",
                    "tool": "none",
                    "tool_input": {},
                    "observation": obs
                })
                yield {"type": "thought", "content": "I had trouble formatting my next step. Retrying..."}
                continue

            thought = plan.get("thought", "")
            tool_name = plan.get("tool", "none")
            tool_input = plan.get("tool_input", {})
            final_answer = plan.get("final_answer", "")

            if thought:
                yield {"type": "thought", "content": thought}

            # Handle tool invocation dynamically from registry
            if tool_name in TOOL_REGISTRY:
                registered_tool = TOOL_REGISTRY[tool_name]
                yield {"type": "tool_start", "name": tool_name, "input": tool_input}

                try:
                    if tool_name == "get_schema":
                        res = registered_tool(graph, graph_name)
                        obs = json.dumps(res, ensure_ascii=False)
                        yield {"type": "tool_output", "name": tool_name, "output": res}
                    
                    elif tool_name == "execute_cypher":
                        query = tool_input.get("query", "")
                        if not query:
                            raise ValueError("No Cypher query provided in tool_input.")
                        
                        if cypher_retries >= 7:
                            obs = "Error: Cypher retry limit (3) exceeded. Please synthesize final answer based on available info."
                            yield {"type": "tool_output", "name": tool_name, "output": obs}
                            steps.append({
                                "thought": thought,
                                "tool": tool_name,
                                "tool_input": tool_input,
                                "observation": obs
                            })
                            continue

                        # Execute registered tool query function
                        res_query = registered_tool(graph, graph_name, query)

                        # Parse result set for entities
                        obs_rows = []
                        for row in res_query.result_set:
                            row_cells = []
                            for col in row:
                                if hasattr(col, "labels") and hasattr(col, "properties"):
                                    node_id = col.properties.get("id") or str(col.id)
                                    label = col.labels[0] if col.labels else "Node"
                                    if node_id not in node_ids:
                                        node_ids.add(node_id)
                                        nodes_list.append({
                                            "id": node_id,
                                            "label": label,
                                            "properties": col.properties
                                        })
                                    row_cells.append(f"Node(id={node_id}, label={label}, props={col.properties})")
                                
                                elif hasattr(col, "relation_type") and hasattr(col, "properties"):
                                    src = str(col.src_node_id)
                                    dest = str(col.dest_node_id)
                                    r_type = col.relation_type
                                    edge_id = col.properties.get("id") or f"{src}-{dest}-{r_type}"
                                    if edge_id not in edge_ids:
                                        edge_ids.add(edge_id)
                                        edges_list.append({
                                            "id": edge_id,
                                            "source": src,
                                            "target": dest,
                                            "type": r_type,
                                            "properties": col.properties
                                        })
                                    row_cells.append(f"Relationship(source={src}, target={dest}, type={r_type}, props={col.properties})")
                                else:
                                    row_cells.append(str(col))
                            obs_rows.append(row_cells)

                        obs = json.dumps(obs_rows, ensure_ascii=False)
                        yield {"type": "tool_output", "name": tool_name, "output": obs_rows}

                except Exception as e:
                    if tool_name == "execute_cypher":
                        cypher_retries += 1
                    obs = f"Error executing tool {tool_name}: {e}"
                    logger.warning("Tool execution error: %s", e)
                    yield {"type": "tool_output", "name": tool_name, "output": obs}

                steps.append({
                    "thought": thought,
                    "tool": tool_name,
                    "tool_input": tool_input,
                    "observation": obs
                })

            elif tool_name == "none" or iteration == max_iterations:
                final_text = final_answer or "I could not find a correct answer from the database."
                memory.add_message("user", question)
                memory.add_message("assistant", final_text)
                
                yield {"type": "final_answer", "content": final_text}

                # complete linking edges
                if node_ids and graph.use_falkordb and graph._falkordb is not None:
                    try:
                        g = graph._falkordb.select_graph(graph_name)
                        edge_query = (
                            "MATCH (a)-[r]->(b) "
                            "WHERE a.id IN $node_ids AND b.id IN $node_ids "
                            "RETURN a.id, b.id, type(r), r"
                        )
                        edge_res = g.query(edge_query, {"node_ids": list(node_ids)})
                        for row in edge_res.result_set:
                            src_id, dest_id, r_type, r = row
                            edge_id = r.properties.get("id") or f"{src_id}-{dest_id}-{r_type}"
                            if edge_id not in edge_ids:
                                edge_ids.add(edge_id)
                                edges_list.append({
                                    "id": edge_id,
                                    "source": src_id,
                                    "target": dest_id,
                                    "type": r_type,
                                    "properties": r.properties,
                                })
                    except Exception as e:
                        logger.debug("Failed to fetch linking edges: %s", e)

                yield {
                    "type": "graph",
                    "content": {
                        "nodes": nodes_list,
                        "edges": edges_list
                    }
                }
                break
