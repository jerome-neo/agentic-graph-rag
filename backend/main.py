import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend.core.config import get_settings
from backend.core.llm import LLMError
from backend.models import (
    ConfigResponse,
    HealthResponse,
    LLMConfigRequest,
    LLMStatusResponse,
    QueryRequest,
    SchemaResponse,
    UploadItemResponse,
    UploadResponse,
)
from backend.services.agent import AgentEngine
from backend.services.graph_store import GraphStore
from backend.services.ingestion import SUPPORTED_EXTENSIONS, ingest_file, is_supported
from backend.services.llm_extractor import LLMExtractor
from backend.services.llm_runtime import LLMRuntime
from backend.services.memory import InMemoryMemory, MemoryManager

logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.uploads_path.mkdir(parents=True, exist_ok=True)
    llm_runtime = LLMRuntime()

    def summarize(text: str) -> str:
        return llm_runtime.summarize(text)

    app.state.llm_runtime = llm_runtime
    app.state.graph_store = GraphStore(settings.falkordb_url, use_falkordb=settings.use_falkordb)
    app.state.memory_manager = MemoryManager(summarizer=summarize)
    app.state.agent_engine = AgentEngine(runtime=llm_runtime)
    # The extractor resolves its LLM client lazily, so constructing it here is
    # safe even when no provider is reachable yet.
    app.state.llm_extractor = LLMExtractor(runtime=llm_runtime) if settings.llm_extraction else None
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Agentic GraphRAG backend: multi-format ingestion into FalkorDB "
    "and a tool-calling agent for natural-language graph queries.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allow_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_graph_store(request: Request) -> GraphStore:
    return request.app.state.graph_store


def get_memory_manager(request: Request) -> MemoryManager:
    return request.app.state.memory_manager


def get_agent_engine(request: Request) -> AgentEngine:
    return request.app.state.agent_engine


def get_llm_runtime(request: Request) -> LLMRuntime:
    return request.app.state.llm_runtime


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "graph-rag backend is running"}


@app.get("/health", response_model=HealthResponse)
def health(graph: GraphStore = Depends(get_graph_store)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        backend=settings.app_name,
        datastore=graph.backend_name,
        datastore_connected=graph.ping(),
    )


@app.get("/config", response_model=ConfigResponse)
def config(runtime: LLMRuntime = Depends(get_llm_runtime)) -> ConfigResponse:
    """Expose the active (non-secret) LLM configuration for the UI."""
    active = runtime.describe()
    return ConfigResponse(
        llm_provider=active["provider"],
        llm_model=active["model"],
        llm_extraction=settings.llm_extraction,
        supported_extensions=sorted(ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS),
    )


@app.get("/llm", response_model=LLMStatusResponse)
def llm_status(runtime: LLMRuntime = Depends(get_llm_runtime)) -> LLMStatusResponse:
    """Active LLM configuration plus models discoverable from Ollama."""
    return LLMStatusResponse(
        **runtime.describe(),
        ollama_models=runtime.list_ollama_models(),
    )


@app.post("/llm", response_model=LLMStatusResponse)
def llm_configure(
    payload: LLMConfigRequest,
    runtime: LLMRuntime = Depends(get_llm_runtime),
) -> LLMStatusResponse:
    """Switch the active provider/model at runtime — no restart required."""
    try:
        runtime.configure(
            provider=payload.provider,
            model=payload.model,
            api_key=payload.api_key,
            base_url=payload.base_url,
        )
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return LLMStatusResponse(
        **runtime.describe(),
        ollama_models=runtime.list_ollama_models(),
    )


@app.post("/upload", response_model=UploadResponse)
async def upload(
    request: Request,
    files: list[UploadFile] = File(...),
    graph_name: str = "graph_rag",
    ingest_mode: Literal["auto", "tabular", "document"] = "auto",
    llm_extraction: bool = True,
    graph: GraphStore = Depends(get_graph_store),
) -> UploadResponse:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    items: list[UploadItemResponse] = []
    total_nodes = 0
    total_edges = 0

    llm_extractor = request.app.state.llm_extractor if llm_extraction else None

    with TemporaryDirectory(dir=str(settings.uploads_path)) as temp_dir:
        temp_root = Path(temp_dir)
        for upload_item in files:
            original_name = Path(upload_item.filename or "uploaded-file").name
            if not is_supported(original_name):
                items.append(
                    UploadItemResponse(
                        filename=original_name,
                        status="skipped",
                        detail="Unsupported file type",
                    )
                )
                continue

            tmp_path = temp_root / f"{uuid4().hex}_{original_name}"
            data = await upload_item.read()
            tmp_path.write_bytes(data)
            try:
                result = ingest_file(
                    graph,
                    tmp_path,
                    original_name,
                    llm_extractor=llm_extractor,
                    graph_name=graph_name,
                    mode=ingest_mode,
                )
                items.append(UploadItemResponse(**result))
                total_nodes += result["nodes_created"]
                total_edges += result["edges_created"]
            except Exception as exc:
                logger.exception("Ingestion failed for %s", original_name)
                items.append(
                    UploadItemResponse(
                        filename=original_name,
                        status="error",
                        detail=str(exc),
                    )
                )

    return UploadResponse(items=items, total_nodes=total_nodes, total_edges=total_edges)


@app.post("/query")
async def query(
    payload: QueryRequest,
    graph_name: str = "graph_rag",
    graph: GraphStore = Depends(get_graph_store),
    memory_mgr: MemoryManager = Depends(get_memory_manager),
    agent: AgentEngine = Depends(get_agent_engine),
):
    memory = memory_mgr.get_memory(payload.session_id)

    def event_generator():
        try:
            for event in agent.run_generator(payload.question, graph, graph_name, memory):
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
        except Exception as e:
            logger.exception("Error in agent generator loop.")
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/sessions")
def list_sessions(memory_mgr: MemoryManager = Depends(get_memory_manager)):
    return memory_mgr.list_sessions()


@app.get("/sessions/{session_id}/messages")
def get_session_messages(
    session_id: str,
    memory_mgr: MemoryManager = Depends(get_memory_manager),
):
    memory = memory_mgr.get_memory(session_id)
    if isinstance(memory, InMemoryMemory):
        return memory.get_all_messages()
    return memory.get_messages()


@app.post("/sessions/{session_id}/autolabel")
def autolabel_session(
    session_id: str,
    memory_mgr: MemoryManager = Depends(get_memory_manager),
    runtime: LLMRuntime = Depends(get_llm_runtime),
):
    """Generate a short session title from the first question."""
    memory = memory_mgr.get_memory(session_id)
    messages = (
        memory.get_all_messages() if isinstance(memory, InMemoryMemory) else memory.get_messages()
    )
    if not messages:
        return {"title": memory.get_title()}

    try:
        client = runtime.client()
        first_question = messages[0]["content"]
        title = client.complete_text(
            "Generate an extremely short 3-4 word title for a chat conversation "
            f"that started with this question: '{first_question}'. "
            "Return ONLY the title text — no quotes, no markdown, no explanation.",
            max_tokens=1000,
        )
        title = title.strip().strip('"').strip("'")
        if title:
            memory.set_title(title[:60])
            return {"title": memory.get_title()}
    except Exception as e:
        logger.warning("Failed to autolabel session: %s", e)

    return {"title": memory.get_title()}


@app.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    memory_mgr: MemoryManager = Depends(get_memory_manager),
):
    memory_mgr.delete_session(session_id)
    return {"status": "ok"}


@app.get("/graph-schema", response_model=SchemaResponse)
def graph_schema(
    graph_name: str = "graph_rag",
    graph: GraphStore = Depends(get_graph_store),
) -> SchemaResponse:
    return SchemaResponse(**graph.schema(graph_name=graph_name))


@app.get("/graph-schema/detailed")
def graph_schema_detailed(
    graph_name: str = "graph_rag",
    graph: GraphStore = Depends(get_graph_store),
):
    """Rich schema view: properties per label and relationship patterns."""
    return graph.schema_for_llm(graph_name)


@app.get("/graphs")
def list_graphs(graph: GraphStore = Depends(get_graph_store)) -> list[str]:
    return graph.list_graphs()


@app.delete("/graphs/{graph_name}")
def delete_graph(
    graph_name: str,
    graph: GraphStore = Depends(get_graph_store),
):
    graph.clear(graph_name)
    return {"status": "ok", "graph": graph_name}
