"""Pydantic request and response schemas for the RepoLens AI API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str
    app_name: str
    database_connected: bool
    qdrant_connected: bool


class GitHubRepositoryRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=1024, description="Public GitHub HTTPS URL.")
    name: str | None = Field(default=None, max_length=255)


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    source_type: str
    source_url: str
    status: str
    files_loaded: int
    files_skipped_sensitive: int
    chunks_created: int
    chunks_indexed: int
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class RepositoryListResponse(BaseModel):
    items: list[RepositoryResponse]
    total: int
    limit: int
    offset: int


class IndexingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    repository_id: str
    status: str
    files_loaded: int
    chunks_created: int
    chunks_indexed: int
    elapsed_seconds: float | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class RepositoryStatusResponse(BaseModel):
    repository_id: str
    status: str
    error_message: str | None = None
    latest_job: IndexingJobResponse | None = None


class RepositoryFilesResponse(BaseModel):
    repository_id: str
    total: int
    limit: int
    offset: int
    files: list[str]


class RepositoryFileContentResponse(BaseModel):
    repository_id: str
    file_path: str
    language: str
    content: str
    size_bytes: int
    line_count: int


class ActivityJobItem(BaseModel):
    id: int
    repository_id: str
    repository_name: str
    source_type: str
    status: str
    files_loaded: int
    chunks_created: int
    chunks_indexed: int
    elapsed_seconds: float | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class ActivityJobListResponse(BaseModel):
    items: list[ActivityJobItem]
    total: int
    limit: int
    offset: int


class DeleteRepositoryResponse(BaseModel):
    repository_id: str
    deleted_from_mysql: bool
    deleted_from_qdrant: bool
    warning: str | None = None


class CitationResponse(BaseModel):
    citation_id: str
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str | None = None
    language: str
    score: float
    snippet: str
    dense_score: float | None = None
    bm25_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None


class RetrievalMetadataResponse(BaseModel):
    retrieval_mode: str = "semantic"
    dense_candidates: int = 0
    bm25_candidates: int = 0
    fused_candidates: int = 0
    reranked_candidates: int = 0
    final_context_count: int = 0
    used_reranker: bool = False
    is_overview: bool = False
    rewritten_queries: list[str] | None = None
    retrieval_latency_ms: float = 0.0
    reranking_latency_ms: float = 0.0
    generation_latency_ms: float = 0.0
    graph_expansion_used: bool = False
    graph_nodes_explored: int = 0
    graph_related_symbols: list[str] | None = None
    graph_extra_chunks: int = 0
    graph_latency_ms: float = 0.0


class ChatRequest(BaseModel):
    repository_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(default=0.25, ge=-1.0, le=1.0)
    language: str | None = Field(default=None, max_length=64)
    file_path: str | None = Field(default=None, max_length=1024)
    retrieval_mode: str | None = Field(
        default=None,
        description="One of: semantic, hybrid, advanced, agentic.",
    )
    use_graph_expansion: bool = Field(default=False)


class AgentStepResponse(BaseModel):
    step_index: int
    tool_name: str
    status: str
    duration_ms: float
    evidence_count: int
    summary: str = ""
    error_message: str | None = None


class AgentMetadataResponse(BaseModel):
    run_id: str
    task_type: str
    termination_reason: str
    iteration_count: int
    tool_call_count: int
    steps: list[AgentStepResponse] = Field(default_factory=list)


class ChatResponse(BaseModel):
    message_id: int
    session_id: str
    repository_id: str
    question: str
    answer: str
    citations: list[CitationResponse]
    invalid_citation_ids: list[str] = Field(default_factory=list)
    retrieved_count: int
    insufficient_context: bool
    model_name: str
    response_time_seconds: float
    created_at: datetime
    retrieval: RetrievalMetadataResponse | None = None
    agent: AgentMetadataResponse | None = None


class ChatHistoryItem(BaseModel):
    message_id: int
    session_id: str
    repository_id: str
    question: str
    answer: str
    citations: list[CitationResponse]
    retrieved_count: int
    insufficient_context: bool
    model_name: str
    response_time_seconds: float
    created_at: datetime


class ChatHistoryResponse(BaseModel):
    items: list[ChatHistoryItem]
    total: int
    limit: int
    offset: int
