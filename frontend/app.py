import json
import os
from typing import Any
from uuid import uuid4

import requests
import streamlit as st

DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://graph-rag-backend:8000")
SUPPORTED_EXTENSIONS = ["csv", "json", "pdf", "epub", "azw3", "docx", "pptx", "xlsx", "md", "html", "xml"]

st.set_page_config(page_title="Agentic Graph Rag", page_icon="⚡", layout="wide")


# --- Custom Premium CSS Styling ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap');
    
    html, body, [class*="css"], .stApp {
        font-family: 'Outfit', sans-serif !important;
    }
    
    /* Elegant Title and Gradient Headers */
    .premium-title {
        background: linear-gradient(90deg, #a855f7 0%, #3b82f6 50%, #10b981 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: 3rem;
        font-weight: 700;
        margin-bottom: 0px;
    }
    .premium-subtitle {
        color: #94a3b8;
        font-size: 1.1rem;
        margin-top: 5px;
        margin-bottom: 25px;
    }
    
    /* Stylish containers and blocks */
    div[data-testid="stSidebarUserContent"] {
        padding-top: 1.5rem;
    }
    
    /* Custom CSS styled buttons */
    button[kind="primary"] {
        background: linear-gradient(90deg, #a855f7 0%, #3b82f6 100%) !important;
        border: none !important;
        color: white !important;
        font-weight: 600 !important;
        box-shadow: 0 4px 14px 0 rgba(168, 85, 247, 0.4) !important;
        transition: all 0.3s ease !important;
    }
    button[kind="primary"]:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 20px 0 rgba(168, 85, 247, 0.6) !important;
    }
    
    /* Code and detail views */
    .stCodeBlock {
        border-radius: 10px !important;
        border: 1px solid rgba(255, 255, 255, 0.05) !important;
    }
    
    /* Sidebar styling tweaks */
    section[data-testid="stSidebar"] {
        border-right: 1px solid rgba(255, 255, 255, 0.05);
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def backend_url() -> str:
    return st.session_state.get("backend_url", DEFAULT_BACKEND_URL)


def api_get(path: str) -> requests.Response:
    return requests.get(f"{backend_url().rstrip('/')}{path}", timeout=30)


def api_post(path: str, **kwargs: Any) -> requests.Response:
    return requests.post(f"{backend_url().rstrip('/')}{path}", timeout=120, **kwargs)


def init_state() -> None:
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("last_graph", {"nodes": [], "edges": []})
    st.session_state.setdefault("backend_url", DEFAULT_BACKEND_URL)
    st.session_state.setdefault("use_local_llm", True)
    st.session_state.setdefault("graph_name", "default")
    st.session_state.setdefault("session_id", str(uuid4()))
    st.session_state.setdefault("sessions", [])


def fetch_graphs() -> list[str]:
    try:
        res = api_get("/graphs")
        res.raise_for_status()
        graphs = res.json()
        return graphs if graphs else ["default"]
    except Exception:
        return ["default"]


init_state()

# --- Sidebar Controls ---
with st.sidebar:
    st.markdown("###  Graph RAG Settings")
    st.text_input("Backend URL", key="backend_url")
    
    # Show connection health status
    try:
        health = api_get("/health").json()
        st.success(f"Connected: {health.get('datastore', 'backend')} mode")
    except Exception as exc:
        st.error(f"Backend offline: {exc}")

    st.divider()
    
    # --- Multi-Tenant Graph Name Selector ---
    st.markdown("### 🗄️ Graph Database")
    existing_graphs = fetch_graphs()
    if st.session_state.graph_name not in existing_graphs:
        existing_graphs.append(st.session_state.graph_name)
    
    selected_graph = st.selectbox(
        "Active Graph Store",
        options=existing_graphs,
        index=existing_graphs.index(st.session_state.graph_name) if st.session_state.graph_name in existing_graphs else 0
    )
    if selected_graph != st.session_state.graph_name:
        st.session_state.graph_name = selected_graph
        st.session_state["schema"] = None  # Reset schema cache
        st.rerun()
        
    # new_graph = st.text_input("Create new graph", value="", placeholder="enter_graph_name")
    # if st.button("Add & Switch", use_container_width=True) and new_graph.strip():
    #     st.session_state.graph_name = new_graph.strip()
    #     st.session_state["schema"] = None  # Reset schema cache
    #     st.toast(f"Active graph: {new_graph.strip()}", icon="🚀")
    #     st.rerun()

    st.divider()

    # --- Chat Sessions Manager ---
    st.markdown("### 💬 Chat Sessions")
    
    def refresh_sessions():
        try:
            res = api_get("/sessions")
            if res.status_code == 200:
                st.session_state["sessions"] = res.json()
        except Exception:
            pass

    if not st.session_state["sessions"]:
        refresh_sessions()

    sessions_list = st.session_state["sessions"]
    session_ids = [s["session_id"] for s in sessions_list]
    session_titles = {s["session_id"]: s["title"] for s in sessions_list}

    if st.session_state["session_id"] not in session_ids:
        session_ids.append(st.session_state["session_id"])
        session_titles[st.session_state["session_id"]] = "Current Chat"

    selected_sess_id = st.selectbox(
        "Select Conversation",
        options=session_ids,
        format_func=lambda x: session_titles.get(x, f"Chat {x[:8]}"),
        index=session_ids.index(st.session_state["session_id"])
    )

    if selected_sess_id != st.session_state["session_id"]:
        st.session_state["session_id"] = selected_sess_id
        try:
            msgs_res = api_get(f"/sessions/{selected_sess_id}/messages")
            if msgs_res.status_code == 200:
                st.session_state["messages"] = msgs_res.json()
            else:
                st.session_state["messages"] = []
        except Exception:
            st.session_state["messages"] = []
        st.session_state["last_graph"] = {"nodes": [], "edges": []}
        st.rerun()

    cols = st.columns(2)
    with cols[0]:
        if st.button("New Chat", use_container_width=True):
            st.session_state["session_id"] = str(uuid4())
            st.session_state["messages"] = []
            st.session_state["last_graph"] = {"nodes": [], "edges": []}
            refresh_sessions()
            st.rerun()
    with cols[1]:
        if st.button("Delete Chat", use_container_width=True):
            try:
                requests.delete(f"{backend_url().rstrip('/')}/sessions/{st.session_state['session_id']}", timeout=10)
            except Exception:
                pass
            st.session_state["session_id"] = str(uuid4())
            st.session_state["messages"] = []
            st.session_state["last_graph"] = {"nodes": [], "edges": []}
            refresh_sessions()
            st.rerun()

    st.divider()
    
    # Ingestion Panel
    # st.markdown("### 📥 Ingestion Configuration")
    # st.toggle(
    #     "Use local LLM for entity extraction",
    #     key="use_local_llm",
    #     help="Enable LLM-based entity and relationship extraction during ingestion (requires Ollama)",
    # )
    # uploads = st.file_uploader(
    #     "Upload supported files",
    #     type=SUPPORTED_EXTENSIONS,
    #     accept_multiple_files=True,
    #     help="Supported: CSV, JSON, PDF, EPUB, AZW3, DOCX, PPTX, XLSX, MD, HTML, XML",
    # )
    # if st.button("Send to backend", type="primary", use_container_width=True, disabled=not uploads):
    #     files = []
    #     for upload in uploads or []:
    #         upload.seek(0)
    #         files.append(("files", (upload.name, upload.getvalue(), upload.type or "application/octet-stream")))
    #     if files:
    #         with st.status("Ingesting documents...", expanded=True) as status:
    #             try:
    #                 upload_url = f"/upload?graph_name={st.session_state.graph_name}&use_local_llm={str(st.session_state.get('use_local_llm', True)).lower()}"
    #                 response = api_post(upload_url, files=files)
    #                 response.raise_for_status()
    #                 data = response.json()
    #                 for item in data.get("items", []):
    #                     st.write(f"**{item['filename']}** — {item['status']}: {item['detail']}")
    #                 st.toast(f"Ingested {data.get('total_nodes', 0)} nodes and {data.get('total_edges', 0)} edges", icon="✅")
    #                 st.session_state["schema"] = None
    #                 status.update(label="Ingestion complete", state="complete")
    #             except Exception as exc:
    #                 st.error(f"Ingestion failed: {exc}")
    #                 status.update(label="Ingestion failed", state="error")
    #
    # st.divider()
    if st.button("Refresh graph schema", use_container_width=True):
        try:
            schema = api_get(f"/graph-schema?graph_name={st.session_state.graph_name}").json()
            st.session_state["schema"] = schema
            st.toast("Schema refreshed", icon="🧭")
        except Exception as exc:
            st.error(f"Schema refresh failed: {exc}")


# --- Main Application Layout ---
st.markdown('<h1 class="premium-title">Agentic Graph Rag</h1>', unsafe_allow_html=True)
st.markdown(
    f'<p class="premium-subtitle">Dynamic GraphRAG ingestion & query interface. Active Graph: <b>{st.session_state.graph_name}</b></p>',
    unsafe_allow_html=True,
)

main_tab, schema_tab = st.tabs(["💬 Chat", "📋 Schema Explorer"])

with main_tab:
    chat_col, preview_col = st.columns([0.7, 0.3], gap="large")
    with chat_col:
        messages_container = st.container(height=600)
        with messages_container:
            for message in st.session_state["messages"]:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])
                    
        prompt = st.chat_input("Ask about the ingested graph...")
        if prompt:
            st.session_state["messages"].append({"role": "user", "content": prompt})
            with messages_container:
                with st.chat_message("user"):
                    st.markdown(prompt)
                with st.chat_message("assistant"):
                    with st.status("Agent thinking...", expanded=True) as status:
                        try:
                            # Stream response via SSE
                            response = requests.post(
                                f"{backend_url().rstrip('/')}/query?graph_name={st.session_state.graph_name}",
                                json={"question": prompt, "session_id": st.session_state["session_id"]},
                                stream=True,
                                timeout=120
                            )
                            response.raise_for_status()
                            
                            final_answer = ""
                            cypher_queries = []
                            
                            for line in response.iter_lines():
                                if not line:
                                    continue
                                line_str = line.decode('utf-8')
                                if line_str.startswith("data: "):
                                    event = json.loads(line_str[6:])
                                    ev_type = event.get("type")
                                    ev_content = event.get("content")
                                    
                                    if ev_type == "thought":
                                        st.write(f"💭 **Thought:** {ev_content}")
                                    elif ev_type == "tool_start":
                                        t_name = event.get("name")
                                        t_input = event.get("input", {})
                                        st.write(f"🔧 **Running tool:** `{t_name}`")
                                        if t_name == "execute_cypher" and "query" in t_input:
                                            cypher_queries.append(t_input["query"])
                                            st.code(t_input["query"], language="cypher")
                                    elif ev_type == "tool_output":
                                        t_name = event.get("name")
                                        st.write(f"📥 *Tool outputs received.*")
                                    elif ev_type == "final_answer":
                                        final_answer = ev_content
                                        status.update(label="Agent reasoning complete", state="complete")
                                    elif ev_type == "graph":
                                        st.session_state["last_graph"] = ev_content
                                    elif ev_type == "error":
                                        st.error(f"Error: {ev_content}")
                                        status.update(label="Agent failed", state="error")
                            
                            if final_answer:
                                st.markdown(final_answer)
                                if cypher_queries:
                                    with st.expander("Executed Cypher Queries"):
                                        for q in cypher_queries:
                                            st.code(q, language="cypher")
                                st.session_state["messages"].append({"role": "assistant", "content": final_answer})
                                
                                # If this is the first assistant message, autolabel the session
                                if len(st.session_state["messages"]) <= 2:
                                    try:
                                        requests.post(f"{backend_url().rstrip('/')}/sessions/{st.session_state['session_id']}/autolabel", timeout=10)
                                        refresh_sessions()
                                    except Exception:
                                        pass
                                st.rerun()
                        except Exception as exc:
                            st.error(f"Query failed: {exc}")
                            status.update(label="Query failed", state="error")
    with preview_col:
        st.subheader("Session Stats")
        st.write(f"**Messages:** {len(st.session_state['messages'])}")
        st.write(f"**Retrieved Nodes:** {len(st.session_state['last_graph'].get('nodes', []))}")
        st.write(f"**Retrieved Edges:** {len(st.session_state['last_graph'].get('edges', []))}")

with schema_tab:
    st.subheader("Database Schema Definitions")
    try:
        schema = st.session_state.get("schema")
        if not schema:
            schema = api_get(f"/graph-schema?graph_name={st.session_state.graph_name}").json()
            st.session_state["schema"] = schema
        st.json(schema)
    except Exception as exc:
        st.error(f"Unable to load schema: {exc}")
