from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, description="Natural language question about the graph")
    session_id: str = Field(default="default", description="Conversation session ID")


class NodeOut(BaseModel):
    id: str
    label: str
    properties: dict[str, Any] = Field(default_factory=dict)


class EdgeOut(BaseModel):
    id: str
    source: str
    target: str
    type: str
    properties: dict[str, Any] = Field(default_factory=dict)


class GraphResponse(BaseModel):
    nodes: list[NodeOut] = Field(default_factory=list)
    edges: list[EdgeOut] = Field(default_factory=list)


class QueryResponse(BaseModel):
    question: str
    answer: str
    cypher: str
    graph: GraphResponse
    matched_terms: list[str] = Field(default_factory=list)
    source_files: list[str] = Field(default_factory=list)


class UploadItemResponse(BaseModel):
    filename: str
    status: str
    detail: str
    nodes_created: int = 0
    edges_created: int = 0


class UploadResponse(BaseModel):
    items: list[UploadItemResponse] = Field(default_factory=list)
    total_nodes: int = 0
    total_edges: int = 0


class ConfigResponse(BaseModel):
    llm_provider: str
    llm_model: str
    llm_extraction: bool
    supported_extensions: list[str] = Field(default_factory=list)


class LLMConfigRequest(BaseModel):
    provider: str = Field(..., description="ollama | openai | anthropic | openai_compatible")
    model: str = Field(..., min_length=1)
    api_key: str | None = Field(default=None, description="Omit to keep the current key")
    base_url: str | None = Field(default=None, description="Omit to keep/use the provider default")


class LLMStatusResponse(BaseModel):
    provider: str
    model: str
    base_url: str | None = None
    has_api_key: bool = False
    supported_providers: list[str] = Field(default_factory=list)
    ollama_models: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    backend: str
    datastore: str
    datastore_connected: bool


class SchemaResponse(BaseModel):
    labels: list[str] = Field(default_factory=list)
    relationship_types: list[str] = Field(default_factory=list)
    property_keys: list[str] = Field(default_factory=list)
    node_count: int = 0
    edge_count: int = 0


@dataclass(slots=True)
class GraphNode:
    id: str
    label: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GraphEdge:
    id: str
    source: str
    target: str
    type: str
    properties: dict[str, Any] = field(default_factory=dict)

