"""GraphRAG Studio — Streamlit frontend for the agentic GraphRAG backend."""

import json
import os
from typing import Any
from uuid import uuid4

import requests
import streamlit as st
import streamlit.components.v1 as components

DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://graph-rag-backend:8000")
FALLBACK_EXTENSIONS = [
    "csv", "json", "pdf", "epub", "azw3", "docx", "pptx", "xlsx", "md", "html", "xml", "txt",
]

# Validated dark-surface categorical palette (fixed slot order — see docs).
SERIES_COLORS = [
    "#3987e5", "#199e70", "#c98500", "#008300",
    "#9085e9", "#e66767", "#d55181", "#d95926",
]
OTHER_COLOR = "#898781"
SURFACE_DARK = "#1a1a19"
INK_SECONDARY = "#c3c2b7"
EDGE_COLOR = "#4a4a46"

st.set_page_config(
    page_title="GraphRAG Studio",
    page_icon="🕸️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    /* Typography and spacing refinements */
    h1, h2, h3 { letter-spacing: -0.02em; }
    .block-container { padding-top: 2.2rem; }
    section[data-testid="stSidebar"] { border-right: 1px solid rgba(255,255,255,0.08); }
    div[data-testid="stMetric"] {
        background: #1a1a19;
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 10px;
        padding: 0.75rem 1rem;
    }
    .app-badge {
        display: inline-block;
        font-size: 0.75rem;
        font-weight: 600;
        padding: 0.15rem 0.6rem;
        border-radius: 999px;
        border: 1px solid rgba(255,255,255,0.14);
        color: #c3c2b7;
        margin-right: 0.4rem;
    }
    .legend-chip {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        font-size: 0.8rem;
        color: #c3c2b7;
        margin-right: 1rem;
        margin-bottom: 0.25rem;
    }
    .legend-swatch {
        width: 10px; height: 10px; border-radius: 3px; display: inline-block;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def backend_url() -> str:
    return st.session_state.get("backend_url", DEFAULT_BACKEND_URL).rstrip("/")


def api_get(path: str, timeout: int = 15) -> requests.Response:
    return requests.get(f"{backend_url()}{path}", timeout=timeout)


def api_post(path: str, timeout: int = 300, **kwargs: Any) -> requests.Response:
    return requests.post(f"{backend_url()}{path}", timeout=timeout, **kwargs)


def fetch_json(path: str, default: Any = None) -> Any:
    try:
        response = api_get(path)
        response.raise_for_status()
        return response.json()
    except Exception:
        return default


def init_state() -> None:
    st.session_state.setdefault("backend_url", DEFAULT_BACKEND_URL)
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("last_graph", {"nodes": [], "edges": []})
    st.session_state.setdefault("last_cypher", [])
    st.session_state.setdefault("graph_name", "graph_rag")
    st.session_state.setdefault("session_id", str(uuid4()))
    st.session_state.setdefault("sessions", [])
    st.session_state.setdefault("schema", None)


def refresh_sessions() -> None:
    st.session_state["sessions"] = fetch_json("/sessions", default=[]) or []


def reset_chat(new_session: bool = True) -> None:
    if new_session:
        st.session_state["session_id"] = str(uuid4())
    st.session_state["messages"] = []
    st.session_state["last_graph"] = {"nodes": [], "edges": []}
    st.session_state["last_cypher"] = []


init_state()


# ---------------------------------------------------------------------------
# Sidebar — connection, graph, sessions, ingestion
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown("## GraphRAG Studio")
    st.caption("Agentic knowledge-graph retrieval on FalkorDB")

    health = fetch_json("/health")
    config = fetch_json("/config", default={})
    if health:
        datastore = health.get("datastore", "unknown")
        connected = health.get("datastore_connected", False)
        icon = "🟢" if connected else "🟠"
        st.markdown(
            f'{icon} <span class="app-badge">store: {datastore}</span>'
            f'<span class="app-badge">{config.get("llm_provider", "llm")} · '
            f'{config.get("llm_model", "?")}</span>',
            unsafe_allow_html=True,
        )
    else:
        st.error("Backend unreachable")
        with st.expander("Connection settings"):
            st.text_input("Backend URL", key="backend_url")
        st.stop()

    with st.expander("Connection settings"):
        st.text_input("Backend URL", key="backend_url")

    st.divider()

    # --- Model selection ----------------------------------------------------
    st.markdown("#### Model")
    llm_state = fetch_json("/llm", default={}) or {}
    provider_options = llm_state.get("supported_providers") or [
        "ollama", "openai", "anthropic", "openai_compatible",
    ]
    active_provider = llm_state.get("provider", provider_options[0])
    active_model = llm_state.get("model", "")

    provider = st.selectbox(
        "Provider",
        options=provider_options,
        index=provider_options.index(active_provider) if active_provider in provider_options else 0,
        format_func=lambda p: {
            "ollama": "Ollama (local)",
            "openai": "OpenAI",
            "anthropic": "Anthropic (Claude)",
            "openai_compatible": "OpenAI-compatible (Groq, vLLM, …)",
        }.get(p, p),
    )

    api_key_input: str | None = None
    base_url_input: str | None = None

    if provider == "ollama":
        ollama_models = llm_state.get("ollama_models") or []
        if ollama_models:
            model_index = (
                ollama_models.index(active_model) if active_model in ollama_models else 0
            )
            model = st.selectbox("Model", options=ollama_models, index=model_index,
                                 help="Models installed on your Ollama server.")
        else:
            model = st.text_input("Model", value=active_model or "llama3.1:8b")
            st.caption("⚠ Could not list local models — is Ollama reachable from the backend?")
        with st.expander("Advanced"):
            base_url_input = st.text_input(
                "Ollama URL",
                value=llm_state.get("base_url") or "",
                placeholder="http://host.docker.internal:11434",
                help="From Docker, use host.docker.internal to reach Ollama on this machine.",
            ) or None
    else:
        suggested = {
            "openai": "gpt-4o-mini",
            "anthropic": "claude-opus-4-8",
            "openai_compatible": "",
        }.get(provider, "")
        model = st.text_input(
            "Model",
            value=active_model if provider == active_provider else suggested,
        )
        key_unchanged = provider == active_provider and llm_state.get("has_api_key")
        api_key_input = st.text_input(
            "API key",
            type="password",
            placeholder="unchanged" if key_unchanged else "required",
        ) or None
        if provider == "openai_compatible":
            base_url_input = st.text_input(
                "Base URL",
                value=(llm_state.get("base_url") or "") if provider == active_provider else "",
                placeholder="https://api.groq.com/openai/v1",
            ) or None

    switching = provider != active_provider or model != active_model
    if st.button("Apply model", use_container_width=True,
                 disabled=not model or (not switching and not api_key_input and not base_url_input)):
        try:
            response = api_post("/llm", timeout=30, json={
                "provider": provider,
                "model": model,
                "api_key": api_key_input,
                "base_url": base_url_input,
            })
            if response.status_code == 400:
                st.error(response.json().get("detail", "Invalid model configuration"))
            else:
                response.raise_for_status()
                st.success(f"Now using {provider} · {model}")
                st.rerun()
        except Exception as exc:
            st.error(f"Could not switch model: {exc}")

    st.divider()

    # --- Graph selection --------------------------------------------------
    st.markdown("#### Knowledge graph")
    graphs = fetch_json("/graphs", default=[]) or []
    if st.session_state["graph_name"] not in graphs:
        graphs.append(st.session_state["graph_name"])
    selected_graph = st.selectbox("Active graph", options=sorted(graphs),
                                  index=sorted(graphs).index(st.session_state["graph_name"]))
    if selected_graph != st.session_state["graph_name"]:
        st.session_state["graph_name"] = selected_graph
        st.session_state["schema"] = None
        st.rerun()

    with st.popover("New graph", use_container_width=True):
        new_graph = st.text_input("Graph name", placeholder="my_new_graph")
        if st.button("Create & switch", use_container_width=True) and new_graph.strip():
            st.session_state["graph_name"] = new_graph.strip()
            st.session_state["schema"] = None
            st.rerun()

    st.divider()

    # --- Data ingestion ----------------------------------------------------
    st.markdown("#### Ingest data")
    supported = config.get("supported_extensions") or FALLBACK_EXTENSIONS
    uploads = st.file_uploader(
        "Upload files",
        type=supported,
        accept_multiple_files=True,
        help="Tabular data (CSV/XLSX/JSON) becomes typed entity graphs; "
             "documents are chunked with entity extraction.",
    )
    ingest_mode = st.selectbox(
        "Pipeline",
        options=["auto", "tabular", "document"],
        help="auto: infer per file · tabular: schema-inferred entity graph · "
             "document: chunks + extracted entities",
    )
    use_extraction = st.toggle(
        "LLM enrichment",
        value=bool(config.get("llm_extraction", True)),
        help="Use the configured LLM for entity extraction and table-schema inference.",
    )
    if st.button("Ingest into graph", type="primary", use_container_width=True,
                 disabled=not uploads):
        payload = [
            ("files", (u.name, u.getvalue(), u.type or "application/octet-stream"))
            for u in uploads or []
        ]
        with st.status("Ingesting…", expanded=True) as status:
            try:
                response = api_post(
                    f"/upload?graph_name={st.session_state['graph_name']}"
                    f"&ingest_mode={ingest_mode}"
                    f"&llm_extraction={str(use_extraction).lower()}",
                    files=payload,
                    timeout=600,
                )
                response.raise_for_status()
                data = response.json()
                for item in data.get("items", []):
                    marker = {"ok": "✓", "skipped": "○"}.get(item["status"], "✗")
                    st.write(f"{marker} **{item['filename']}** — {item['detail']}")
                st.session_state["schema"] = None
                status.update(
                    label=f"Ingested {data.get('total_nodes', 0)} nodes, "
                          f"{data.get('total_edges', 0)} edges",
                    state="complete",
                )
            except Exception as exc:
                st.error(f"Ingestion failed: {exc}")
                status.update(label="Ingestion failed", state="error")

    st.divider()

    # --- Chat sessions ------------------------------------------------------
    st.markdown("#### Conversations")
    if not st.session_state["sessions"]:
        refresh_sessions()
    sessions = st.session_state["sessions"]
    session_ids = [s["session_id"] for s in sessions]
    titles = {s["session_id"]: s["title"] for s in sessions}
    if st.session_state["session_id"] not in session_ids:
        session_ids.insert(0, st.session_state["session_id"])
        titles[st.session_state["session_id"]] = "Current chat"

    picked = st.selectbox(
        "Session",
        options=session_ids,
        format_func=lambda sid: titles.get(sid, f"Chat {sid[:8]}"),
        index=session_ids.index(st.session_state["session_id"]),
        label_visibility="collapsed",
    )
    if picked != st.session_state["session_id"]:
        st.session_state["session_id"] = picked
        st.session_state["messages"] = fetch_json(f"/sessions/{picked}/messages", default=[]) or []
        st.session_state["last_graph"] = {"nodes": [], "edges": []}
        st.session_state["last_cypher"] = []
        st.rerun()

    col_new, col_del = st.columns(2)
    if col_new.button("New", use_container_width=True):
        reset_chat()
        refresh_sessions()
        st.rerun()
    if col_del.button("Delete", use_container_width=True):
        try:
            requests.delete(
                f"{backend_url()}/sessions/{st.session_state['session_id']}", timeout=10
            )
        except Exception:
            pass
        reset_chat()
        refresh_sessions()
        st.rerun()

    st.divider()
    with st.expander("Danger zone"):
        st.caption(f"Deletes every node and edge in **{st.session_state['graph_name']}**.")
        confirm = st.checkbox("I understand this is irreversible")
        if st.button("Clear graph", disabled=not confirm, use_container_width=True):
            try:
                requests.delete(
                    f"{backend_url()}/graphs/{st.session_state['graph_name']}", timeout=30
                )
                st.session_state["schema"] = None
                st.toast("Graph cleared")
            except Exception as exc:
                st.error(f"Failed: {exc}")


# ---------------------------------------------------------------------------
# Graph rendering
# ---------------------------------------------------------------------------

def label_color_map(labels: list[str]) -> dict[str, str]:
    """Assign categorical slots to labels in fixed (sorted) order, never cycled."""
    ordered = sorted(set(labels))
    return {
        label: SERIES_COLORS[i] if i < len(SERIES_COLORS) else OTHER_COLOR
        for i, label in enumerate(ordered)
    }


def render_graph(graph: dict[str, Any], height: int = 620) -> None:
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not nodes:
        st.info("No graph to display yet — ask the agent a question and the nodes it "
                "retrieves will appear here.")
        return

    from pyvis.network import Network

    colors = label_color_map([n.get("label", "Node") for n in nodes])
    net = Network(
        height=f"{height}px",
        width="100%",
        bgcolor=SURFACE_DARK,
        font_color=INK_SECONDARY,
        directed=True,
        cdn_resources="in_line",
    )
    net.barnes_hut(gravity=-4000, central_gravity=0.25, spring_length=140)

    node_ids = set()
    for node in nodes:
        node_id = str(node.get("id"))
        props = node.get("properties", {}) or {}
        label = node.get("label", "Node")
        name = str(props.get("name") or props.get("title") or node_id)
        tooltip_lines = [f"{label}"] + [
            f"{k}: {v}" for k, v in list(props.items())[:12] if k not in {"content"}
        ]
        net.add_node(
            node_id,
            label=name[:28],
            title="\n".join(tooltip_lines),
            color=colors.get(label, OTHER_COLOR),
            shape="dot",
            size=16,
            borderWidth=0,
        )
        node_ids.add(node_id)

    for edge in edges:
        source, target = str(edge.get("source")), str(edge.get("target"))
        if source in node_ids and target in node_ids:
            net.add_edge(
                source,
                target,
                label=edge.get("type", ""),
                color=EDGE_COLOR,
                font={"size": 10, "color": INK_SECONDARY, "strokeWidth": 0},
                arrows="to",
                width=2,
            )

    components.html(net.generate_html(notebook=False), height=height + 10)

    chips = "".join(
        f'<span class="legend-chip"><span class="legend-swatch" '
        f'style="background:{color}"></span>{label}</span>'
        for label, color in label_color_map([n.get("label", "Node") for n in nodes]).items()
    )
    st.markdown(chips, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Agent streaming
# ---------------------------------------------------------------------------

def stream_agent_response(prompt: str) -> str:
    """Send a question, render the live agent trace, and return the final answer."""
    final_answer = ""
    cypher_queries: list[str] = []

    with st.status("Agent working…", expanded=True) as status:
        try:
            response = api_post(
                f"/query?graph_name={st.session_state['graph_name']}",
                json={"question": prompt, "session_id": st.session_state["session_id"]},
                stream=True,
                timeout=600,
            )
            response.raise_for_status()

            for line in response.iter_lines():
                if not line:
                    continue
                text = line.decode("utf-8")
                if not text.startswith("data: "):
                    continue
                event = json.loads(text[6:])
                kind = event.get("type")

                if kind == "thought":
                    st.markdown(f"*{event.get('content', '')}*")
                elif kind == "tool_start":
                    name = event.get("name")
                    tool_input = event.get("input", {}) or {}
                    if name == "execute_cypher" and tool_input.get("query"):
                        cypher_queries.append(tool_input["query"])
                        st.code(tool_input["query"], language="cypher")
                    else:
                        st.caption(f"→ {name}")
                elif kind == "tool_output":
                    output = event.get("output")
                    rows = len(output) if isinstance(output, list) else None
                    st.caption(
                        f"← {event.get('name')}"
                        + (f" · {rows} row{'s' if rows != 1 else ''}" if rows is not None else "")
                    )
                elif kind == "final_answer":
                    final_answer = event.get("content", "")
                    status.update(label="Answer ready", state="complete", expanded=False)
                elif kind == "graph":
                    st.session_state["last_graph"] = event.get("content",
                                                               {"nodes": [], "edges": []})
                elif kind == "error":
                    st.error(event.get("content", "Unknown error"))
                    status.update(label="Agent failed", state="error")
        except Exception as exc:
            st.error(f"Query failed: {exc}")
            status.update(label="Query failed", state="error")

    st.session_state["last_cypher"] = cypher_queries
    return final_answer


# ---------------------------------------------------------------------------
# Main layout
# ---------------------------------------------------------------------------

st.markdown("# GraphRAG Studio")
st.caption(
    f"Ask questions in natural language — the agent plans Cypher against "
    f"**{st.session_state['graph_name']}** and grounds every answer in the graph."
)

chat_tab, graph_tab, schema_tab = st.tabs(["Chat", "Graph view", "Schema"])

with chat_tab:
    history = st.container(height=520)
    with history:
        if not st.session_state["messages"]:
            st.caption("No messages yet. Try: *“What node labels exist in this graph?”*")
        for message in st.session_state["messages"]:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

    prompt = st.chat_input("Ask about the knowledge graph…")
    if prompt:
        st.session_state["messages"].append({"role": "user", "content": prompt})
        with history:
            with st.chat_message("user"):
                st.markdown(prompt)
            with st.chat_message("assistant"):
                answer = stream_agent_response(prompt)
                if answer:
                    st.markdown(answer)
                    if st.session_state["last_cypher"]:
                        with st.expander("Cypher executed"):
                            for query in st.session_state["last_cypher"]:
                                st.code(query, language="cypher")
        if answer:
            st.session_state["messages"].append({"role": "assistant", "content": answer})
            if len(st.session_state["messages"]) <= 2:
                try:
                    api_post(f"/sessions/{st.session_state['session_id']}/autolabel", timeout=30)
                    refresh_sessions()
                except Exception:
                    pass
            st.rerun()

with graph_tab:
    nodes = st.session_state["last_graph"].get("nodes", [])
    edges = st.session_state["last_graph"].get("edges", [])
    stat_nodes, stat_edges, stat_labels = st.columns(3)
    stat_nodes.metric("Retrieved nodes", len(nodes))
    stat_edges.metric("Retrieved edges", len(edges))
    stat_labels.metric("Labels", len({n.get("label", "Node") for n in nodes}))
    render_graph(st.session_state["last_graph"])

with schema_tab:
    if st.button("Refresh schema"):
        st.session_state["schema"] = None
    schema = st.session_state.get("schema")
    if schema is None:
        schema = fetch_json(f"/graph-schema?graph_name={st.session_state['graph_name']}")
        st.session_state["schema"] = schema
    if not schema:
        st.warning("Unable to load the schema — is the backend connected?")
    else:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Nodes", f"{schema.get('node_count', 0):,}")
        m2.metric("Edges", f"{schema.get('edge_count', 0):,}")
        m3.metric("Node labels", len(schema.get("labels", [])))
        m4.metric("Relationship types", len(schema.get("relationship_types", [])))

        detailed = fetch_json(
            f"/graph-schema/detailed?graph_name={st.session_state['graph_name']}"
        )
        col_labels, col_rels = st.columns(2)
        with col_labels:
            st.markdown("##### Node labels")
            if detailed and isinstance(detailed.get("nodes"), dict) and detailed["nodes"]:
                st.dataframe(
                    [
                        {"Label": label, "Properties": ", ".join(props)}
                        for label, props in sorted(detailed["nodes"].items())
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption(", ".join(schema.get("labels", [])) or "—")
        with col_rels:
            st.markdown("##### Relationships")
            if detailed and detailed.get("relationships"):
                st.dataframe(
                    [
                        {
                            "Pattern": f"(:{r.get('from')})-[:{r.get('type')}]->(:{r.get('to')})",
                        }
                        for r in detailed["relationships"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption(", ".join(schema.get("relationship_types", [])) or "—")

        with st.expander("Raw schema JSON"):
            st.json({"summary": schema, "detailed": detailed})
