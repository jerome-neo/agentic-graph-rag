/**
 * GraphRAG — Agent Console (landing demo)
 *
 * Left: chat with scripted scenarios + free input.
 * Right: live agent-graph visualizer, schema explorer, and data ingestion.
 *
 * Simulated mode needs no backend. Live mode talks to the real GraphRAG
 * FastAPI backend: SSE agent runs (POST /query), runtime model switching
 * (GET/POST /llm — includes the models installed on your Ollama server),
 * multi-graph management (GET /graphs), schema (GET /graph-schema/detailed),
 * and file ingestion (POST /upload). The backend port is auto-detected.
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import Particles from './bits/Particles.jsx';
import DecryptedText from './bits/DecryptedText.jsx';
import {
  Activity,
  BarChart3,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Cpu,
  Database,
  FileText,
  GitBranch,
  KeyRound,
  Layers,
  LifeBuoy,
  Pause,
  Play,
  Radio,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  SquareTerminal,
  Table2,
  Upload,
  User,
  UserCheck,
  Workflow,
  X,
  Zap,
} from 'lucide-react';

// ---------------------------------------------------------------------------
// Palette + topology
// ---------------------------------------------------------------------------

const C = {
  wire: '#38BDF8',
  ok: '#34D399',
  gate: '#FBBF24',
  abort: '#FB7185',
  idle: '#33333C',
  signal: '#BEF264',
};

const BACKEND_CANDIDATES = ['http://localhost:8000', 'http://localhost:8010'];

const NODES = {
  user: { x: 62, y: 240, label: 'User', Icon: User },
  router: { x: 190, y: 240, label: 'Router', Icon: GitBranch },
  support: { x: 340, y: 56, label: 'Support', Icon: LifeBuoy },
  technical: { x: 340, y: 148, label: 'Technical', Icon: Code2 },
  analytics: { x: 340, y: 240, label: 'Analytics Tool', Icon: BarChart3 },
  coder: { x: 340, y: 332, label: 'Coder', Icon: SquareTerminal },
  guardrail: { x: 340, y: 424, label: 'Guardrail', Icon: ShieldAlert },
  memory: { x: 190, y: 400, label: 'Memory Vector', Icon: Database },
  approval: { x: 490, y: 424, label: 'Human Approval', Icon: UserCheck },
  synthesizer: { x: 512, y: 190, label: 'Synthesizer', Icon: Sparkles },
};

const EDGES = [
  ['user', 'router'],
  ['router', 'support'],
  ['router', 'technical'],
  ['router', 'analytics'],
  ['router', 'coder'],
  ['router', 'guardrail'],
  ['router', 'memory'],
  ['analytics', 'coder'],
  ['guardrail', 'approval'],
  ['approval', 'synthesizer'],
  ['support', 'synthesizer'],
  ['technical', 'synthesizer'],
  ['coder', 'synthesizer'],
  ['synthesizer', 'user'],
];

const edgeId = (a, b) => `${a}->${b}`;

function edgePath(a, b) {
  const A = NODES[a];
  const B = NODES[b];
  if (a === 'synthesizer' && b === 'user') {
    return `M ${A.x} ${A.y - 18} C ${A.x - 40} 10, ${B.x + 40} 10, ${B.x} ${B.y - 18}`;
  }
  const mx = (A.x + B.x) / 2;
  return `M ${A.x} ${A.y} C ${mx} ${A.y}, ${mx} ${B.y}, ${B.x} ${B.y}`;
}

// ---------------------------------------------------------------------------
// Scenario scripts
// ---------------------------------------------------------------------------

const INITIAL_STATE = {
  current_node: 'idle',
  intent: null,
  route_path: [],
  memory_retrieved: null,
  hitl_status: 'none',
  tools_called: 0,
  latency_ms: 0,
};

const SCENARIOS = [
  {
    id: 'routing',
    title: 'Dynamic Routing',
    subtitle: 'Intent switching mid-conversation',
    Icon: Workflow,
    accent: C.wire,
    steps: [
      { t: 200, chat: { role: 'user', text: 'How much does the Pro plan cost?' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'pricing' }, chat: { role: 'trace', text: 'intent → pricing · confidence 0.94' } },
      { t: 700, node: 'support', edge: 'router->support', state: { current_node: 'SupportNode', route_path: ['Router', 'Support'] } },
      { t: 900, done: ['support'], chat: { role: 'bot', agent: 'support', text: 'The **Pro plan** is **$49/mo** — unlimited graphs, 10M nodes, SSO, and priority support. Annual billing saves 20%.' } },
      { t: 1100, chat: { role: 'user', text: 'Actually — why does `POST /query` return SSE instead of JSON?' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'technical_api' }, chat: { role: 'trace', text: 'intent switch detected · pricing ➜ technical_api' } },
      { t: 700, node: 'technical', edge: 'router->technical', state: { current_node: 'TechnicalNode', route_path: ['Router', 'Support', 'Router', 'Technical'] } },
      { t: 900, done: ['technical'], chat: { role: 'bot', agent: 'technical', text: 'The agent **streams its reasoning** — thoughts, Cypher, tool results — as they happen:\n```\ndata: {"type": "thought", ...}\ndata: {"type": "tool_start", ...}\ndata: {"type": "final_answer", ...}\n```\nSSE lets the UI render each step live instead of waiting for the full loop.' } },
      { t: 1100, chat: { role: 'user', text: 'Nice. Can I get 30% off if I sign annually?' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'discount_request' }, chat: { role: 'trace', text: 'discount > 20% exceeds agent authority · escalating' } },
      { t: 700, node: 'approval', edge: 'router->guardrail', state: { current_node: 'ManagerApprovalNode', route_path: ['Router', 'Technical', 'Router', 'ManagerApproval'], hitl_status: 'escalated' } },
      { t: 900, done: ['approval'], node: 'synthesizer', edge: 'approval->synthesizer', state: { current_node: 'SynthesizerNode' } },
      { t: 700, done: ['synthesizer'], edge: 'synthesizer->user', state: { current_node: 'idle', hitl_status: 'resolved' }, chat: { role: 'bot', agent: 'approval', text: "I've escalated this to a sales manager — 30% exceeds my authority. Meanwhile I *can* lock in **25% off annual** right now if you'd like." } },
    ],
  },
  {
    id: 'multiagent',
    title: 'Multi-Agent + Tools',
    subtitle: 'Analytics → Coder → Synthesizer',
    Icon: Cpu,
    accent: C.ok,
    steps: [
      { t: 200, chat: { role: 'user', text: 'Analyze my website traffic and generate a report.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'analytics_report' }, chat: { role: 'trace', text: 'plan: AnalyticsTool → Coder → Synthesizer' } },
      { t: 700, node: 'analytics', edge: 'router->analytics', state: { current_node: 'AnalyticsToolNode', route_path: ['Router', 'AnalyticsTool'], tools_called: 1 }, chat: { role: 'tool', text: 'analytics.query({ range: "30d", metrics: ["visits", "bounce", "conv"] })' } },
      { t: 1000, chat: { role: 'trace', text: '→ 42,318 visits · bounce 31.2% · conversions 3.8% · top page /docs/agent' } },
      { t: 600, done: ['analytics'], node: 'coder', edge: 'analytics->coder', state: { current_node: 'CoderNode', route_path: ['Router', 'AnalyticsTool', 'Coder'], tools_called: 2 }, chat: { role: 'tool', text: 'coder.render_chart(data, kind="trend")' } },
      { t: 1000, done: ['coder'], node: 'synthesizer', edge: 'coder->synthesizer', state: { current_node: 'SynthesizerNode', route_path: ['Router', 'AnalyticsTool', 'Coder', 'Synthesizer'] } },
      { t: 900, done: ['synthesizer'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'synthesizer', text: '**Traffic report — last 30 days**\n- Visits: **42,318** (+18% MoM)\n- Bounce rate: **31.2%** (−4.1 pts)\n- Conversion: **3.8%**\n- Top page: `/docs/agent`\n\n```python\nfig = trend_chart(visits, window="30d")\nfig.annotate(peak="Jun 21", cause="HN post")\n```\nTraffic spike on Jun 21 traces to a Hacker News post — worth a follow-up article.' } },
    ],
  },
  {
    id: 'hitl',
    title: 'Human-in-the-Loop',
    subtitle: 'Guardrails pause risky actions',
    Icon: ShieldAlert,
    accent: C.gate,
    steps: [
      { t: 200, chat: { role: 'user', text: 'Wire $25,000 to vendor ACME-2291 for the Q3 invoice.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'wire_funds' }, chat: { role: 'trace', text: 'high-value action detected · routing through Guardrail' } },
      { t: 700, node: 'guardrail', edge: 'router->guardrail', state: { current_node: 'GuardrailNode', route_path: ['Router', 'Guardrail'] } },
      { t: 800, node: 'approval', edge: 'guardrail->approval', done: ['guardrail'], state: { current_node: 'HumanApprovalNode', hitl_status: 'pending' }, chat: { role: 'trace', text: 'execution paused — wire transfer requires human sign-off' }, hitl: { title: 'Wire transfer $25,000 → ACME-2291', detail: 'Policy: transfers over $10k require human approval' } },
      { t: 400, state: { hitl_status: 'approved' }, chat: { role: 'trace', text: 'approved by human operator · resuming graph execution' } },
      { t: 600, done: ['approval'], node: 'synthesizer', edge: 'approval->synthesizer', state: { current_node: 'SynthesizerNode', route_path: ['Router', 'Guardrail', 'HumanApproval', 'Synthesizer'] } },
      { t: 800, done: ['synthesizer'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'approval', text: '**Wire executed.** $25,000 → ACME-2291 (ref `TXN-88412`). Confirmation emailed to finance@ — the transaction is on the audit log with your approval attached.' } },
    ],
    rejectSteps: [
      { t: 300, state: { hitl_status: 'rejected', current_node: 'idle' }, blocked: ['approval'], chat: { role: 'trace', text: 'rejected by human operator · execution aborted, no side effects' } },
      { t: 500, chat: { role: 'bot', agent: 'guardrail', text: '**Transfer aborted.** Nothing was executed — the graph halted at the approval gate and rolled back cleanly. The request is logged for review.' } },
    ],
  },
  {
    id: 'memory',
    title: 'Long-Term Memory',
    subtitle: 'Preferences persist across turns',
    Icon: Database,
    accent: '#A78BFA',
    steps: [
      { t: 200, chat: { role: 'user', text: 'Remember: my preferred language is Python.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'memory_write' } },
      { t: 600, node: 'memory', edge: 'router->memory', state: { current_node: 'MemoryVectorNode', route_path: ['Router', 'MemoryVector'] }, chat: { role: 'tool', text: 'memory.upsert({ key: "lang_pref", value: "python" })' } },
      { t: 800, done: ['memory'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'memory', text: "Got it — **Python** it is. I'll default every code sample to Python from now on." } },
      { t: 1200, chat: { role: 'user', text: 'Show me how to stream a query from your API.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'code_sample' }, chat: { role: 'trace', text: 'checking memory before generation…' } },
      { t: 600, node: 'memory', edge: 'router->memory', state: { current_node: 'MemoryVectorNode', memory_retrieved: ['lang_pref = python'] }, chat: { role: 'tool', text: 'memory.search("user preferences") → lang_pref=python (score 0.97)' } },
      { t: 700, done: ['memory'], node: 'coder', edge: 'router->coder', state: { current_node: 'CoderNode', route_path: ['Router', 'MemoryVector', 'Coder'] } },
      { t: 900, done: ['coder'], node: 'synthesizer', edge: 'coder->synthesizer', state: { current_node: 'SynthesizerNode' } },
      { t: 800, done: ['synthesizer'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'coder', text: 'Since you prefer **Python**:\n```python\nimport requests, json\n\nwith requests.post(\n    "http://localhost:8000/query",\n    json={"question": "Which employees are in Research?"},\n    stream=True,\n) as r:\n    for line in r.iter_lines():\n        if line.startswith(b"data: "):\n            print(json.loads(line[6:]))\n```' } },
    ],
  },
];

function classifyIntent(text) {
  const t = text.toLowerCase();
  if (/(delete|drop|wire|transfer|refund|shutdown|purge)/.test(t)) return 'hitl';
  if (/(remember|prefer|my name|call me)/.test(t)) return 'memory';
  if (/(analy|report|traffic|metric|chart|dashboard)/.test(t)) return 'multiagent';
  if (/(api|code|error|bug|cypher|schema|endpoint|sse)/.test(t)) return 'technical';
  if (/(price|pricing|cost|plan|discount|billing)/.test(t)) return 'support';
  return 'rag';
}

const FREEFORM_FLOWS = {
  support: {
    path: [
      { node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'pricing' } },
      { node: 'support', edge: 'router->support', state: { current_node: 'SupportNode', route_path: ['Router', 'Support'] } },
    ],
    agent: 'support',
    reply: (q) => `Happy to help with that! Our **Pro plan** runs $49/mo with unlimited graphs. For anything specific about *"${q.slice(0, 60)}"* — the pricing page has a full matrix, or I can loop in sales.`,
  },
  technical: {
    path: [
      { node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'technical_api' } },
      { node: 'technical', edge: 'router->technical', state: { current_node: 'TechnicalNode', route_path: ['Router', 'Technical'] } },
    ],
    agent: 'technical',
    reply: () => 'Good question. The agent validates every Cypher query as **read-only** before execution, and streams each step over SSE:\n```\ndata: {"type": "tool_start", "name": "execute_cypher", ...}\n```\nCheck `docs/agent.md` for the full event protocol.',
  },
  multiagent: {
    path: [
      { node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'analytics_report' } },
      { node: 'analytics', edge: 'router->analytics', state: { current_node: 'AnalyticsToolNode', tools_called: 1 } },
      { node: 'coder', edge: 'analytics->coder', state: { current_node: 'CoderNode', route_path: ['Router', 'AnalyticsTool', 'Coder'] } },
      { node: 'synthesizer', edge: 'coder->synthesizer', state: { current_node: 'SynthesizerNode' } },
    ],
    agent: 'synthesizer',
    reply: () => 'Pulled the numbers and rendered the trend:\n- Sessions **+12%** week-over-week\n- p95 query latency **340ms**\n\nWant the full breakdown as a shareable report?',
  },
  memory: {
    path: [
      { node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'memory_write' } },
      { node: 'memory', edge: 'router->memory', state: { current_node: 'MemoryVectorNode', memory_retrieved: ['stored just now'] } },
    ],
    agent: 'memory',
    reply: () => "Stored in long-term memory — I'll use this in every future turn of this session.",
  },
  hitl: null,
  rag: {
    path: [
      { node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'graph_query' } },
      { node: 'analytics', edge: 'router->analytics', state: { current_node: 'GraphQueryNode', tools_called: 1 } },
      { node: 'synthesizer', edge: 'analytics->coder', state: { current_node: 'SynthesizerNode', route_path: ['Router', 'GraphQuery', 'Synthesizer'] } },
    ],
    agent: 'synthesizer',
    reply: () => 'In **Live mode** this question would run the real agent loop — schema inspection, validated Cypher, self-correction — against your FalkorDB graph. Flip the toggle in the header to see it live, or hit one of the scenarios to watch the choreography.',
  },
};

const SIM_MODEL_CATALOG = {
  ollama: ['gemma3:4b', 'llama3.1:8b', 'qwen2.5:7b', 'deepseek-r1:14b'],
  openai: ['gpt-4o', 'gpt-4o-mini'],
  anthropic: ['claude-opus-4-8', 'claude-sonnet-5', 'claude-haiku-4-5'],
  openai_compatible: [],
};

const PROVIDER_LABEL = {
  ollama: 'Ollama (local)',
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  openai_compatible: 'OpenAI-compatible',
};

const SIM_SCHEMA = {
  nodes: {
    Team: ['id', 'name', 'employee_id', 'department', 'source_file'],
    Department: ['id', 'name'],
    Document: ['id', 'title', 'source_file', 'content_type'],
    Chunk: ['id', 'text', 'position'],
  },
  relationships: [
    { from: 'Team', type: 'HAS_DEPARTMENT', to: 'Department' },
    { from: 'Document', type: 'CONTAINS', to: 'Chunk' },
    { from: 'Chunk', type: 'MENTIONS', to: 'Team' },
  ],
};

const SUPPORTED_EXT = '.csv,.xlsx,.json,.pdf,.docx,.pptx,.md,.html,.xml,.txt,.epub';

// ---------------------------------------------------------------------------
// Markdown (bold / inline code / code blocks / bullets)
// ---------------------------------------------------------------------------

function renderInline(text, keyBase) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={`${keyBase}-${i}`} className="font-semibold text-zinc-50">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={`${keyBase}-${i}`} className="rounded-[4px] bg-black/50 px-1.5 py-0.5 font-mono text-[12px] text-lime-300">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={`${keyBase}-${i}`}>{part}</React.Fragment>;
  });
}

function Markdown({ text, dark }) {
  const blocks = text.split(/```(?:\w+)?\n?/);
  return (
    <div className="space-y-2">
      {blocks.map((block, bi) => {
        if (bi % 2 === 1) {
          return (
            <pre key={bi} className="scroll-slim overflow-x-auto rounded-md border border-black/30 bg-black/70 p-3 font-mono text-[12px] leading-relaxed text-emerald-300">
              {block.replace(/\n$/, '')}
            </pre>
          );
        }
        const lines = block.split('\n').filter((l) => l.trim() !== '');
        if (!lines.length) return null;
        return (
          <div key={bi} className="space-y-1.5">
            {lines.map((line, li) =>
              line.trim().startsWith('- ') ? (
                <div key={li} className="flex gap-2 pl-1">
                  <span className={`mt-[8px] h-[3px] w-[3px] shrink-0 ${dark ? 'bg-zinc-700' : 'bg-zinc-500'}`} />
                  <p className="text-[13.5px] leading-relaxed">{renderInline(line.trim().slice(2), `${bi}-${li}`)}</p>
                </div>
              ) : (
                <p key={li} className="text-[13.5px] leading-relaxed">
                  {renderInline(line, `${bi}-${li}`)}
                </p>
              ),
            )}
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Chrome primitives
// ---------------------------------------------------------------------------

function CornerTicks() {
  const tick = 'pointer-events-none absolute h-2.5 w-2.5 border-lime-300/40';
  return (
    <>
      <span aria-hidden className={`${tick} left-0 top-0 border-l border-t`} />
      <span aria-hidden className={`${tick} right-0 top-0 border-r border-t`} />
      <span aria-hidden className={`${tick} bottom-0 left-0 border-b border-l`} />
      <span aria-hidden className={`${tick} bottom-0 right-0 border-b border-r`} />
    </>
  );
}

function SectionLabel({ children }) {
  return (
    <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-zinc-500">{children}</span>
  );
}

function PanelHeader({ children, right }) {
  return (
    <div className="flex items-center gap-2 border-b border-white/[0.06] px-4 py-2.5">
      {children}
      {right && <div className="ml-auto">{right}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Agent badges
// ---------------------------------------------------------------------------

const AGENT_META = {
  router: { label: 'Router', Icon: GitBranch, cls: 'text-sky-300 border-sky-400/25' },
  support: { label: 'Support Agent', Icon: LifeBuoy, cls: 'text-sky-300 border-sky-400/25' },
  technical: { label: 'Tech Agent', Icon: Code2, cls: 'text-cyan-300 border-cyan-400/25' },
  synthesizer: { label: 'Synthesizer', Icon: Sparkles, cls: 'text-emerald-300 border-emerald-400/25' },
  coder: { label: 'Coder Agent', Icon: SquareTerminal, cls: 'text-violet-300 border-violet-400/25' },
  memory: { label: 'Memory', Icon: Database, cls: 'text-violet-300 border-violet-400/25' },
  guardrail: { label: 'Guardrail', Icon: ShieldAlert, cls: 'text-rose-300 border-rose-400/25' },
  approval: { label: 'Manager Approval', Icon: UserCheck, cls: 'text-amber-300 border-amber-400/25' },
  live: { label: 'GraphRAG Agent', Icon: Bot, cls: 'text-lime-300 border-lime-300/25' },
};

function AgentBadge({ agent }) {
  const meta = AGENT_META[agent] || AGENT_META.live;
  const { Icon } = meta;
  return (
    <span className={`inline-flex items-center gap-1.5 border bg-black/30 px-2 py-[3px] font-mono text-[10px] font-medium uppercase tracking-wider ${meta.cls}`}>
      <Icon size={10} strokeWidth={2.2} aria-hidden />
      {meta.label}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Graph visualizer — with glow depth
// ---------------------------------------------------------------------------

function nodeVisual(status, hitlPending, id) {
  if (id === 'approval' && hitlPending) {
    return { ring: C.gate, fill: 'url(#fill-gate)', text: '#FCD34D', pulse: true, glow: 'url(#glow-gate)' };
  }
  switch (status) {
    case 'active':
      return { ring: C.wire, fill: 'url(#fill-wire)', text: '#7DD3FC', pulse: true, glow: 'url(#glow-wire)' };
    case 'done':
      return { ring: C.ok, fill: 'url(#fill-ok)', text: '#6EE7B7', pulse: false, glow: 'url(#glow-ok)' };
    case 'blocked':
      return { ring: C.abort, fill: 'url(#fill-abort)', text: '#FDA4AF', pulse: false, glow: 'url(#glow-abort)' };
    default:
      return { ring: '#3F3F49', fill: 'url(#fill-idle)', text: '#8B8B96', pulse: false, glow: null };
  }
}

function GraphVisualizer({ nodeStatus, edgeStatus, hitlPending }) {
  return (
    <svg
      viewBox="0 0 640 480"
      className="h-full w-full"
      role="img"
      aria-label="Agent graph: nodes light up as the agent routes through Router, specialist agents, guardrails, memory, and the synthesizer"
    >
      <defs>
        {[['wire', C.wire], ['ok', C.ok], ['gate', C.gate], ['abort', C.abort]].map(([k, color]) => (
          <filter key={k} id={`glow-${k}`} x="-80%" y="-80%" width="260%" height="260%">
            <feDropShadow dx="0" dy="0" stdDeviation="7" floodColor={color} floodOpacity="0.55" />
          </filter>
        ))}
        <radialGradient id="fill-idle" cx="50%" cy="35%" r="80%">
          <stop offset="0%" stopColor="#20202A" />
          <stop offset="100%" stopColor="#121218" />
        </radialGradient>
        <radialGradient id="fill-wire" cx="50%" cy="35%" r="80%">
          <stop offset="0%" stopColor="rgba(56,189,248,0.32)" />
          <stop offset="100%" stopColor="rgba(56,189,248,0.06)" />
        </radialGradient>
        <radialGradient id="fill-ok" cx="50%" cy="35%" r="80%">
          <stop offset="0%" stopColor="rgba(52,211,153,0.28)" />
          <stop offset="100%" stopColor="rgba(52,211,153,0.05)" />
        </radialGradient>
        <radialGradient id="fill-gate" cx="50%" cy="35%" r="80%">
          <stop offset="0%" stopColor="rgba(251,191,36,0.30)" />
          <stop offset="100%" stopColor="rgba(251,191,36,0.06)" />
        </radialGradient>
        <radialGradient id="fill-abort" cx="50%" cy="35%" r="80%">
          <stop offset="0%" stopColor="rgba(251,113,133,0.30)" />
          <stop offset="100%" stopColor="rgba(251,113,133,0.06)" />
        </radialGradient>
      </defs>

      {EDGES.map(([a, b]) => {
        const id = edgeId(a, b);
        const status = edgeStatus[id] || 'idle';
        const color = status === 'flowing' ? C.wire : status === 'traversed' ? C.ok : C.idle;
        return (
          <path key={id} d={edgePath(a, b)} fill="none" stroke={color} strokeWidth={status === 'idle' ? 1.1 : 2}
            strokeDasharray={status === 'flowing' ? '7 7' : 'none'}
            className={status === 'flowing' ? 'animate-dash-flow' : ''}
            filter={status === 'flowing' ? 'url(#glow-wire)' : status === 'traversed' ? undefined : undefined}
            style={{ transition: 'stroke 300ms ease' }} opacity={status === 'idle' ? 0.5 : 1} />
        );
      })}

      {Object.entries(NODES).map(([id, node]) => {
        const status = nodeStatus[id] || 'idle';
        const v = nodeVisual(status, hitlPending, id);
        const { Icon } = node;
        return (
          <g key={id} transform={`translate(${node.x}, ${node.y})`}>
            {v.pulse && (
              <circle r="19" fill="none" stroke={v.ring} strokeWidth="2" className="animate-pulse-ring" style={{ transformOrigin: 'center', transformBox: 'fill-box' }} />
            )}
            <circle r="19" fill={v.fill} stroke={v.ring} strokeWidth={status === 'idle' ? 1.2 : 2}
              filter={v.glow || undefined}
              style={{ transition: 'stroke 250ms ease' }} />
            <g transform="translate(-9,-9)">
              <Icon size={18} color={v.text} strokeWidth={1.9} aria-hidden />
            </g>
            {status === 'done' && (
              <g transform="translate(10,-20)">
                <circle r="7" fill="#04211a" stroke={C.ok} strokeWidth="1.4" />
                <g transform="translate(-5,-5)">
                  <CheckCircle2 size={10} color={C.ok} strokeWidth={2.4} aria-hidden />
                </g>
              </g>
            )}
            {id === 'approval' && hitlPending && (
              <g transform="translate(-52,40)">
                <rect width="104" height="17" rx="2" fill="rgba(251,191,36,0.13)" stroke="rgba(251,191,36,0.45)" strokeWidth="1" />
                <text x="52" y="12" textAnchor="middle" fontSize="9" fontWeight="600" fill="#FCD34D" style={{ fontFamily: '"JetBrains Mono", monospace', letterSpacing: '0.08em' }}>
                  PENDING APPROVAL
                </text>
              </g>
            )}
            <text y="34" textAnchor="middle" fontSize="10.5" fontWeight={status === 'active' ? 650 : 500}
              fill={status === 'idle' ? '#71717E' : v.text}
              style={{ fontFamily: '"Space Grotesk", sans-serif', transition: 'fill 250ms ease' }}>
              {node.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

// ---------------------------------------------------------------------------
// State inspector
// ---------------------------------------------------------------------------

function StateInspector({ state }) {
  const prev = useRef(state);
  const flashKeys = useRef({});
  Object.keys(state).forEach((k) => {
    if (JSON.stringify(prev.current[k]) !== JSON.stringify(state[k])) {
      flashKeys.current[k] = (flashKeys.current[k] || 0) + 1;
    }
  });
  prev.current = state;

  const renderValue = (v) => {
    if (v === null) return <span className="text-zinc-600">null</span>;
    if (Array.isArray(v)) {
      return (
        <span className="text-sky-300">
          [{v.map((x, i) => (
            <React.Fragment key={i}>
              {i > 0 && <span className="text-zinc-600">, </span>}
              <span className="text-emerald-300">"{x}"</span>
            </React.Fragment>
          ))}]
        </span>
      );
    }
    if (typeof v === 'number') return <span className="text-amber-300">{v}</span>;
    const tone = v === 'pending' ? 'text-amber-300' : v === 'rejected' ? 'text-rose-300' : 'text-emerald-300';
    return <span className={tone}>"{v}"</span>;
  };

  return (
    <div className="scroll-slim overflow-auto rounded-md border border-black/40 bg-black/60 p-3 font-mono text-[12px] leading-[1.7] shadow-[inset_0_2px_12px_rgba(0,0,0,0.6)]">
      <span className="text-zinc-600">{'{'}</span>
      {Object.entries(state).map(([k, v], i, arr) => (
        <div key={`${k}-${flashKeys.current[k] || 0}`} className={`px-2 ${flashKeys.current[k] ? 'animate-value-flash' : ''}`}>
          <span className="text-violet-300">"{k}"</span>
          <span className="text-zinc-600">: </span>
          {renderValue(v)}
          {i < arr.length - 1 && <span className="text-zinc-600">,</span>}
        </div>
      ))}
      <span className="text-zinc-600">{'}'}</span>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Chat pieces
// ---------------------------------------------------------------------------

function TypingIndicator() {
  return (
    <div className="flex items-center gap-1 px-1 py-1" aria-label="Agent is thinking">
      {[0, 1, 2].map((i) => (
        <span key={i} className="h-1.5 w-1.5 rounded-full bg-zinc-400"
          style={{ animation: `fade-up 0.9s ease-in-out ${i * 0.18}s infinite alternate` }} />
      ))}
    </div>
  );
}

function ChatMessage({ msg, onApprove, onReject }) {
  if (msg.role === 'trace') {
    return (
      <div className="animate-fade-up flex items-center gap-2 pl-10 pr-4">
        <Activity size={11} className="shrink-0 text-zinc-600" aria-hidden />
        <p className="font-mono text-[11px] text-zinc-500">{msg.text}</p>
      </div>
    );
  }
  if (msg.role === 'tool') {
    return (
      <div className="animate-fade-up pl-10 pr-4">
        <div className="surface-2 inline-flex max-w-full items-center gap-2 border-l-2 !border-l-lime-300/60 px-3 py-1.5">
          <Zap size={11} className="shrink-0 text-lime-300" aria-hidden />
          <code className="scroll-slim overflow-x-auto whitespace-nowrap font-mono text-[11.5px] text-zinc-300">{msg.text}</code>
        </div>
      </div>
    );
  }
  if (msg.role === 'hitl') {
    const resolved = msg.resolution;
    return (
      <div className="animate-fade-up pl-10 pr-4">
        <div className={`relative border p-3.5 shadow-[0_12px_32px_-12px_rgba(0,0,0,0.8)] ${resolved === 'rejected' ? 'border-rose-400/30 bg-rose-500/5' : resolved === 'approved' ? 'border-emerald-400/30 bg-emerald-500/5' : 'border-amber-400/40 bg-gradient-to-b from-amber-400/15 to-amber-400/5'}`}>
          <div className="flex flex-wrap items-center gap-2">
            <ShieldAlert size={15} className={resolved === 'rejected' ? 'text-rose-400' : resolved === 'approved' ? 'text-emerald-400' : 'text-amber-400'} aria-hidden />
            <p className="font-display text-[13px] font-semibold text-zinc-50">{msg.title}</p>
            {!resolved ? (
              <span className="ml-auto inline-flex items-center gap-1 border border-amber-400/40 bg-amber-400/10 px-2 py-0.5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.1em] text-amber-300">
                <Pause size={9} aria-hidden /> Pending human approval
              </span>
            ) : (
              <span className={`ml-auto font-mono text-[10px] font-semibold uppercase tracking-[0.1em] ${resolved === 'approved' ? 'text-emerald-400' : 'text-rose-400'}`}>
                {resolved}
              </span>
            )}
          </div>
          <p className="mt-1 text-[12px] text-zinc-400">{msg.detail}</p>
          {!resolved && (
            <div className="mt-3 flex gap-2">
              <button onClick={onApprove} className="btn-signal inline-flex cursor-pointer items-center gap-1.5 px-3.5 py-2 font-display text-[12.5px] font-semibold focus:outline-none focus:ring-2 focus:ring-lime-300 focus:ring-offset-2 focus:ring-offset-black">
                <Play size={12} aria-hidden /> Approve & resume
              </button>
              <button onClick={onReject} className="inline-flex cursor-pointer items-center gap-1.5 border border-rose-400/50 bg-rose-500/10 px-3.5 py-2 font-display text-[12.5px] font-semibold text-rose-300 transition-colors duration-200 hover:bg-rose-500/20 focus:outline-none focus:ring-2 focus:ring-rose-400 focus:ring-offset-2 focus:ring-offset-black">
                <X size={12} aria-hidden /> Reject
              </button>
            </div>
          )}
        </div>
      </div>
    );
  }

  const isUser = msg.role === 'user';
  return (
    <div className={`animate-fade-up flex gap-2.5 ${isUser ? 'flex-row-reverse' : ''}`}>
      <div className={`flex h-7 w-7 shrink-0 items-center justify-center ${isUser ? 'bubble-user' : 'surface-2 text-lime-300'}`}>
        {isUser ? <User size={14} aria-hidden /> : <Bot size={14} aria-hidden />}
      </div>
      <div className={`max-w-[82%] ${isUser ? 'items-end' : ''}`}>
        {!isUser && msg.agent && (
          <div className="mb-1">
            <AgentBadge agent={msg.agent} />
          </div>
        )}
        <div className={isUser ? 'bubble-user px-3.5 py-2.5 font-medium' : 'surface-2 px-3.5 py-2.5 text-zinc-300'}>
          {msg.typing ? <TypingIndicator /> : <Markdown text={msg.text} dark={isUser} />}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Model switcher — solid popover, custom option list (no native <select>)
// ---------------------------------------------------------------------------

function ModelSwitcher({ live, backendUrl, model, setModel, onSwitched }) {
  const [open, setOpen] = useState(false);
  const [provider, setProvider] = useState(model.provider);
  const [name, setName] = useState(model.model);
  const [apiKey, setApiKey] = useState('');
  const [liveModels, setLiveModels] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    setProvider(model.provider);
    setName(model.model);
    setApiKey('');
    setError(null);
    if (live) {
      fetch(`${backendUrl.replace(/\/$/, '')}/llm`)
        .then((r) => r.json())
        .then((d) => {
          setLiveModels(d.ollama_models || []);
          setProvider(d.provider);
          setName(d.model);
        })
        .catch(() => setError('Could not reach the backend /llm endpoint'));
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const catalog = live && provider === 'ollama' ? liveModels : SIM_MODEL_CATALOG[provider] || [];
  const needsKey = provider !== 'ollama';

  const apply = async () => {
    setError(null);
    if (!name.trim()) {
      setError('Model name is required');
      return;
    }
    if (live) {
      setBusy(true);
      try {
        const res = await fetch(`${backendUrl.replace(/\/$/, '')}/llm`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ provider, model: name.trim(), api_key: apiKey.trim() || null }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        setModel({ provider: data.provider, model: data.model });
        onSwitched(`model switched → ${data.provider}/${data.model} · applied to the running backend, next query uses it`);
        setOpen(false);
      } catch (e) {
        setError(String(e.message || e));
      } finally {
        setBusy(false);
      }
    } else {
      setModel({ provider, model: name.trim() });
      onSwitched(`model switched → ${provider}/${name.trim()} · simulated (Live mode calls POST /llm on the real backend)`);
      setOpen(false);
    }
  };

  return (
    <div className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog"
        className="surface-2 inline-flex cursor-pointer items-center gap-2 px-2.5 py-1.5 font-mono text-[11px] text-zinc-200 transition-colors duration-200 hover:border-zinc-500 focus:outline-none focus:ring-2 focus:ring-lime-300/60">
        <Cpu size={12} className="text-lime-300" aria-hidden />
        <span className="max-w-[150px] truncate">
          {model.provider}<span className="text-zinc-500">/</span>{model.model}
        </span>
        <ChevronDown size={11} className={`text-zinc-500 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} aria-hidden />
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-30 bg-black/45" onClick={() => setOpen(false)} aria-hidden />
          <div role="dialog" aria-label="Switch model" className="popover-surface absolute right-0 top-[calc(100%+8px)] z-40 w-[310px] p-4">
            <CornerTicks />
            <div className="mb-3 flex items-center justify-between">
              <SectionLabel>Runtime model</SectionLabel>
              <span className={`font-mono text-[9.5px] uppercase tracking-[0.1em] ${live ? 'text-emerald-400' : 'text-zinc-500'}`}>
                {live ? 'live · POST /llm' : 'simulated'}
              </span>
            </div>

            <p className="mb-1 text-[11px] font-medium text-zinc-300">Provider</p>
            <div role="radiogroup" aria-label="Provider" className="mb-3 grid grid-cols-2 gap-1.5">
              {Object.keys(PROVIDER_LABEL).map((p) => (
                <button key={p} role="radio" aria-checked={provider === p}
                  onClick={() => { setProvider(p); setName(p === provider ? name : (live && p === 'ollama' ? liveModels[0] : (SIM_MODEL_CATALOG[p] || [])[0]) || ''); }}
                  className={`cursor-pointer border px-2 py-1.5 text-left text-[11px] font-medium transition-colors duration-150 focus:outline-none focus:ring-2 focus:ring-lime-300/60 ${provider === p ? 'chip-active text-lime-200' : 'border-white/10 bg-white/[0.03] text-zinc-300 hover:bg-white/[0.07]'}`}>
                  {PROVIDER_LABEL[p]}
                </button>
              ))}
            </div>

            <p className="mb-1 text-[11px] font-medium text-zinc-300">Model</p>
            {catalog.length > 0 ? (
              <div role="listbox" aria-label="Model" className="scroll-slim mb-1 max-h-36 overflow-y-auto border border-white/10 bg-black/40">
                {catalog.map((m) => (
                  <button key={m} role="option" aria-selected={name === m} onClick={() => setName(m)}
                    className={`flex w-full cursor-pointer items-center justify-between px-2.5 py-1.5 text-left font-mono text-[12px] transition-colors duration-100 focus:outline-none focus:ring-1 focus:ring-inset focus:ring-lime-300/60 ${name === m ? 'bg-lime-300/15 text-lime-200' : 'text-zinc-200 hover:bg-white/[0.06]'}`}>
                    {m}
                    {name === m && <Check size={12} className="text-lime-300" aria-hidden />}
                  </button>
                ))}
              </div>
            ) : (
              <input value={name} onChange={(e) => setName(e.target.value)} spellCheck={false} aria-label="Model"
                placeholder={provider === 'openai_compatible' ? 'e.g. llama-3.3-70b-versatile' : 'model id'}
                className="mb-1 w-full border border-white/10 bg-black/40 px-2.5 py-2 font-mono text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:border-lime-300/60 focus:outline-none" />
            )}
            {live && provider === 'ollama' && (
              <p className="mb-3 font-mono text-[10px] text-zinc-500">
                {liveModels.length ? `${liveModels.length} models installed on your Ollama server` : 'listing models from backend…'}
              </p>
            )}
            {(!live || provider !== 'ollama') && <div className="mb-2" />}

            {needsKey && (
              <>
                <p className="mb-1 flex items-center gap-1 text-[11px] font-medium text-zinc-300">
                  <KeyRound size={10} aria-hidden /> API key
                </p>
                <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} aria-label="API key"
                  placeholder={live ? 'leave blank to keep current key' : 'not needed in simulated mode'}
                  className="mb-3 w-full border border-white/10 bg-black/40 px-2.5 py-2 font-mono text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:border-lime-300/60 focus:outline-none" />
              </>
            )}

            {error && (
              <p role="alert" className="mb-2 border border-rose-400/30 bg-rose-500/10 px-2 py-1.5 text-[11px] text-rose-300">{error}</p>
            )}

            <button onClick={apply} disabled={busy}
              className="btn-signal w-full cursor-pointer py-2 font-display text-[12.5px] font-semibold focus:outline-none focus:ring-2 focus:ring-lime-300 focus:ring-offset-2 focus:ring-offset-black disabled:cursor-wait">
              {busy ? 'Applying…' : 'Apply model'}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Schema explorer
// ---------------------------------------------------------------------------

function SchemaView({ schema, loading, onRefresh, live }) {
  if (loading) {
    return <p className="p-4 font-mono text-[11px] text-zinc-500">loading schema…</p>;
  }
  if (!schema || !Object.keys(schema.nodes || {}).length) {
    return (
      <div className="p-4">
        <p className="text-[12.5px] text-zinc-400">No schema yet — the graph is empty. Ingest a file in the <strong className="text-zinc-200">Ingest</strong> tab to build one.</p>
      </div>
    );
  }
  return (
    <div className="scroll-slim max-h-[420px] space-y-3 overflow-y-auto p-3">
      <div className="flex items-center justify-between px-1">
        <SectionLabel>{live ? 'live schema' : 'sample schema'}</SectionLabel>
        {live && (
          <button onClick={onRefresh} className="inline-flex cursor-pointer items-center gap-1 font-mono text-[10px] uppercase tracking-wider text-zinc-500 transition-colors hover:text-lime-300 focus:outline-none focus:ring-1 focus:ring-lime-300/60">
            <RefreshCw size={10} aria-hidden /> refresh
          </button>
        )}
      </div>
      {Object.entries(schema.nodes).map(([label, props]) => (
        <div key={label} className="surface-2 p-3">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-2 w-2 rounded-full bg-lime-300 shadow-[0_0_8px_rgba(190,242,100,0.8)]" aria-hidden />
            <span className="font-display text-[13px] font-semibold text-zinc-100">:{label}</span>
            <span className="ml-auto font-mono text-[10px] text-zinc-500">{props.length} props</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1">
            {props.map((p) => (
              <span key={p} className="border border-white/10 bg-black/40 px-1.5 py-0.5 font-mono text-[10.5px] text-zinc-400">{p}</span>
            ))}
          </div>
        </div>
      ))}
      <div className="surface-2 p-3">
        <p className="mb-2 font-display text-[12px] font-semibold text-zinc-100">Relationships</p>
        <div className="space-y-1.5">
          {(schema.relationships || []).map((r, i) => (
            <p key={i} className="font-mono text-[11px] text-zinc-400">
              <span className="text-sky-300">(:{r.from})</span>
              <span className="text-zinc-600">-[</span>
              <span className="text-lime-300">:{r.type}</span>
              <span className="text-zinc-600">]-&gt;</span>
              <span className="text-sky-300">(:{r.to})</span>
            </p>
          ))}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Ingest panel
// ---------------------------------------------------------------------------

function IngestPanel({ live, backendUrl, graphs, activeGraph, setActiveGraph, onIngested, pushTrace }) {
  const [files, setFiles] = useState([]);
  const [mode, setMode] = useState('auto');
  const [enrich, setEnrich] = useState(true);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState(null);
  const [newGraph, setNewGraph] = useState('');
  const fileRef = useRef(null);

  const ingest = async () => {
    if (!files.length) return;
    setBusy(true);
    setResults(null);
    if (!live) {
      await new Promise((r) => setTimeout(r, 1200));
      setResults(files.map((f) => ({
        filename: f.name,
        status: 'ok',
        detail: /\.(csv|xlsx|json)$/i.test(f.name)
          ? 'Mapped rows to typed entity nodes with categorical links (simulated)'
          : 'Chunked document with LLM entity extraction (simulated)',
      })));
      pushTrace(`ingested ${files.length} file(s) into ${activeGraph} · simulated — Live mode calls POST /upload`);
      setBusy(false);
      return;
    }
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append('files', f, f.name));
      const qs = new URLSearchParams({ graph_name: activeGraph, ingest_mode: mode, llm_extraction: String(enrich) });
      const res = await fetch(`${backendUrl.replace(/\/$/, '')}/upload?${qs}`, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setResults(data.items || []);
      pushTrace(`ingested into ${activeGraph} · ${data.total_nodes} nodes, ${data.total_edges} edges created`);
      onIngested();
    } catch (e) {
      setResults([{ filename: 'upload', status: 'error', detail: String(e.message || e) }]);
    } finally {
      setBusy(false);
      setFiles([]);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  return (
    <div className="scroll-slim max-h-[440px] space-y-3 overflow-y-auto p-3">
      {/* Graph selection */}
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-zinc-300">Target graph</p>
        <div className="flex flex-wrap gap-1.5">
          {graphs.map((g) => (
            <button key={g} onClick={() => setActiveGraph(g)} aria-pressed={activeGraph === g}
              className={`cursor-pointer border px-2.5 py-1 font-mono text-[11px] transition-colors duration-150 focus:outline-none focus:ring-2 focus:ring-lime-300/60 ${activeGraph === g ? 'chip-active text-lime-200' : 'border-white/10 bg-white/[0.03] text-zinc-400 hover:text-zinc-200'}`}>
              {g}
            </button>
          ))}
          <div className="flex items-center gap-1">
            <input value={newGraph} onChange={(e) => setNewGraph(e.target.value)} placeholder="new_graph" aria-label="New graph name" spellCheck={false}
              className="w-24 border border-white/10 bg-black/40 px-2 py-1 font-mono text-[11px] text-zinc-200 placeholder:text-zinc-600 focus:border-lime-300/60 focus:outline-none" />
            <button aria-label="Create graph" disabled={!newGraph.trim()}
              onClick={() => { setActiveGraph(newGraph.trim()); setNewGraph(''); }}
              className="cursor-pointer border border-white/10 bg-white/[0.03] px-2 py-1 font-mono text-[11px] text-zinc-300 hover:text-lime-300 focus:outline-none focus:ring-2 focus:ring-lime-300/60 disabled:cursor-not-allowed disabled:opacity-40">
              +
            </button>
          </div>
        </div>
      </div>

      {/* File drop */}
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-zinc-300">Files</p>
        <label className="surface-2 flex cursor-pointer flex-col items-center gap-1.5 border-dashed !border-white/15 px-4 py-5 text-center transition-colors duration-200 hover:!border-lime-300/40 focus-within:ring-2 focus-within:ring-lime-300/60">
          <Upload size={16} className="text-lime-300" aria-hidden />
          <span className="text-[12px] text-zinc-300">
            {files.length ? `${files.length} file(s) selected` : 'Choose files — tabular becomes a typed graph, documents get chunked + extracted'}
          </span>
          <span className="font-mono text-[9.5px] uppercase tracking-wider text-zinc-600">csv · xlsx · json · pdf · docx · md · html · txt…</span>
          <input ref={fileRef} type="file" multiple accept={SUPPORTED_EXT} className="sr-only"
            onChange={(e) => setFiles([...(e.target.files || [])])} />
        </label>
        {files.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {files.map((f) => (
              <span key={f.name} className="inline-flex items-center gap-1 border border-white/10 bg-black/40 px-1.5 py-0.5 font-mono text-[10.5px] text-zinc-300">
                {/\.(csv|xlsx|json)$/i.test(f.name) ? <Table2 size={9} className="text-sky-300" aria-hidden /> : <FileText size={9} className="text-violet-300" aria-hidden />}
                {f.name}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Pipeline + enrichment */}
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <p className="mb-1.5 text-[11px] font-medium text-zinc-300">Pipeline</p>
          <div className="flex border border-white/10 bg-black/40 p-0.5" role="radiogroup" aria-label="Ingest pipeline">
            {['auto', 'tabular', 'document'].map((m) => (
              <button key={m} role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                className={`cursor-pointer px-2.5 py-1 font-mono text-[10.5px] uppercase tracking-wider transition-colors duration-150 focus:outline-none focus:ring-1 focus:ring-lime-300/60 ${mode === m ? 'bg-lime-300/15 text-lime-200' : 'text-zinc-500 hover:text-zinc-300'}`}>
                {m}
              </button>
            ))}
          </div>
        </div>
        <label className="flex cursor-pointer items-center gap-2 pb-1">
          <input type="checkbox" checked={enrich} onChange={(e) => setEnrich(e.target.checked)}
            className="h-3.5 w-3.5 cursor-pointer accent-lime-300" />
          <span className="text-[11.5px] text-zinc-300">LLM enrichment</span>
        </label>
        <button onClick={ingest} disabled={!files.length || busy}
          className="btn-signal ml-auto cursor-pointer px-4 py-2 font-display text-[12px] font-semibold focus:outline-none focus:ring-2 focus:ring-lime-300 focus:ring-offset-2 focus:ring-offset-black disabled:cursor-not-allowed">
          {busy ? 'Ingesting…' : 'Ingest'}
        </button>
      </div>

      {/* Results */}
      {results && (
        <div className="space-y-1.5">
          {results.map((r, i) => (
            <div key={i} className={`flex items-start gap-2 border px-2.5 py-1.5 text-[11.5px] ${r.status === 'ok' ? 'border-emerald-400/25 bg-emerald-500/5 text-zinc-300' : 'border-rose-400/25 bg-rose-500/5 text-rose-300'}`}>
              {r.status === 'ok' ? <Check size={12} className="mt-0.5 shrink-0 text-emerald-400" aria-hidden /> : <X size={12} className="mt-0.5 shrink-0 text-rose-400" aria-hidden />}
              <span><strong className="font-medium text-zinc-100">{r.filename}</strong> — {r.detail}</span>
            </div>
          ))}
        </div>
      )}
      {!live && (
        <p className="font-mono text-[10px] text-zinc-600">simulated mode — flip to Live backend to ingest into FalkorDB for real</p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export default function AgenticGraphDemo() {
  const [messages, setMessages] = useState([
    { id: 0, role: 'bot', agent: 'router', text: "Welcome! I'm a **graph-routed agent**. Pick a scenario below to watch the graph execute step-by-step, or type anything — risky requests hit the guardrail, technical ones route to the tech agent." },
  ]);
  const [nodeStatus, setNodeStatus] = useState({});
  const [edgeStatus, setEdgeStatus] = useState({});
  const [agentState, setAgentState] = useState(INITIAL_STATE);
  const [running, setRunning] = useState(null);
  const [hitlPending, setHitlPending] = useState(false);
  const [input, setInput] = useState('');
  const [live, setLive] = useState(false);
  const [backendUrl, setBackendUrl] = useState(() => localStorage.getItem('graphrag-backend') || BACKEND_CANDIDATES[0]);
  const [liveOk, setLiveOk] = useState(null);
  const [model, setModel] = useState({ provider: 'ollama', model: 'gemma3:4b' });
  const [tab, setTab] = useState('graph');
  const [graphs, setGraphs] = useState(['demo_graph']);
  const [activeGraph, setActiveGraph] = useState('demo_graph');
  const [schema, setSchema] = useState(SIM_SCHEMA);
  const [schemaLoading, setSchemaLoading] = useState(false);

  const runToken = useRef(0);
  const hitlResolver = useRef(null);
  const msgId = useRef(1);
  const scrollRef = useRef(null);
  const startedAt = useRef(0);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, hitlPending]);

  const base = backendUrl.replace(/\/$/, '');

  const probe = useCallback(async (url) => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1800);
    try {
      const r = await fetch(`${url}/health`, { signal: controller.signal });
      const h = await r.json();
      return h.status === 'ok';
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }, []);

  const loadLiveData = useCallback(async (url) => {
    try {
      const [llmRes, graphsRes] = await Promise.all([
        fetch(`${url}/llm`).then((r) => r.json()),
        fetch(`${url}/graphs`).then((r) => r.json()),
      ]);
      setModel({ provider: llmRes.provider, model: llmRes.model });
      const list = Array.isArray(graphsRes) && graphsRes.length ? graphsRes : ['graph_rag'];
      setGraphs(list);
      setActiveGraph((g) => (list.includes(g) ? g : list[0]));
    } catch {
      /* backend vanished between probe and load; the status dot reflects it */
    }
  }, []);

  // Live-mode connection: try the configured URL, then fall back through
  // known candidates (compose default :8000, common override :8010).
  useEffect(() => {
    if (!live) return;
    let cancelled = false;
    setLiveOk(null);
    (async () => {
      const candidates = [base, ...BACKEND_CANDIDATES.filter((c) => c !== base)];
      for (const url of candidates) {
        if (cancelled) return;
        if (await probe(url)) {
          if (cancelled) return;
          setLiveOk(true);
          if (url !== base) setBackendUrl(url);
          localStorage.setItem('graphrag-backend', url);
          loadLiveData(url);
          return;
        }
      }
      if (!cancelled) setLiveOk(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [live, base, probe, loadLiveData]);

  const refreshSchema = useCallback(async () => {
    if (!live || liveOk === false) return;
    setSchemaLoading(true);
    try {
      const data = await fetch(`${base}/graph-schema/detailed?graph_name=${encodeURIComponent(activeGraph)}`).then((r) => r.json());
      setSchema(data);
    } catch {
      setSchema({ nodes: {}, relationships: [] });
    } finally {
      setSchemaLoading(false);
    }
  }, [live, liveOk, base, activeGraph]);

  useEffect(() => {
    if (live && liveOk) refreshSchema();
    if (!live) setSchema(SIM_SCHEMA);
  }, [live, liveOk, activeGraph]); // eslint-disable-line react-hooks/exhaustive-deps

  const pushMsg = useCallback((msg) => {
    const id = msgId.current++;
    setMessages((m) => [...m, { id, ...msg }]);
    return id;
  }, []);

  const patchMsg = useCallback((id, patch) => {
    setMessages((m) => m.map((x) => (x.id === id ? { ...x, ...patch } : x)));
  }, []);

  const resetGraph = useCallback(() => {
    setNodeStatus({});
    setEdgeStatus({});
    setAgentState({ ...INITIAL_STATE });
    setHitlPending(false);
  }, []);

  const sleep = (ms) => new Promise((res) => setTimeout(res, ms));

  const applyStep = useCallback((step, token) => {
    if (token !== runToken.current) return null;
    if (step.node) {
      setNodeStatus((s) => {
        const next = { ...s };
        Object.keys(next).forEach((k) => {
          if (next[k] === 'active') next[k] = 'done';
        });
        next[step.node] = 'active';
        return next;
      });
    }
    if (step.done) {
      setNodeStatus((s) => {
        const next = { ...s };
        step.done.forEach((n) => (next[n] = 'done'));
        return next;
      });
    }
    if (step.blocked) {
      setNodeStatus((s) => {
        const next = { ...s };
        step.blocked.forEach((n) => (next[n] = 'blocked'));
        return next;
      });
    }
    if (step.edge) {
      setEdgeStatus((s) => {
        const next = {};
        Object.entries(s).forEach(([k, v]) => (next[k] = v === 'flowing' ? 'traversed' : v));
        next[step.edge] = 'flowing';
        return next;
      });
    }
    if (step.state) {
      setAgentState((s) => ({ ...s, ...step.state, latency_ms: Date.now() - startedAt.current }));
    }
    let hitlId = null;
    if (step.chat) hitlId = pushMsg(step.chat);
    if (step.hitl) hitlId = pushMsg({ role: 'hitl', ...step.hitl });
    return hitlId;
  }, [pushMsg]);

  const playSteps = useCallback(async (steps, token, rejectSteps) => {
    for (const step of steps) {
      if (token !== runToken.current) return;
      await sleep(step.t);
      if (token !== runToken.current) return;
      const hitlMsgId = applyStep(step, token);
      if (step.hitl) {
        setHitlPending(true);
        setAgentState((s) => ({ ...s, hitl_status: 'pending' }));
        const decision = await new Promise((resolve) => {
          hitlResolver.current = resolve;
        });
        if (token !== runToken.current) return;
        setHitlPending(false);
        patchMsg(hitlMsgId, { resolution: decision });
        if (decision === 'rejected') {
          for (const rs of rejectSteps || []) {
            await sleep(rs.t);
            applyStep(rs, token);
          }
          return;
        }
      }
    }
  }, [applyStep, patchMsg]);

  const settleGraph = useCallback(() => {
    setEdgeStatus((s) => {
      const next = {};
      Object.entries(s).forEach(([k, v]) => (next[k] = v === 'flowing' ? 'traversed' : v));
      return next;
    });
    setNodeStatus((s) => {
      const next = { ...s };
      Object.keys(next).forEach((k) => {
        if (next[k] === 'active') next[k] = 'done';
      });
      return next;
    });
  }, []);

  const runScenario = useCallback(async (scenario) => {
    runToken.current += 1;
    const token = runToken.current;
    hitlResolver.current?.('rejected');
    resetGraph();
    setTab('graph');
    setRunning(scenario.id);
    startedAt.current = Date.now();
    await playSteps(scenario.steps, token, scenario.rejectSteps);
    if (token === runToken.current) {
      setRunning(null);
      settleGraph();
    }
  }, [playSteps, resetGraph, settleGraph]);

  const runFreeform = useCallback(async (text) => {
    runToken.current += 1;
    const token = runToken.current;
    resetGraph();
    setTab('graph');
    setRunning('freeform');
    startedAt.current = Date.now();
    pushMsg({ role: 'user', text });

    const intent = classifyIntent(text);
    if (intent === 'hitl') {
      const scenario = SCENARIOS.find((s) => s.id === 'hitl');
      const steps = scenario.steps.slice(1).map((s, i) => (i === 0 ? { ...s, chat: { role: 'trace', text: 'destructive/high-value action detected · Guardrail' } } : s));
      await playSteps(steps, token, scenario.rejectSteps);
    } else {
      const flow = FREEFORM_FLOWS[intent];
      const typingId = pushMsg({ role: 'bot', typing: true, agent: flow.agent });
      for (const hop of flow.path) {
        await sleep(550);
        if (token !== runToken.current) return;
        applyStep(hop, token);
      }
      await sleep(700);
      if (token !== runToken.current) return;
      patchMsg(typingId, { typing: false, text: flow.reply(text) });
      applyStep({ edge: 'synthesizer->user', state: { current_node: 'idle' } }, token);
    }
    if (token === runToken.current) {
      setRunning(null);
      settleGraph();
    }
  }, [applyStep, patchMsg, playSteps, pushMsg, resetGraph, settleGraph]);

  const runLive = useCallback(async (text) => {
    runToken.current += 1;
    const token = runToken.current;
    resetGraph();
    setTab('graph');
    setRunning('live');
    startedAt.current = Date.now();
    pushMsg({ role: 'user', text });
    applyStep({ node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'live_query' } }, token);
    const typingId = pushMsg({ role: 'bot', typing: true, agent: 'live' });

    let tools = 0;
    try {
      const res = await fetch(`${base}/query?graph_name=${encodeURIComponent(activeGraph)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, session_id: 'landing-demo' }),
      });
      if (!res.ok || !res.body) throw new Error(`backend returned ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let answered = false;

      while (true) {
        const { done, value } = await reader.read();
        if (done || token !== runToken.current) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() || '';
        for (const raw of events) {
          const line = raw.trim();
          if (!line.startsWith('data: ')) continue;
          let ev;
          try {
            ev = JSON.parse(line.slice(6));
          } catch {
            continue;
          }
          if (token !== runToken.current) break;
          if (ev.type === 'thought') {
            applyStep({ node: 'router', state: { current_node: 'RouterNode' }, chat: { role: 'trace', text: ev.content.slice(0, 180) } }, token);
          } else if (ev.type === 'tool_start') {
            tools += 1;
            const isCypher = ev.name === 'execute_cypher';
            applyStep({
              node: isCypher ? 'analytics' : 'memory',
              edge: isCypher ? 'router->analytics' : 'router->memory',
              state: { current_node: isCypher ? 'CypherToolNode' : 'SchemaNode', tools_called: tools },
              chat: { role: 'tool', text: isCypher ? ev.input?.query || 'execute_cypher' : 'get_schema()' },
            }, token);
          } else if (ev.type === 'tool_output') {
            const out = typeof ev.output === 'string' ? ev.output : JSON.stringify(ev.output);
            applyStep({ chat: { role: 'trace', text: `→ ${out.slice(0, 160)}${out.length > 160 ? '…' : ''}` } }, token);
          } else if (ev.type === 'final_answer') {
            answered = true;
            applyStep({ node: 'synthesizer', edge: 'coder->synthesizer', done: ['analytics', 'memory'], state: { current_node: 'SynthesizerNode' } }, token);
            patchMsg(typingId, { typing: false, text: ev.content });
          } else if (ev.type === 'graph') {
            applyStep({
              done: ['synthesizer'], edge: 'synthesizer->user',
              state: { current_node: 'idle', route_path: ['Router', 'CypherTool', 'Synthesizer'], memory_retrieved: [`${ev.content?.nodes?.length ?? 0} nodes`, `${ev.content?.edges?.length ?? 0} edges`] },
            }, token);
          } else if (ev.type === 'error') {
            answered = true;
            patchMsg(typingId, { typing: false, agent: 'guardrail', text: `**Backend error:** ${ev.content}` });
          }
        }
      }
      if (!answered && token === runToken.current) {
        patchMsg(typingId, { typing: false, text: '_Stream ended without a final answer._' });
      }
    } catch (err) {
      if (token === runToken.current) {
        patchMsg(typingId, { typing: false, agent: 'guardrail', text: `**Could not reach the backend** at \`${backendUrl}\` — ${String(err.message || err)}. Start it with \`docker compose up\` or switch back to Simulated mode.` });
      }
    }
    if (token === runToken.current) {
      setRunning(null);
      settleGraph();
    }
  }, [applyStep, base, activeGraph, backendUrl, patchMsg, pushMsg, resetGraph, settleGraph]);

  const handleSend = (e) => {
    e?.preventDefault();
    const text = input.trim();
    if (!text || hitlPending) return;
    setInput('');
    if (live) runLive(text);
    else runFreeform(text);
  };

  const resolveHitl = (decision) => {
    hitlResolver.current?.(decision);
    hitlResolver.current = null;
  };

  const statusWord = hitlPending ? 'AWAITING HUMAN' : running ? 'EXECUTING' : 'READY';
  const statusColor = hitlPending ? 'text-amber-400' : running ? 'text-sky-400' : 'text-emerald-400';

  const TABS = [
    { id: 'graph', label: 'Graph', Icon: Workflow },
    { id: 'schema', label: 'Schema', Icon: Layers },
    { id: 'ingest', label: 'Ingest', Icon: Upload },
  ];

  return (
    <div className="relative flex min-h-dvh flex-col bg-[#0A0A0C] font-sans text-zinc-300 antialiased">
      <div className="ambient" aria-hidden />
      <div className="pointer-events-none fixed inset-0 z-0 opacity-60" aria-hidden>
        <Particles
          particleColors={['#BEF264', '#38BDF8', '#71717A']}
          particleCount={140}
          particleSpread={11}
          speed={0.06}
          particleBaseSize={70}
          moveParticlesOnHover={false}
          alphaParticles
          disableRotation
        />
      </div>

      {/* ---- Command bar ---- */}
      <header className="sticky top-0 z-20 border-b border-white/[0.06] bg-[#0A0A0C]/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1500px] items-center gap-3 px-4 lg:px-6">
          <div className="flex items-baseline gap-2">
            <span className="font-display text-[16px] font-bold tracking-tight text-zinc-50 [text-shadow:0_0_24px_rgba(190,242,100,0.25)]">
              <DecryptedText text="GRAPH//RAG" animateOn="view" sequential speed={45}
                className="text-zinc-50" encryptedClassName="text-lime-300/70" parentClassName="inline" />
            </span>
            <span className="hidden font-mono text-[10px] uppercase tracking-[0.2em] text-zinc-500 sm:inline">agent console</span>
          </div>

          <div className="ml-auto flex items-center gap-2.5">
            {live && (
              <div className="hidden items-center gap-2 md:flex">
                <label htmlFor="backend-url" className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">backend</label>
                <input id="backend-url" value={backendUrl} onChange={(e) => setBackendUrl(e.target.value)} spellCheck={false}
                  className="w-44 border border-white/10 bg-black/40 px-2.5 py-1.5 font-mono text-[11px] text-zinc-300 focus:border-lime-300/60 focus:outline-none" />
                <span className={`inline-flex h-1.5 w-1.5 rounded-full ${liveOk === null ? 'bg-zinc-500' : liveOk ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]' : 'bg-rose-500 shadow-[0_0_8px_rgba(251,113,133,0.9)]'}`}
                  role="status" aria-label={liveOk ? 'Backend connected' : liveOk === false ? 'Backend unreachable' : 'Checking backend'} />
              </div>
            )}

            <ModelSwitcher live={live} backendUrl={backendUrl} model={model} setModel={setModel}
              onSwitched={(note) => pushMsg({ role: 'trace', text: note })} />

            <div className="surface-2 flex p-0.5" role="group" aria-label="Demo mode">
              <button onClick={() => setLive(false)}
                className={`cursor-pointer px-3 py-1.5 font-display text-[11.5px] font-semibold transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-lime-300/60 ${!live ? 'bg-white/10 text-zinc-50' : 'text-zinc-500 hover:text-zinc-300'}`}>
                Simulated
              </button>
              <button onClick={() => setLive(true)}
                className={`inline-flex cursor-pointer items-center gap-1.5 px-3 py-1.5 font-display text-[11.5px] font-semibold transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-lime-300/60 ${live ? 'btn-signal' : 'text-zinc-500 hover:text-zinc-300'}`}>
                <Radio size={11} aria-hidden /> Live backend
              </button>
            </div>
          </div>
        </div>
      </header>

      {/* ---- Main ---- */}
      <main className="relative z-10 mx-auto grid w-full max-w-[1500px] flex-1 gap-4 p-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,4fr)] lg:p-6">
        {/* Chat column */}
        <section className="surface relative flex min-h-[540px] flex-col" aria-label="Chat with the agent">
          <CornerTicks />
          <div className="border-b border-white/[0.06] p-3">
            <div className="mb-2 flex items-center gap-1.5 px-1">
              <Play size={9} className="text-lime-300" aria-hidden />
              <SectionLabel>Demo scenarios</SectionLabel>
            </div>
            <div className="grid grid-cols-2 gap-2 xl:grid-cols-4">
              {SCENARIOS.map((sc) => {
                const active = running === sc.id;
                return (
                  <button key={sc.id} onClick={() => runScenario(sc)} disabled={!!running && !active}
                    className={`surface-2 group cursor-pointer p-2.5 text-left transition-all duration-200 hover:-translate-y-0.5 focus:outline-none focus:ring-2 focus:ring-lime-300/60 disabled:cursor-not-allowed disabled:opacity-40 ${active ? 'chip-active' : ''}`}>
                    <div className="flex items-center gap-2">
                      <span className="flex h-5 w-5 items-center justify-center rounded-sm" style={{ background: `${sc.accent}1f`, boxShadow: `0 0 12px ${sc.accent}40` }}>
                        <sc.Icon size={12} style={{ color: sc.accent }} aria-hidden />
                      </span>
                      <span className="font-display text-[12px] font-semibold text-zinc-100">{sc.title}</span>
                      {active && <span className="ml-auto h-1.5 w-1.5 animate-blink rounded-full bg-lime-300" aria-label="running" />}
                    </div>
                    <p className="mt-1 line-clamp-1 text-[10.5px] text-zinc-500">{sc.subtitle}</p>
                  </button>
                );
              })}
            </div>
          </div>

          <div ref={scrollRef} className="scroll-slim flex-1 space-y-3.5 overflow-y-auto p-4" style={{ maxHeight: 'calc(100dvh - 360px)', minHeight: 320 }}>
            {messages.map((msg) => (
              <ChatMessage key={msg.id} msg={msg} onApprove={() => resolveHitl('approved')} onReject={() => resolveHitl('rejected')} />
            ))}
          </div>

          <form onSubmit={handleSend} className="border-t border-white/[0.06] p-3">
            <div className="surface-2 flex items-center gap-2 px-3 py-1.5 transition-shadow duration-200 focus-within:shadow-[0_0_0_1.5px_rgba(190,242,100,0.5),inset_0_1px_0_rgba(255,255,255,0.06)]">
              <span className="font-mono text-[13px] text-lime-300" aria-hidden>&gt;</span>
              <input value={input} onChange={(e) => setInput(e.target.value)} disabled={hitlPending}
                placeholder={hitlPending ? 'waiting for human approval…' : live ? `ask ${activeGraph}…` : 'try: "wire $9k to acme" or "remember I prefer Python"'}
                aria-label="Message the agent"
                className="min-w-0 flex-1 bg-transparent py-1.5 font-mono text-[13px] text-zinc-200 placeholder:text-zinc-600 focus:outline-none disabled:opacity-50" />
              <button type="submit" disabled={!input.trim() || hitlPending} aria-label="Send message"
                className="btn-signal flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center focus:outline-none focus:ring-2 focus:ring-lime-300/70 disabled:cursor-not-allowed">
                <Send size={15} aria-hidden />
              </button>
            </div>
          </form>
        </section>

        {/* Right column: Graph / Schema / Ingest */}
        <section className="flex min-h-[540px] flex-col gap-4" aria-label="Agent graph, schema, and ingestion">
          <div className="surface relative flex flex-1 flex-col">
            <CornerTicks />
            <div className="flex items-center border-b border-white/[0.06] px-2">
              <div role="tablist" aria-label="Console panels" className="flex">
                {TABS.map(({ id, label, Icon }) => (
                  <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                    className={`inline-flex cursor-pointer items-center gap-1.5 border-b-2 px-3 py-2.5 font-mono text-[10.5px] font-semibold uppercase tracking-[0.14em] transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-lime-300/60 ${tab === id ? 'border-lime-300 text-lime-300' : 'border-transparent text-zinc-500 hover:text-zinc-300'}`}>
                    <Icon size={11} aria-hidden /> {label}
                  </button>
                ))}
              </div>
              {tab === 'graph' && (
                <div className="ml-auto flex items-center gap-3 pr-2 font-mono text-[9.5px] uppercase tracking-wider text-zinc-500">
                  <span className="inline-flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: C.wire, boxShadow: `0 0 6px ${C.wire}` }} /> active</span>
                  <span className="inline-flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: C.ok, boxShadow: `0 0 6px ${C.ok}` }} /> done</span>
                  <span className="inline-flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: C.gate, boxShadow: `0 0 6px ${C.gate}` }} /> human</span>
                </div>
              )}
            </div>

            {tab === 'graph' && (
              <div className="relative min-h-[300px] flex-1">
                <div className="dot-grid absolute inset-0" aria-hidden />
                <div className="stage-vignette absolute inset-0" aria-hidden />
                <div className="relative h-full p-2">
                  <GraphVisualizer nodeStatus={nodeStatus} edgeStatus={edgeStatus} hitlPending={hitlPending} />
                </div>
              </div>
            )}
            {tab === 'schema' && <SchemaView schema={schema} loading={schemaLoading} onRefresh={refreshSchema} live={live} />}
            {tab === 'ingest' && (
              <IngestPanel live={live} backendUrl={backendUrl} graphs={graphs} activeGraph={activeGraph}
                setActiveGraph={setActiveGraph}
                onIngested={() => { refreshSchema(); fetch(`${base}/graphs`).then((r) => r.json()).then((g) => Array.isArray(g) && g.length && setGraphs(g)).catch(() => {}); }}
                pushTrace={(t) => pushMsg({ role: 'trace', text: t })} />
            )}
          </div>

          <div className="surface relative">
            <CornerTicks />
            <PanelHeader
              right={running && (
                <span className="inline-flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-sky-400">
                  <span className="h-1.5 w-1.5 animate-blink rounded-full bg-sky-400 shadow-[0_0_8px_rgba(56,189,248,0.9)]" /> executing
                </span>
              )}>
              <ChevronRight size={12} className="text-emerald-400" aria-hidden />
              <SectionLabel>State inspector</SectionLabel>
            </PanelHeader>
            <div className="p-3">
              <StateInspector state={agentState} />
            </div>
          </div>
        </section>
      </main>

      {/* ---- Status line ---- */}
      <footer className="relative z-10 border-t border-white/[0.06] bg-[#0A0A0C]">
        <div className="mx-auto flex h-8 max-w-[1500px] items-center gap-4 overflow-x-auto px-4 font-mono text-[10px] uppercase tracking-wider text-zinc-500 lg:px-6">
          <span className={`inline-flex items-center gap-1.5 font-semibold ${statusColor}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-current shadow-[0_0_6px_currentColor]" /> {statusWord}
          </span>
          <span>mode <span className="text-zinc-300">{live ? 'live' : 'simulated'}</span></span>
          <span className="normal-case">model <span className="text-zinc-300">{model.provider}/{model.model}</span></span>
          <span className="normal-case">graph <span className="text-zinc-300">{activeGraph}</span></span>
          <span className="hidden sm:inline">latency <span className="text-zinc-300">{agentState.latency_ms}ms</span></span>
          <span className="ml-auto hidden text-zinc-600 md:inline">falkordb · read-only cypher · sse streaming</span>
        </div>
      </footer>
    </div>
  );
}
