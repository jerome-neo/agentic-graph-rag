# GraphRAG — Live Agentic Graph Demo (landing page)

A self-contained React demo that showcases the graph-based agent architecture:
a rich chat interface side-by-side with a **live agent-graph visualizer** and a
real-time **state inspector**.

Stack: Vite · React 18 · Tailwind CSS · lucide-react. Everything lives in one
component: [`src/AgenticGraphDemo.jsx`](src/AgenticGraphDemo.jsx).

## Run it

```bash
cd landing
npm install
npm run dev        # http://localhost:5173
```

## Two modes

- **Simulated** (default, no backend needed) — four pre-baked scenarios play
  high-fidelity step-by-step agent runs; free-typed messages are routed by a
  keyword intent classifier through the same graph:
  1. **Dynamic Routing** — intent switching mid-conversation
     (Support → Technical → Manager Approval)
  2. **Multi-Agent + Tools** — Analytics tool → Coder → Synthesizer report
  3. **Human-in-the-Loop** — a $25k wire hits the Guardrail, pauses on the
     amber *Pending Human Approval* gate, and resumes/aborts on your click
  4. **Long-Term Memory** — a stored preference (`lang_pref=python`) is
     retrieved from the Memory Vector node before code generation
- **Live backend** — flips the same UI onto the real GraphRAG FastAPI backend:
  typed questions stream over SSE from `POST /query`, and the graph animates
  from the actual events (thoughts, `execute_cypher` calls, results, final
  answer). The backend port is auto-detected (`:8000`, then `:8010`) and
  remembered; a status dot shows connectivity.

## Full feature surface (mirrors the Streamlit app)

- **Runtime model switcher** (header chip) — provider grid + model list.
  Live mode reads `GET /llm` (including the models installed on your Ollama
  server) and applies via `POST /llm`; hosted providers take an API key.
- **Ingest tab** — drag in CSV/XLSX/JSON/PDF/DOCX/MD/…, pick the pipeline
  (`auto` / `tabular` / `document`), toggle LLM enrichment, target any graph
  (or create a new one). Live mode calls `POST /upload` and refreshes the
  schema; per-file results are shown inline.
- **Schema tab** — labels with property chips and relationship patterns from
  `GET /graph-schema/detailed`, with refresh.
- **Multi-graph** — graph chips populated from `GET /graphs`; queries run
  against the selected graph.

## Notes

- Ambient background particles and the decrypting wordmark are adapted from
  [React Bits](https://reactbits.dev) (MIT) — vendored in `src/bits/` with the
  `ogl` and `motion` dependencies.

- Dark-OLED premium aesthetic; node/edge states: electric blue = processing,
  emerald = completed path, amber = awaiting human, rose = rejected.
- `prefers-reduced-motion` is respected (animations collapse to instant).
- The state inspector mirrors the agent's JSON state (`current_node`,
  `route_path`, `memory_retrieved`, `hitl_status`, `tools_called`, latency)
  and flashes values as they change.
