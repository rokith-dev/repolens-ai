"""Typed state, limits, and execution metadata schemas for the RepoLens agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from rag_engine.retrieval import RetrievalCandidate

TerminationReason = Literal[
    "sufficient_evidence",
    "max_iterations",
    "max_tool_calls",
    "timeout",
    "repeated_tool_call",
    "insufficient_evidence",
    "service_error",
]


@dataclass(frozen=True)
class AgentLimits:
    """Hard execution limits enforced in Python code (never prompt-only)."""

    max_iterations: int = 5
    max_tool_calls: int = 8
    max_execution_seconds: float = 60.0
    max_results_per_tool: int = 10
    max_graph_depth: int = 2
    max_evidence_items: int = 16


@dataclass(frozen=True)
class ToolExecutionRecord:
    """Operational trace entry for a single allowlisted tool execution."""

    step_index: int
    tool_name: str
    arguments: dict[str, Any]
    status: Literal["ok", "error", "skipped"]
    duration_ms: float
    evidence_count: int
    error_message: str | None = None
    summary: str = ""


@dataclass(frozen=True)
class AgentRunResult:
    """Structured result returned by ``RepoLensAgent.run``."""

    run_id: str
    repository_id: str
    session_id: str | None
    question: str
    task_type: str
    answer: str
    citations: list[Any]
    invalid_citation_ids: list[str]
    retrieved_count: int
    insufficient_context: bool
    model_name: str
    response_time_seconds: float
    termination_reason: str
    iteration_count: int
    tool_call_count: int
    tool_steps: list[ToolExecutionRecord] = field(default_factory=list)
    retrieval_metadata: Any = None


class AgentState(TypedDict, total=False):
    """Typed LangGraph state shared across workflow nodes."""

    run_id: str
    repository_id: str
    session_id: str | None
    question: str
    conversation_context: str
    file_path_filter: str | None
    language_filter: str | None
    task_type: str
    planned_tools: list[dict[str, Any]]
    next_tool: dict[str, Any] | None
    seen_calls: list[str]
    tool_steps: list[ToolExecutionRecord]
    collected_evidence: list[RetrievalCandidate]
    architecture_summary: dict[str, Any] | None
    impact_summary: dict[str, Any] | None
    evidence_sufficient: bool
    iteration_count: int
    tool_call_count: int
    started_at: float
    termination_reason: str
    errors: list[str]
    final_answer: str
    citations: list[Any]
    invalid_citation_ids: list[str]
    insufficient_context: bool
    model_name: str
    retrieval_metadata: Any
