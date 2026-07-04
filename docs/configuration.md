# Configuration reference

All configuration is environment-driven and resolved once at startup in
`backend/core/config.py`. Copy `.env.example` to `.env` for local development,
or set variables in `docker-compose.yml` / your deployment environment.

## LLM provider

Every LLM call in the application — agent planning, entity extraction, table
schema inference, conversation summarization, session titling — goes through
the single provider layer in `backend/core/llm.py`. Changing models is
configuration only.

The environment variables below set the **startup default**. The active
provider/model can then be changed **at runtime** — from the frontend's Model
panel or via the API — with no restart (see *Runtime model switching* below).

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | One of `openai`, `anthropic`, `ollama`, `openai_compatible` |
| `LLM_MODEL` | per provider | Model ID (see defaults below) |
| `LLM_API_KEY` | — | Generic API key; provider-specific keys below also work |
| `LLM_BASE_URL` | provider default | Endpoint for `ollama` / `openai_compatible` |
| `LLM_MAX_TOKENS` | `8192` | Max output tokens per call |
| `OPENAI_API_KEY` | — | Used when provider is `openai` / `openai_compatible` |
| `ANTHROPIC_API_KEY` | — | Used when provider is `anthropic` |

Default models per provider: `openai` → `gpt-4o-mini`, `anthropic` →
`claude-opus-4-8`, `ollama` → `llama3.1:8b`.

### Provider notes

**Ollama** — the default for fully local operation. Tool-capable models
(`llama3.1`, `llama3.2`, `qwen2.5`, `mistral-nemo`, …) use native tool calling;
models without tool support (e.g. `gemma3`) automatically fall back to the
agent's structured-JSON planning mode.

> **Docker gotcha:** when running via `docker compose`, leave `LLM_BASE_URL`
> unset — the compose file defaults it to
> `http://host.docker.internal:11434`, which is how the backend container
> reaches Ollama on your machine. Setting `localhost` in `.env` points the
> container at *itself* and every agent call fails with a connection error.

**Anthropic** — uses the official `anthropic` SDK. `claude-opus-4-8` is the
recommended default; `claude-sonnet-5` is a lower-cost alternative and
`claude-haiku-4-5` works well for extraction-heavy ingestion workloads.

**OpenAI-compatible** — any endpoint speaking the Chat Completions dialect:
Groq, OpenRouter, Together, Fireworks, vLLM, LM Studio, LiteLLM proxies.
`LLM_BASE_URL` is required (include the `/v1` suffix if the service expects it).

### Runtime model switching

`backend/services/llm_runtime.py` holds the *active* configuration, seeded
from the environment at startup and mutable through the API:

| Endpoint | Purpose |
|---|---|
| `GET /llm` | Active provider/model/base URL (`has_api_key`, never the key itself), the supported providers, and the models installed on the reachable Ollama server |
| `POST /llm` | Switch provider/model. Body: `{"provider", "model", "api_key"?, "base_url"?}` — omit `api_key`/`base_url` to keep the current values when staying on the same provider; switching providers drops stale credentials. Invalid configs are rejected with `400` and never clobber a working one. |

Example — switch to a local Gemma, then to Claude:

```bash
curl -X POST localhost:8000/llm -H 'Content-Type: application/json' \
  -d '{"provider": "ollama", "model": "gemma3:4b"}'

curl -X POST localhost:8000/llm -H 'Content-Type: application/json' \
  -d '{"provider": "anthropic", "model": "claude-opus-4-8", "api_key": "sk-ant-..."}'
```

The agent, ingestion extractor, memory summarizer, and session titling all
resolve their client through the runtime, so a switch applies to every
subsequent call. The frontend's sidebar Model panel is a thin UI over these
two endpoints.

### Legacy variables

Older deployments used `USE_LOCAL_LLM`, `LLM_URL`, and `OPEN_AI_KEY`. These are
still honoured: `USE_LOCAL_LLM=true` resolves to the `ollama` provider,
`USE_LOCAL_LLM=false` (or a set `OPENAI_API_KEY`/`OPEN_AI_KEY`) to `openai`,
and `LLM_URL` is read as `LLM_BASE_URL`. Prefer the new names.

## Ingestion

| Variable | Default | Description |
|---|---|---|
| `LLM_EXTRACTION` | `true` | Use the LLM for document entity extraction and tabular schema inference. When off (or the model is unreachable), ingestion falls back to heuristics and structural graphs. |
| `UPLOADS_DIR` | `/app/data/uploads` | Scratch space for uploaded files |

## Services

| Variable | Default | Description |
|---|---|---|
| `FALKORDB_URL` | `redis://falkordb:6379/0` | FalkorDB connection URL |
| `USE_FALKORDB` | `true` | When false (or unreachable), an in-memory graph store is used |
| `BACKEND_HOST` / `BACKEND_PORT` | `0.0.0.0` / `8000` | API bind address |
| `BACKEND_CORS_ORIGINS` | `*` | Comma-separated CORS origins |
| `APP_NAME` | `graph-rag` | Service name reported by `/health` |
| `BACKEND_URL` | `http://graph-rag-backend:8000` | Frontend → backend URL (frontend only) |

## API surface

| Endpoint | Purpose |
|---|---|
| `GET /health` | Service and datastore status |
| `GET /config` | Active provider/model and supported upload extensions (no secrets) |
| `GET /llm` / `POST /llm` | Inspect / switch the active LLM at runtime (see above) |
| `POST /upload?graph_name=&ingest_mode=&llm_extraction=` | Ingest files (`ingest_mode`: `auto` \| `tabular` \| `document`) |
| `POST /query?graph_name=` | Ask the agent; streams SSE events |
| `GET /graphs` / `DELETE /graphs/{name}` | List graphs / clear a graph |
| `GET /graph-schema` / `GET /graph-schema/detailed` | Summary / rich schema |
| `GET /sessions`, `GET /sessions/{id}/messages`, `POST /sessions/{id}/autolabel`, `DELETE /sessions/{id}` | Conversation management |

Interactive OpenAPI docs are served at `http://localhost:8000/docs`.
