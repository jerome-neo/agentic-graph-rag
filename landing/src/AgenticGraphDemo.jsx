/**
 * GraphRAG — Live Agentic Graph Demo
 *
 * A self-contained landing-page demo proving the graph-based agent
 * architecture: a rich chat interface on the left, a live agent-graph
 * visualizer + state inspector on the right.
 *
 * Two modes:
 *  - Simulated (default): four pre-baked scenario scripts + a keyword
 *    intent router for free-typed messages. No backend required.
 *  - Live: streams real SSE events from the GraphRAG FastAPI backend
 *    (POST /query) and animates the same graph from real agent activity.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Bot,
  CheckCircle2,
  ChevronRight,
  Code2,
  Cpu,
  Database,
  GitBranch,
  LifeBuoy,
  Network,
  Pause,
  Play,
  Radio,
  Send,
  ShieldAlert,
  Sparkles,
  SquareTerminal,
  User,
  UserCheck,
  Workflow,
  X,
  Zap,
} from 'lucide-react';

// ---------------------------------------------------------------------------
// Design tokens (Dark OLED / developer-tool aesthetic)
// ---------------------------------------------------------------------------

const ACCENT = {
  processing: '#3B82F6', // electric blue — active node / flowing edge
  success: '#10B981', // emerald — completed path
  hitl: '#F59E0B', // amber — human-in-the-loop pending
  memory: '#8B5CF6', // violet — memory operations
  danger: '#F43F5E', // rose — guardrail rejection / errors
  idle: '#334155', // slate-700 — resting edges
};

// ---------------------------------------------------------------------------
// Graph topology (fixed layout, SVG coordinates in a 640x480 viewBox)
// ---------------------------------------------------------------------------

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

/** Gentle curve between two nodes; the return edge arcs over the top. */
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
// Each step: { t: delay-ms, node?, edge?, done?, state?, chat?, hitl? }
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
    accent: ACCENT.processing,
    steps: [
      { t: 200, chat: { role: 'user', text: 'How much does the Pro plan cost?' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'pricing' }, chat: { role: 'trace', text: 'Intent classified → pricing · confidence 0.94' } },
      { t: 700, node: 'support', edge: 'router->support', state: { current_node: 'SupportNode', route_path: ['Router', 'Support'] } },
      { t: 900, done: ['support'], chat: { role: 'bot', agent: 'support', text: 'The **Pro plan** is **$49/mo** — unlimited graphs, 10M nodes, SSO, and priority support. Annual billing saves 20%.' } },
      { t: 1100, chat: { role: 'user', text: 'Actually — why does `POST /query` return SSE instead of JSON?' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'technical_api' }, chat: { role: 'trace', text: 'Intent switch detected → pricing ➜ technical_api' } },
      { t: 700, node: 'technical', edge: 'router->technical', state: { current_node: 'TechnicalNode', route_path: ['Router', 'Support', 'Router', 'Technical'] } },
      { t: 900, done: ['technical'], chat: { role: 'bot', agent: 'technical', text: 'The agent **streams its reasoning** — thoughts, Cypher, tool results — as they happen:\n```\ndata: {"type": "thought", ...}\ndata: {"type": "tool_start", ...}\ndata: {"type": "final_answer", ...}\n```\nSSE lets the UI render each step live instead of waiting for the full loop.' } },
      { t: 1100, chat: { role: 'user', text: 'Nice. Can I get 30% off if I sign annually?' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'discount_request' }, chat: { role: 'trace', text: 'Discount > 20% exceeds agent authority → escalating' } },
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
    accent: ACCENT.success,
    steps: [
      { t: 200, chat: { role: 'user', text: 'Analyze my website traffic and generate a report.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'analytics_report' }, chat: { role: 'trace', text: 'Plan: AnalyticsTool → Coder → Synthesizer' } },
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
    accent: ACCENT.hitl,
    steps: [
      { t: 200, chat: { role: 'user', text: 'Wire $25,000 to vendor ACME-2291 for the Q3 invoice.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'wire_funds' }, chat: { role: 'trace', text: 'High-value action detected → routing through Guardrail' } },
      { t: 700, node: 'guardrail', edge: 'router->guardrail', state: { current_node: 'GuardrailNode', route_path: ['Router', 'Guardrail'] } },
      { t: 800, node: 'approval', edge: 'guardrail->approval', done: ['guardrail'], state: { current_node: 'HumanApprovalNode', hitl_status: 'pending' }, chat: { role: 'trace', text: 'Execution paused — wire transfer requires human sign-off' }, hitl: { title: 'Wire transfer $25,000 → ACME-2291', detail: 'Policy: transfers over $10k require human approval' } },
      // Steps below run only after Approve; Reject short-circuits.
      { t: 400, state: { hitl_status: 'approved' }, chat: { role: 'trace', text: 'Approved by human operator — resuming graph execution' } },
      { t: 600, done: ['approval'], node: 'synthesizer', edge: 'approval->synthesizer', state: { current_node: 'SynthesizerNode', route_path: ['Router', 'Guardrail', 'HumanApproval', 'Synthesizer'] } },
      { t: 800, done: ['synthesizer'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'approval', text: '✅ **Wire executed.** $25,000 → ACME-2291 (ref `TXN-88412`). Confirmation emailed to finance@ — the transaction is on the audit log with your approval attached.' } },
    ],
    rejectSteps: [
      { t: 300, state: { hitl_status: 'rejected', current_node: 'idle' }, blocked: ['approval'], chat: { role: 'trace', text: 'Rejected by human operator — execution aborted, no side effects' } },
      { t: 500, chat: { role: 'bot', agent: 'guardrail', text: '🛑 **Transfer aborted.** Nothing was executed — the graph halted at the approval gate and rolled back cleanly. The request is logged for review.' } },
    ],
  },
  {
    id: 'memory',
    title: 'Long-Term Memory',
    subtitle: 'Preferences persist across turns',
    Icon: Database,
    accent: ACCENT.memory,
    steps: [
      { t: 200, chat: { role: 'user', text: 'Remember: my preferred language is Python.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'memory_write' } },
      { t: 600, node: 'memory', edge: 'router->memory', state: { current_node: 'MemoryVectorNode', route_path: ['Router', 'MemoryVector'] }, chat: { role: 'tool', text: 'memory.upsert({ key: "lang_pref", value: "python" })' } },
      { t: 800, done: ['memory'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'memory', text: 'Got it — **Python** it is. I\'ll default every code sample to Python from now on.' } },
      { t: 1200, chat: { role: 'user', text: 'Show me how to stream a query from your API.' } },
      { t: 500, node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'code_sample' }, chat: { role: 'trace', text: 'Checking memory before generation…' } },
      { t: 600, node: 'memory', edge: 'router->memory', state: { current_node: 'MemoryVectorNode', memory_retrieved: ['lang_pref = python'] }, chat: { role: 'tool', text: 'memory.search("user preferences") → lang_pref=python (score 0.97)' } },
      { t: 700, done: ['memory'], node: 'coder', edge: 'router->coder', state: { current_node: 'CoderNode', route_path: ['Router', 'MemoryVector', 'Coder'] } },
      { t: 900, done: ['coder'], node: 'synthesizer', edge: 'coder->synthesizer', state: { current_node: 'SynthesizerNode' } },
      { t: 800, done: ['synthesizer'], edge: 'synthesizer->user', state: { current_node: 'idle' }, chat: { role: 'bot', agent: 'coder', text: 'Since you prefer **Python**:\n```python\nimport requests, json\n\nwith requests.post(\n    "http://localhost:8000/query",\n    json={"question": "Which employees are in Research?"},\n    stream=True,\n) as r:\n    for line in r.iter_lines():\n        if line.startswith(b"data: "):\n            print(json.loads(line[6:]))\n```' } },
    ],
  },
];

// Keyword router for free-typed messages in simulated mode.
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
    reply: () => 'Stored in long-term memory ✅ — I\'ll use this in every future turn of this session.',
  },
  hitl: null, // handled specially (pauses at approval gate)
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

// ---------------------------------------------------------------------------
// Tiny markdown renderer (bold / inline code / code blocks / bullets)
// ---------------------------------------------------------------------------

function renderInline(text, keyBase) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={`${keyBase}-${i}`} className="font-semibold text-slate-50">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={`${keyBase}-${i}`} className="rounded bg-slate-800/80 px-1.5 py-0.5 font-mono text-[12px] text-sky-300">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={`${keyBase}-${i}`}>{part}</React.Fragment>;
  });
}

function Markdown({ text }) {
  const blocks = text.split(/```(?:\w+)?\n?/);
  return (
    <div className="space-y-2">
      {blocks.map((block, bi) => {
        if (bi % 2 === 1) {
          return (
            <pre key={bi} className="scroll-slim overflow-x-auto rounded-lg border border-slate-700/60 bg-slate-900 p-3 font-mono text-[12px] leading-relaxed text-emerald-300">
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
                  <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-slate-500" />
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
// Agent badge shown on bot bubbles
// ---------------------------------------------------------------------------

const AGENT_META = {
  router: { label: 'Router', Icon: GitBranch, cls: 'text-sky-300 border-sky-500/30 bg-sky-500/10' },
  support: { label: 'Support Agent', Icon: LifeBuoy, cls: 'text-sky-300 border-sky-500/30 bg-sky-500/10' },
  technical: { label: 'Tech Agent', Icon: Code2, cls: 'text-cyan-300 border-cyan-500/30 bg-cyan-500/10' },
  synthesizer: { label: 'Synthesizer', Icon: Sparkles, cls: 'text-emerald-300 border-emerald-500/30 bg-emerald-500/10' },
  coder: { label: 'Coder Agent', Icon: SquareTerminal, cls: 'text-violet-300 border-violet-500/30 bg-violet-500/10' },
  memory: { label: 'Memory', Icon: Database, cls: 'text-violet-300 border-violet-500/30 bg-violet-500/10' },
  guardrail: { label: 'Guardrail', Icon: ShieldAlert, cls: 'text-rose-300 border-rose-500/30 bg-rose-500/10' },
  approval: { label: 'Manager Approval', Icon: UserCheck, cls: 'text-amber-300 border-amber-500/30 bg-amber-500/10' },
  live: { label: 'GraphRAG Agent', Icon: Bot, cls: 'text-emerald-300 border-emerald-500/30 bg-emerald-500/10' },
};

function AgentBadge({ agent }) {
  const meta = AGENT_META[agent] || AGENT_META.live;
  const { Icon } = meta;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10.5px] font-medium ${meta.cls}`}>
      <Icon size={11} strokeWidth={2.2} aria-hidden />
      {meta.label}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Graph visualizer (SVG)
// ---------------------------------------------------------------------------

function nodeVisual(status, hitlPending, id) {
  if (id === 'approval' && hitlPending) {
    return { ring: ACCENT.hitl, fill: 'rgba(245,158,11,0.12)', text: '#FCD34D', pulse: true };
  }
  switch (status) {
    case 'active':
      return { ring: ACCENT.processing, fill: 'rgba(59,130,246,0.14)', text: '#93C5FD', pulse: true };
    case 'done':
      return { ring: ACCENT.success, fill: 'rgba(16,185,129,0.10)', text: '#6EE7B7', pulse: false };
    case 'blocked':
      return { ring: ACCENT.danger, fill: 'rgba(244,63,94,0.12)', text: '#FDA4AF', pulse: false };
    default:
      return { ring: '#475569', fill: 'rgba(30,41,59,0.85)', text: '#94A3B8', pulse: false };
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
      {/* Edges */}
      {EDGES.map(([a, b]) => {
        const id = edgeId(a, b);
        const status = edgeStatus[id] || 'idle';
        const color = status === 'flowing' ? ACCENT.processing : status === 'traversed' ? ACCENT.success : ACCENT.idle;
        return (
          <g key={id}>
            <path d={edgePath(a, b)} fill="none" stroke={color} strokeWidth={status === 'idle' ? 1.2 : 2}
              strokeDasharray={status === 'flowing' ? '7 7' : 'none'}
              className={status === 'flowing' ? 'animate-dash-flow' : ''}
              style={{ transition: 'stroke 300ms ease' }} opacity={status === 'idle' ? 0.55 : 1} />
          </g>
        );
      })}

      {/* Nodes */}
      {Object.entries(NODES).map(([id, node]) => {
        const status = nodeStatus[id] || 'idle';
        const v = nodeVisual(status, hitlPending, id);
        const { Icon } = node;
        return (
          <g key={id} transform={`translate(${node.x}, ${node.y})`}>
            {v.pulse && (
              <circle r="19" fill="none" stroke={v.ring} strokeWidth="2" className="animate-pulse-ring" style={{ transformOrigin: 'center', transformBox: 'fill-box' }} />
            )}
            <circle r="19" fill={v.fill} stroke={v.ring} strokeWidth={status === 'idle' ? 1.3 : 2} style={{ transition: 'stroke 250ms ease, fill 250ms ease' }} />
            <g transform="translate(-9,-9)">
              <Icon size={18} color={v.text} strokeWidth={1.9} aria-hidden />
            </g>
            {status === 'done' && (
              <g transform="translate(10,-20)">
                <circle r="7" fill="#052e21" stroke={ACCENT.success} strokeWidth="1.4" />
                <g transform="translate(-5,-5)">
                  <CheckCircle2 size={10} color={ACCENT.success} strokeWidth={2.4} aria-hidden />
                </g>
              </g>
            )}
            {id === 'approval' && hitlPending && (
              <g transform="translate(-52,40)">
                <rect width="104" height="17" rx="8.5" fill="rgba(245,158,11,0.14)" stroke="rgba(245,158,11,0.45)" strokeWidth="1" />
                <text x="52" y="12" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="#FCD34D" style={{ fontFamily: 'Inter, sans-serif' }}>
                  PENDING APPROVAL
                </text>
              </g>
            )}
            <text y="34" textAnchor="middle" fontSize="11" fontWeight={status === 'active' ? 650 : 500} fill={status === 'idle' ? '#7C8BA1' : v.text} style={{ fontFamily: 'Inter, sans-serif', transition: 'fill 250ms ease' }}>
              {node.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

// ---------------------------------------------------------------------------
// State inspector — live JSON panel with change-flash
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
    if (v === null) return <span className="text-slate-500">null</span>;
    if (Array.isArray(v)) {
      return (
        <span className="text-sky-300">
          [{v.map((x, i) => (
            <React.Fragment key={i}>
              {i > 0 && <span className="text-slate-500">, </span>}
              <span className="text-emerald-300">"{x}"</span>
            </React.Fragment>
          ))}]
        </span>
      );
    }
    if (typeof v === 'number') return <span className="text-amber-300">{v}</span>;
    const tone = v === 'pending' ? 'text-amber-300' : v === 'rejected' ? 'text-rose-300' : v === 'approved' ? 'text-emerald-300' : 'text-emerald-300';
    return <span className={tone}>"{v}"</span>;
  };

  return (
    <div className="scroll-slim overflow-auto rounded-lg bg-slate-950/80 p-3 font-mono text-[12px] leading-[1.7]">
      <span className="text-slate-500">{'{'}</span>
      {Object.entries(state).map(([k, v], i, arr) => (
        <div key={`${k}-${flashKeys.current[k] || 0}`} className={`rounded px-2 ${flashKeys.current[k] ? 'animate-value-flash' : ''}`}>
          <span className="text-violet-300">"{k}"</span>
          <span className="text-slate-500">: </span>
          {renderValue(v)}
          {i < arr.length - 1 && <span className="text-slate-500">,</span>}
        </div>
      ))}
      <span className="text-slate-500">{'}'}</span>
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
        <span key={i} className="h-1.5 w-1.5 rounded-full bg-slate-400"
          style={{ animation: `fade-up 0.9s ease-in-out ${i * 0.18}s infinite alternate` }} />
      ))}
    </div>
  );
}

function ChatMessage({ msg, onApprove, onReject }) {
  if (msg.role === 'trace') {
    return (
      <div className="animate-fade-up flex items-center gap-2 pl-10 pr-4">
        <Activity size={11} className="shrink-0 text-slate-500" aria-hidden />
        <p className="font-mono text-[11px] text-slate-500">{msg.text}</p>
      </div>
    );
  }
  if (msg.role === 'tool') {
    return (
      <div className="animate-fade-up pl-10 pr-4">
        <div className="inline-flex max-w-full items-center gap-2 rounded-lg border border-slate-700/60 bg-slate-900/80 px-3 py-1.5">
          <Zap size={11} className="shrink-0 text-amber-300" aria-hidden />
          <code className="scroll-slim overflow-x-auto whitespace-nowrap font-mono text-[11.5px] text-slate-300">{msg.text}</code>
        </div>
      </div>
    );
  }
  if (msg.role === 'hitl') {
    const resolved = msg.resolution;
    return (
      <div className="animate-fade-up pl-10 pr-4">
        <div className={`rounded-xl border p-3.5 ${resolved === 'rejected' ? 'border-rose-500/30 bg-rose-500/5' : resolved === 'approved' ? 'border-emerald-500/30 bg-emerald-500/5' : 'border-amber-500/40 bg-amber-500/10'}`}>
          <div className="flex items-center gap-2">
            <ShieldAlert size={15} className={resolved === 'rejected' ? 'text-rose-400' : resolved === 'approved' ? 'text-emerald-400' : 'text-amber-400'} aria-hidden />
            <p className="text-[13px] font-semibold text-slate-100">{msg.title}</p>
            {!resolved && (
              <span className="ml-auto inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-300">
                <Pause size={9} aria-hidden /> Pending human approval
              </span>
            )}
            {resolved && (
              <span className={`ml-auto text-[11px] font-semibold uppercase tracking-wide ${resolved === 'approved' ? 'text-emerald-400' : 'text-rose-400'}`}>
                {resolved}
              </span>
            )}
          </div>
          <p className="mt-1 text-[12px] text-slate-400">{msg.detail}</p>
          {!resolved && (
            <div className="mt-3 flex gap-2">
              <button onClick={onApprove} className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-2 text-[12.5px] font-semibold text-emerald-950 transition-colors duration-200 hover:bg-emerald-400 focus:outline-none focus:ring-2 focus:ring-emerald-400 focus:ring-offset-2 focus:ring-offset-slate-950">
                <Play size={12} aria-hidden /> Approve & resume
              </button>
              <button onClick={onReject} className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-rose-500/50 bg-rose-500/10 px-3.5 py-2 text-[12.5px] font-semibold text-rose-300 transition-colors duration-200 hover:bg-rose-500/20 focus:outline-none focus:ring-2 focus:ring-rose-400 focus:ring-offset-2 focus:ring-offset-slate-950">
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
      <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${isUser ? 'bg-slate-700' : 'bg-gradient-to-br from-blue-500 to-violet-600'}`}>
        {isUser ? <User size={14} className="text-slate-200" aria-hidden /> : <Bot size={14} className="text-white" aria-hidden />}
      </div>
      <div className={`max-w-[82%] ${isUser ? 'items-end' : ''}`}>
        {!isUser && msg.agent && (
          <div className="mb-1">
            <AgentBadge agent={msg.agent} />
          </div>
        )}
        <div className={`rounded-2xl px-3.5 py-2.5 text-slate-200 ${isUser ? 'rounded-tr-sm bg-blue-600 text-white' : 'rounded-tl-sm border border-slate-700/50 bg-slate-800/70'}`}>
          {msg.typing ? <TypingIndicator /> : <Markdown text={msg.text} />}
        </div>
      </div>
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
  const [running, setRunning] = useState(null); // scenario id | 'freeform' | 'live'
  const [hitlPending, setHitlPending] = useState(false);
  const [input, setInput] = useState('');
  const [live, setLive] = useState(false);
  const [backendUrl, setBackendUrl] = useState('http://localhost:8000');
  const [liveOk, setLiveOk] = useState(null);

  const runToken = useRef(0);
  const hitlResolver = useRef(null);
  const msgId = useRef(1);
  const scrollRef = useRef(null);
  const startedAt = useRef(0);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, hitlPending]);

  // Probe the backend when live mode is toggled on.
  useEffect(() => {
    if (!live) return;
    setLiveOk(null);
    fetch(`${backendUrl.replace(/\/$/, '')}/health`)
      .then((r) => r.json())
      .then((h) => setLiveOk(h.status === 'ok'))
      .catch(() => setLiveOk(false));
  }, [live, backendUrl]);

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

  /** Apply one scripted step to graph + state + chat. */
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

  /** Play a list of scripted steps; pauses at HITL gates. */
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

  const runScenario = useCallback(async (scenario) => {
    runToken.current += 1;
    const token = runToken.current;
    hitlResolver.current?.('rejected'); // release any stale gate
    resetGraph();
    setRunning(scenario.id);
    startedAt.current = Date.now();
    await playSteps(scenario.steps, token, scenario.rejectSteps);
    if (token === runToken.current) {
      setRunning(null);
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
    }
  }, [playSteps, resetGraph]);

  // -- Freeform simulated flow ------------------------------------------------

  const runFreeform = useCallback(async (text) => {
    runToken.current += 1;
    const token = runToken.current;
    resetGraph();
    setRunning('freeform');
    startedAt.current = Date.now();
    pushMsg({ role: 'user', text });

    const intent = classifyIntent(text);
    if (intent === 'hitl') {
      const scenario = SCENARIOS.find((s) => s.id === 'hitl');
      const steps = scenario.steps.slice(1).map((s, i) => (i === 0 ? { ...s, chat: { role: 'trace', text: 'Destructive/high-value action detected → Guardrail' } } : s));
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
    if (token === runToken.current) setRunning(null);
  }, [applyStep, patchMsg, playSteps, pushMsg, resetGraph]);

  // -- Live backend flow (real SSE from the GraphRAG FastAPI backend) ---------

  const runLive = useCallback(async (text) => {
    runToken.current += 1;
    const token = runToken.current;
    resetGraph();
    setRunning('live');
    startedAt.current = Date.now();
    pushMsg({ role: 'user', text });
    applyStep({ node: 'router', edge: 'user->router', state: { current_node: 'RouterNode', intent: 'live_query' } }, token);
    const typingId = pushMsg({ role: 'bot', typing: true, agent: 'live' });

    let tools = 0;
    try {
      const res = await fetch(`${backendUrl.replace(/\/$/, '')}/query`, {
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
    if (token === runToken.current) setRunning(null);
  }, [applyStep, backendUrl, patchMsg, pushMsg, resetGraph]);

  // -- Handlers ----------------------------------------------------------------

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

  // ---------------------------------------------------------------------------

  return (
    <div className="flex min-h-dvh flex-col bg-slate-950 font-sans text-slate-200 antialiased">
      {/* Header */}
      <header className="sticky top-0 z-20 border-b border-white/[0.06] bg-slate-950/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1500px] items-center gap-3 px-4 lg:px-6">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-500/20">
            <Network size={17} className="text-white" aria-hidden />
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-[15px] font-bold tracking-tight text-slate-50">
              GraphRAG <span className="font-medium text-slate-400">· Live Agentic Graph Demo</span>
            </h1>
          </div>

          <div className="ml-auto flex items-center gap-2.5">
            {live && (
              <div className="hidden items-center gap-2 sm:flex">
                <label htmlFor="backend-url" className="text-[11px] font-medium text-slate-500">Backend</label>
                <input id="backend-url" value={backendUrl} onChange={(e) => setBackendUrl(e.target.value)} spellCheck={false}
                  className="w-48 rounded-lg border border-slate-700/70 bg-slate-900 px-2.5 py-1.5 font-mono text-[11.5px] text-slate-300 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500" />
                <span className={`inline-flex h-2 w-2 rounded-full ${liveOk === null ? 'bg-slate-500' : liveOk ? 'bg-emerald-400' : 'bg-rose-500'}`}
                  role="status" aria-label={liveOk ? 'Backend connected' : liveOk === false ? 'Backend unreachable' : 'Checking backend'} />
              </div>
            )}
            <div className="flex rounded-lg border border-slate-700/70 bg-slate-900 p-0.5" role="group" aria-label="Demo mode">
              <button onClick={() => setLive(false)}
                className={`cursor-pointer rounded-md px-3 py-1.5 text-[12px] font-semibold transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-blue-500 ${!live ? 'bg-slate-700 text-slate-100' : 'text-slate-400 hover:text-slate-200'}`}>
                Simulated
              </button>
              <button onClick={() => setLive(true)}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md px-3 py-1.5 text-[12px] font-semibold transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-blue-500 ${live ? 'bg-emerald-600/90 text-white' : 'text-slate-400 hover:text-slate-200'}`}>
                <Radio size={11} aria-hidden /> Live backend
              </button>
            </div>
          </div>
        </div>
      </header>

      {/* Main two-column layout */}
      <main className="mx-auto grid w-full max-w-[1500px] flex-1 gap-4 p-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,4fr)] lg:p-6">
        {/* ---------------- Chat column ---------------- */}
        <section className="flex min-h-[540px] flex-col rounded-2xl border border-white/[0.06] bg-slate-900/50" aria-label="Chat with the agent">
          {/* Scenario selector */}
          <div className="border-b border-white/[0.06] p-3">
            <p className="mb-2 flex items-center gap-1.5 px-1 text-[10.5px] font-bold uppercase tracking-[0.12em] text-slate-500">
              <Play size={10} aria-hidden /> Demo scenarios
            </p>
            <div className="grid grid-cols-2 gap-2 xl:grid-cols-4">
              {SCENARIOS.map((sc) => {
                const active = running === sc.id;
                return (
                  <button key={sc.id} onClick={() => runScenario(sc)} disabled={!!running && !active}
                    className={`group cursor-pointer rounded-xl border p-2.5 text-left transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-45 ${active ? 'border-blue-500/60 bg-blue-500/10' : 'border-slate-700/60 bg-slate-900/70 hover:border-slate-600 hover:bg-slate-800/70'}`}>
                    <div className="flex items-center gap-2">
                      <sc.Icon size={14} style={{ color: sc.accent }} aria-hidden />
                      <span className="text-[12px] font-semibold text-slate-100">{sc.title}</span>
                      {active && <span className="ml-auto h-1.5 w-1.5 animate-pulse rounded-full bg-blue-400" aria-label="running" />}
                    </div>
                    <p className="mt-0.5 line-clamp-1 text-[10.5px] text-slate-500">{sc.subtitle}</p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Messages */}
          <div ref={scrollRef} className="scroll-slim flex-1 space-y-3.5 overflow-y-auto p-4" style={{ maxHeight: 'calc(100dvh - 320px)', minHeight: 320 }}>
            {messages.map((msg) => (
              <ChatMessage key={msg.id} msg={msg} onApprove={() => resolveHitl('approved')} onReject={() => resolveHitl('rejected')} />
            ))}
          </div>

          {/* Composer */}
          <form onSubmit={handleSend} className="border-t border-white/[0.06] p-3">
            <div className="flex items-center gap-2 rounded-xl border border-slate-700/70 bg-slate-900 px-3 py-1.5 transition-colors duration-200 focus-within:border-blue-500">
              <input value={input} onChange={(e) => setInput(e.target.value)} disabled={hitlPending}
                placeholder={hitlPending ? 'Waiting for human approval…' : live ? 'Ask your live knowledge graph…' : 'Try: "wire $9k to acme" or "remember I prefer Python"'}
                aria-label="Message the agent"
                className="min-w-0 flex-1 bg-transparent py-1.5 text-[13.5px] text-slate-200 placeholder:text-slate-500 focus:outline-none disabled:opacity-50" />
              <button type="submit" disabled={!input.trim() || hitlPending} aria-label="Send message"
                className="flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-lg bg-blue-600 text-white transition-all duration-200 hover:bg-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-400 disabled:cursor-not-allowed disabled:opacity-40">
                <Send size={15} aria-hidden />
              </button>
            </div>
          </form>
        </section>

        {/* ---------------- Graph column ---------------- */}
        <section className="flex min-h-[540px] flex-col gap-4" aria-label="Agent graph visualizer">
          <div className="flex flex-1 flex-col rounded-2xl border border-white/[0.06] bg-slate-900/50">
            <div className="flex items-center gap-2 border-b border-white/[0.06] px-4 py-2.5">
              <Workflow size={13} className="text-blue-400" aria-hidden />
              <h2 className="text-[12px] font-bold uppercase tracking-[0.12em] text-slate-400">Agent graph — live execution</h2>
              <div className="ml-auto flex items-center gap-3 text-[10.5px] font-medium text-slate-500">
                <span className="inline-flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: ACCENT.processing }} /> active</span>
                <span className="inline-flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: ACCENT.success }} /> done</span>
                <span className="inline-flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: ACCENT.hitl }} /> awaiting human</span>
              </div>
            </div>
            <div className="min-h-[300px] flex-1 p-2">
              <GraphVisualizer nodeStatus={nodeStatus} edgeStatus={edgeStatus} hitlPending={hitlPending} />
            </div>
          </div>

          {/* State inspector */}
          <div className="rounded-2xl border border-white/[0.06] bg-slate-900/50">
            <div className="flex items-center gap-2 border-b border-white/[0.06] px-4 py-2.5">
              <ChevronRight size={13} className="text-emerald-400" aria-hidden />
              <h2 className="text-[12px] font-bold uppercase tracking-[0.12em] text-slate-400">State inspector</h2>
              {running && (
                <span className="ml-auto inline-flex items-center gap-1.5 text-[10.5px] font-semibold text-blue-400">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-blue-400" /> executing
                </span>
              )}
            </div>
            <div className="p-3">
              <StateInspector state={agentState} />
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
