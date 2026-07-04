# Agent architecture

`backend/services/agent.py` implements the query agent that turns natural
language into grounded answers over the graph.

## The loop

The agent follows current best practice for tool-using agents: a **native
tool-calling loop with accumulated conversation state**, rather than re-stuffing
a transcript into a single prompt each turn.

```
user question
   │
   ▼
┌─────────────────────────────────────────────┐
│  LLM turn (system prompt + history + tools) │◄─┐
└─────────────────────────────────────────────┘  │
   │ tool_calls?                                 │
   ├── yes ─► execute tools ─► append            │
   │          assistant(tool_calls) +            │
   │          user(tool_results) ────────────────┘
   └── no  ─► final answer (+ graph payload)
```

Per iteration the model receives the full, provider-neutral message history —
prior user/assistant turns from session memory, its own earlier tool calls, and
their results — and either calls a tool or produces the final answer.

## Tools

| Tool | Description |
|---|---|
| `get_schema` | Node labels with property keys, plus `(from)-[type]->(to)` relationship patterns, sampled from the live graph |
| `execute_cypher` | Runs a **validated, read-only** Cypher query and returns rows. Nodes/edges in the results are captured for the frontend visualization |

Safety rails:

- `validate_cypher` rejects anything that isn't a `MATCH … RETURN` read
  (no `CREATE`/`MERGE`/`DELETE`/`SET`/`CALL`/`LOAD CSV`).
- Failed Cypher attempts are counted; after 5 failures the agent is instructed
  to stop querying and answer from what it has.
- The loop is capped at 15 iterations; tool observations are truncated at 8 KB
  to keep context bounded.

## Provider abstraction

The agent talks to `backend/core/llm.py`, never to a vendor SDK directly. The
neutral types (`ChatMessage`, `ToolSpec`, `ToolCall`, `ToolResult`) are mapped:

- **OpenAI-compatible** (OpenAI, Ollama, Groq, vLLM, …): tools become
  `function` definitions; tool results become `role: "tool"` messages.
- **Anthropic**: tools map to the Messages API `tools` parameter; tool results
  become `tool_result` content blocks.

## JSON planning fallback

Small local models often lack tool-calling support. When the provider rejects
the tools payload, the agent transparently switches to a structured-JSON
planning loop: the model returns
`{"thought", "tool", "tool_input", "final_answer"}` objects each turn, and the
same tools, validation, retry caps, and streaming events apply. Behaviour and
output are identical from the frontend's perspective.

## Event protocol (SSE)

`POST /query` streams `data: {json}\n\n` events:

| `type` | Payload |
|---|---|
| `thought` | The model's reasoning before a tool call |
| `tool_start` | `name`, `input` (Cypher queries are rendered in the UI) |
| `tool_output` | `name`, `output` (rows or error text) |
| `final_answer` | The grounded answer |
| `graph` | `{nodes, edges}` — everything the agent touched, plus linking edges between retrieved nodes |
| `error` | Fatal error description |

## Memory

`MemoryManager` keeps per-session conversation history (in-memory), which is
replayed as real user/assistant turns on each query, giving the agent
multi-turn context. Sessions can be auto-titled via `POST /sessions/{id}/autolabel`.
