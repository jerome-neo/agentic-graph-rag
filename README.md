# Agentic Graph RAG

An end-to-end **agentic GraphRAG** stack: ingest almost any file into a
[FalkorDB](https://falkordb.com/) knowledge graph, then ask questions in natural
language. A tool-calling agent inspects the live graph schema, plans and executes
read-only Cypher, self-corrects on errors, and streams its full reasoning trace —
grounding every answer in the graph.

<img src="docs/img/graph-rag.png" alt="Architecture Diagram" style="display: block; margin: 0 auto; width: 60%;">

## Highlights

- **Model-agnostic by design** — every LLM call goes through one provider layer
  (`backend/core/llm.py`). Switch between **OpenAI**, **Anthropic (Claude)**,
  **Ollama**, or **any OpenAI-compatible endpoint** (Groq, OpenRouter, Together,
  vLLM, LM Studio…) with two environment variables. No code changes.
- **Modern agent loop** — native tool calling (function calling) with proper
  conversation-state accumulation, plus an automatic structured-JSON fallback for
  local models that don't support tools. Read-only Cypher validation, error
  self-correction, and capped retries.
- **Ingest any data shape** — `csv`, `xlsx`, `json`, `pdf`, `docx`, `pptx`, `md`,
  `html`, `xml`, `epub`, `txt` and more:
  - **Tabular data** becomes a typed entity graph: the LLM (or a cardinality
    heuristic) infers a graph schema — primary entities, categorical nodes, and
    named relationships — from your columns automatically.
  - **Documents** are chunked, and the LLM extracts entities and relationships
    into the graph alongside the document/chunk structure.
- **Professional frontend** — a Streamlit app with live agent traces, an
  interactive graph visualization of retrieved nodes, a schema explorer,
  multi-graph and multi-session management, and drag-and-drop ingestion.
- **Streaming API** — the FastAPI backend streams agent events
  (thoughts, tool calls, Cypher, answers, graph payloads) over SSE.

## Quick start (Docker)

```bash
git clone <this repo> && cd agentic-graph-rag
cp .env.example .env        # pick your LLM provider (see below)
docker compose up --build
```

Then open:

| Service | URL |
|---|---|
| Frontend (GraphRAG Studio) | http://localhost:8501 |
| Backend API (OpenAPI docs) | http://localhost:8000/docs |
| FalkorDB browser | http://localhost:3001 |
| FalkorDB (Redis protocol) | localhost:6380 |

## Choosing a model

Set two or three variables — that's the whole switch:

```bash
# Local via Ollama (default)
LLM_PROVIDER=ollama
LLM_MODEL=llama3.1:8b            # any tool-capable model; others fall back to JSON planning
LLM_BASE_URL=http://localhost:11434

# OpenAI
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o
OPENAI_API_KEY=sk-...

# Anthropic (Claude)
LLM_PROVIDER=anthropic
LLM_MODEL=claude-opus-4-8
ANTHROPIC_API_KEY=sk-ant-...

# Anything OpenAI-compatible (Groq, OpenRouter, Together, vLLM, LM Studio, ...)
LLM_PROVIDER=openai_compatible
LLM_MODEL=llama-3.3-70b-versatile
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=gsk_...
```

Full reference: [docs/configuration.md](docs/configuration.md).

## How it works

1. **Ingestion** (`POST /upload`) parses each file and routes it:
   - *Tabular* (CSV/XLSX/JSON arrays) → schema inference → typed entity graph
     (`(:Employee)-[:IN_DEPARTMENT]->(:Department)`-style structure).
   - *Documents* → `Document` → `Chunk` nodes, plus LLM-extracted entities and
     relationships linked back to the chunks that mention them.
   Details: [docs/ingestion.md](docs/ingestion.md).
2. **Query** (`POST /query`) runs the agent loop: fetch the schema → plan Cypher →
   execute (read-only, validated) → self-correct → answer, streaming every step.
   Details: [docs/agent.md](docs/agent.md).
3. **Visualization** — nodes and edges touched by the agent's queries are
   returned with the answer and rendered as an interactive network in the UI.

## Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Start FalkorDB (or run the full compose stack and stop backend/frontend)
docker compose up -d falkordb
export FALKORDB_URL=redis://localhost:6380/0

uvicorn backend.main:app --reload --port 8000
BACKEND_URL=http://localhost:8000 streamlit run frontend/app.py
```

Run the test suite:

```bash
python -m pytest test/ -v
```

## Project layout

```
backend/
  core/config.py        # environment-driven settings
  core/llm.py           # provider-agnostic LLM layer (OpenAI/Anthropic/Ollama/custom)
  services/agent.py     # tool-calling agent loop (+ JSON fallback) with SSE events
  services/ingestion.py # file parsing and pipeline routing
  services/llm_extractor.py    # entity extraction + table-schema inference
  services/tabular_schema.py   # TableSchema, sanitization, heuristic inference
  services/graph_store.py      # FalkorDB abstraction (in-memory fallback)
  services/memory.py    # conversation/session memory
  main.py               # FastAPI app
frontend/app.py         # GraphRAG Studio (Streamlit)
scripts/                # example: explicit-schema Pokémon ingestion
docs/                   # configuration, agent, and ingestion guides
```

## Documentation

- [Configuration reference](docs/configuration.md) — every environment variable,
  provider matrix, model recommendations.
- [Agent architecture](docs/agent.md) — the tool-calling loop, fallback mode,
  event protocol, and safety rails.
- [Ingestion pipelines](docs/ingestion.md) — supported formats, schema inference,
  and how to define explicit table schemas.
