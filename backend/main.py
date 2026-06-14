import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend.core.config import get_settings
from backend.models import HealthResponse, QueryRequest, SchemaResponse, UploadItemResponse, UploadResponse
from backend.services.agent import AgentEngine
from backend.services.graph_store import GraphStore
from backend.services.ingestion import ingest_file, is_supported
from backend.services.llm_extractor import LLMExtractor
from backend.services.memory import MemoryManager

logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.uploads_path.mkdir(parents=True, exist_ok=True)
    app.state.graph_store = GraphStore(settings.falkordb_url, use_falkordb=settings.use_falkordb)
    app.state.memory_manager = MemoryManager()
    app.state.agent_engine = AgentEngine()

    if settings.use_local_llm:
        app.state.llm_extractor = LLMExtractor(ollama_url=settings.llm_url, model=settings.llm_model)
    else:
        app.state.llm_extractor = None

    yield  # The application runs and processes requests here

    # --- Shutdown Logic (Optional) ---
    # Add any cleanup tasks here if needed

app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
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


@app.post("/upload", response_model=UploadResponse)
async def upload(
    files: list[UploadFile] = File(...),
    use_local_llm: bool = True,
    graph_name: str = "graph_rag",
    graph: GraphStore = Depends(get_graph_store),
) -> UploadResponse:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    items: list[UploadItemResponse] = []
    total_nodes = 0
    total_edges = 0

    # Get LLM extractor if enabled and available
    llm_extractor = None
    if use_local_llm:
        llm_extractor = getattr(app.state, "llm_extractor", None)

    with TemporaryDirectory(dir=str(settings.uploads_path)) as temp_dir:
        temp_root = Path(temp_dir)
        for upload in files:
            original_name = Path(upload.filename or "uploaded-file").name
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
            data = await upload.read()
            tmp_path.write_bytes(data)
            try:
                result = ingest_file(graph, tmp_path, original_name, llm_extractor=llm_extractor, graph_name=graph_name)
                items.append(UploadItemResponse(**result))
                total_nodes += result["nodes_created"]
                total_edges += result["edges_created"]
            except Exception as exc:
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
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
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
    memory_mgr: MemoryManager = Depends(get_memory_manager)
):
    memory = memory_mgr.get_memory(session_id)
    return memory.get_messages()


@app.post("/sessions/{session_id}/autolabel")
def autolabel_session(
    session_id: str,
    memory_mgr: MemoryManager = Depends(get_memory_manager)
):
    memory = memory_mgr.get_memory(session_id)
    messages = memory.get_messages()
    if not messages:
        return {"title": memory.get_title()}

    # Call the LLM to get a 3-4 word title based on the first question
    from backend.core.llm_client import get_llm_client
    try:
        client, model = get_llm_client()
        first_question = messages[0]["content"]
        prompt = (
            "Generate an extremely short 3-4 word title for a chat conversation "
            f"that started with this question: '{first_question}'. "
            "Do not explain, do not use quotes, do not use markdown. Return ONLY the title text."
        )
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_completion_tokens=15,
            temperature=1.0
        )
        title = response.choices[0].message.content or ""
        title = title.strip().strip('"').strip("'")
        if title:
            memory.set_title(title)
            return {"title": title}
    except Exception as e:
        logger.warning("Failed to autolabel session: %s", e)

    return {"title": memory.get_title()}


@app.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    memory_mgr: MemoryManager = Depends(get_memory_manager)
):
    memory_mgr.delete_session(session_id)
    return {"status": "ok"}


@app.get("/graph-schema", response_model=SchemaResponse)
def graph_schema(
    graph_name: str = "graph_rag",
    graph: GraphStore = Depends(get_graph_store),
) -> SchemaResponse:
    return SchemaResponse(**graph.schema(graph_name=graph_name))


@app.get("/graphs")
def list_graphs(graph: GraphStore = Depends(get_graph_store)) -> list[str]:
    return graph.list_graphs()

