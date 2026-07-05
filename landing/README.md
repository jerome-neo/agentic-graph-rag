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
  answer). Set the backend URL in the header (default `http://localhost:8000`).

## Notes

- Dark-OLED premium aesthetic; node/edge states: electric blue = processing,
  emerald = completed path, amber = awaiting human, rose = rejected.
- `prefers-reduced-motion` is respected (animations collapse to instant).
- The state inspector mirrors the agent's JSON state (`current_node`,
  `route_path`, `memory_retrieved`, `hitl_status`, `tools_called`, latency)
  and flashes values as they change.
