# Agentic Graph RAG

An end-to-end **agentic GraphRAG** stack: ingest almost any file into a
[FalkorDB](https://falkordb.com/) knowledge graph, then ask questions in natural
language. A tool-calling agent inspects the live graph schema, plans and executes
read-only Cypher, self-corrects on errors, and streams its full reasoning trace —
grounding every answer in the graph.

<img src="docs/img/architecture.png" alt="Architecture: Streamlit Studio and React Agent Console talk HTTP+SSE to the FastAPI backend (agent engine, runtime-switchable LLM layer, ingestion pipelines, summarizing session memory), which runs read-only Cypher against multi-graph FalkorDB and calls one of Ollama / OpenAI / Anthropic / OpenAI-compatible providers." style="display: block; margin: 0 auto; width: 85%;">

<p align="center"><sub>Diagram source: <a href="docs/img/architecture.drawio">docs/img/architecture.drawio</a> — editable in <a href="https://app.diagrams.net">draw.io</a>.</sub></p>

## Highlights

- **Model-agnostic by design** — every LLM call goes through one provider layer
  (`backend/core/llm.py`). Switch between **OpenAI**, **Anthropic (Claude)**,
  **Ollama**, or **any OpenAI-compatible endpoint** (Groq, OpenRouter, Together,
  vLLM, LM Studio…) with two environment variables. No code changes.
- **Switch models at runtime, from the UI** — the sidebar's Model panel lists
  the models installed on your Ollama server and lets you swap provider/model
  (or paste an API key for a hosted provider) while the app is running; the
  agent, ingestion, and memory all pick up the change on their next call.
- **Modern agent loop** — native tool calling (function calling) with proper
  conversation-state accumulation, plus an automatic structured-JSON fallback for
  local models that don't support tools. The live graph schema is injected up
  front, with read-only Cypher validation, error self-correction, and capped retries.
- **Conversation memory that scales** — recent turns are replayed verbatim;
  older turns are folded into a rolling LLM-generated summary so long chats
  keep their context without unbounded prompts.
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

**From the UI:** open the sidebar's **Model** panel — pick any model installed
on your Ollama server from the dropdown, or choose a hosted provider and enter
its API key. Changes apply immediately, no restart.

**From the environment** (sets the startup default) — two or three variables:

```bash
# Local via Ollama (default)
LLM_PROVIDER=ollama
LLM_MODEL=llama3.1:8b            # any tool-capable model; others fall back to JSON planning
# LLM_BASE_URL: leave unset under docker compose (defaults to
# http://host.docker.internal:11434 so the container reaches your host's
# Ollama). Only set it for non-Docker runs or a remote Ollama server.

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

This project uses [uv](https://docs.astral.sh/uv/) for dependency management
(`pyproject.toml` + `uv.lock`).

```bash
# Install uv once (macOS/Linux)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Create .venv and install all locked dependencies (incl. the dev group)
uv sync --group dev

# Activate the environment...
source .venv/bin/activate          # Windows: .venv\Scripts\activate
# ...or skip activation and prefix every command with `uv run` instead.

# Start FalkorDB (or run the full compose stack and stop backend/frontend)
docker compose up -d falkordb
export FALKORDB_URL=redis://localhost:6380/0
export LLM_BASE_URL=http://localhost:11434   # local Ollama (non-Docker run)

# Run the backend and frontend
uv run uvicorn backend.main:app --reload --port 8000
BACKEND_URL=http://localhost:8000 uv run streamlit run frontend/app.py
```

Run the test suite:

```bash
PYTHONPATH=. uv run --group dev pytest test/ -v
```

Prefer plain pip? `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
still works — `requirements.txt` mirrors the project dependencies.

## Project layout

```
backend/
  core/config.py        # environment-driven settings (startup defaults)
  core/llm.py           # provider-agnostic LLM layer (OpenAI/Anthropic/Ollama/custom)
  services/llm_runtime.py      # runtime-switchable provider/model (GET/POST /llm)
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
