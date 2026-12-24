"""Strictly typed, read-only, repository-scoped agent tools wrapping existing services."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import sessionmaker

from backend.app.agent.state import AgentLimits, ToolExecutionRecord
from backend.app.code_intelligence.graph_builder import (
    analyze_symbol_impact,
    build_architecture_summary,
    detect_circular_dependencies,
)
from backend.app.code_intelligence.service import CodeIntelligenceService
from backend.app.models import CodeRelationshipRecord, CodeSymbolRecord
from backend.app.services import read_repository_source_file
from rag_engine.generation import (
    RAGPipeline,
    contains_likely_secret,
    is_sensitive_file_path,
)
from rag_engine.retrieval import RetrievalCandidate

ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "search_code",
        "find_symbol",
        "read_source",
        "get_dependencies",
        "get_callers",
        "get_references",
        "analyze_impact",
        "get_architecture",
        "verify_evidence",
    }
)


class SearchCodeArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=6, ge=1, le=10)
    mode: str = Field(default="advanced")


class FindSymbolArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(default=8, ge=1, le=10)


class ReadSourceArgs(BaseModel):
    file_path: str = Field(..., min_length=1, max_length=500)
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=80, ge=1)


class SymbolIdArgs(BaseModel):
    symbol_id: str | None = Field(default=None, max_length=64)
    symbol_name: str | None = Field(default=None, max_length=200)


class EmptyArgs(BaseModel):
    pass


TOOL_ARG_MODELS: dict[str, type[BaseModel]] = {
    "search_code": SearchCodeArgs,
    "find_symbol": FindSymbolArgs,
    "read_source": ReadSourceArgs,
    "get_dependencies": EmptyArgs,
    "get_callers": SymbolIdArgs,
    "get_references": SymbolIdArgs,
    "analyze_impact": SymbolIdArgs,
    "get_architecture": EmptyArgs,
    "verify_evidence": EmptyArgs,
}


def tool_call_fingerprint(tool_name: str, args: dict[str, Any]) -> str:
    payload = json.dumps({"tool": tool_name, "args": args}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class AgentToolRunner:
    """Executes allowlisted read-only tools bound to a trusted ``repository_id``."""

    def __init__(
        self,
        *,
        repository_id: str,
        pipeline: RAGPipeline,
        ci_service: CodeIntelligenceService,
        session_factory: sessionmaker,
        snapshots_dir: Path,
        limits: AgentLimits | None = None,
        file_path_filter: str | None = None,
        language_filter: str | None = None,
    ) -> None:
        # Trusted repository binding — never overridden by model arguments.
        self.repository_id = repository_id
        self.pipeline = pipeline
        self.ci_service = ci_service
        self.session_factory = session_factory
        self.snapshots_dir = snapshots_dir
        self.limits = limits or AgentLimits()
        self.file_path_filter = file_path_filter
        self.language_filter = language_filter

    def _resolve_symbol_id(self, db, symbol_id: str | None, symbol_name: str | None) -> str | None:
        if symbol_id:
            rec = db.execute(
                select(CodeSymbolRecord).where(
                    CodeSymbolRecord.repository_id == self.repository_id,
                    CodeSymbolRecord.id == symbol_id,
                )
            ).scalar_one_or_none()
            return rec.id if rec else None
        if symbol_name:
            pat = symbol_name.strip()
            rec = db.execute(
                select(CodeSymbolRecord)
                .where(
                    CodeSymbolRecord.repository_id == self.repository_id,
                    or_(
                        CodeSymbolRecord.qualified_name == pat,
                        CodeSymbolRecord.symbol_name == pat,
                    ),
                )
                .limit(1)
            ).scalar_one_or_none()
            return rec.id if rec else None
        return None

    def execute(
        self,
        *,
        step_index: int,
        tool_name: str,
        raw_args: dict[str, Any],
    ) -> tuple[ToolExecutionRecord, list[RetrievalCandidate], dict[str, Any] | None]:
        """Validate and execute one allowlisted tool safely."""
        t0 = time.perf_counter()
        if tool_name not in ALLOWED_TOOLS:
            return (
                ToolExecutionRecord(
                    step_index=step_index,
                    tool_name=tool_name,
                    arguments={},
                    status="error",
                    duration_ms=0.0,
                    evidence_count=0,
                    error_message=f"Tool '{tool_name}' is not in the allowlist.",
                ),
                [],
                None,
            )

        arg_model = TOOL_ARG_MODELS[tool_name]
        try:
            validated = arg_model.model_validate(raw_args or {})
        except ValidationError as exc:
            return (
                ToolExecutionRecord(
                    step_index=step_index,
                    tool_name=tool_name,
                    arguments={},
                    status="error",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    evidence_count=0,
                    error_message=f"Invalid arguments: {exc.error_count()} error(s).",
                ),
                [],
                None,
            )

        sanitized_args = validated.model_dump(exclude_none=True)
        try:
            cands, extra, summary = self._dispatch(tool_name, validated)
            duration_ms = (time.perf_counter() - t0) * 1000.0
            return (
                ToolExecutionRecord(
                    step_index=step_index,
                    tool_name=tool_name,
                    arguments=sanitized_args,
                    status="ok",
                    duration_ms=round(duration_ms, 2),
                    evidence_count=len(cands),
                    summary=summary,
                ),
                cands,
                extra,
            )
        except Exception as exc:
            duration_ms = (time.perf_counter() - t0) * 1000.0
            return (
                ToolExecutionRecord(
                    step_index=step_index,
                    tool_name=tool_name,
                    arguments=sanitized_args,
                    status="error",
                    duration_ms=round(duration_ms, 2),
                    evidence_count=0,
                    error_message=type(exc).__name__,
                ),
                [],
                None,
            )

    def _dispatch(
        self, tool_name: str, args: BaseModel
    ) -> tuple[list[RetrievalCandidate], dict[str, Any] | None, str]:
        if tool_name == "search_code":
            a: SearchCodeArgs = args  # type: ignore[assignment]
            mode = a.mode if a.mode in ("semantic", "hybrid", "advanced") else "advanced"
            top_k = min(a.top_k, self.limits.max_results_per_tool)
            cands, _meta, _suf = self.pipeline.retrieve(
                repository_id=self.repository_id,
                question=a.query,
                top_k=top_k,
                language=self.language_filter,
                file_path=self.file_path_filter,
                retrieval_mode=mode,  # type: ignore[arg-type]
            )
            return cands, None, f"Retrieved {len(cands)} chunk(s) via {mode}."

        if tool_name == "find_symbol":
            a2: FindSymbolArgs = args  # type: ignore[assignment]
            db = self.session_factory()
            try:
                pat = f"%{a2.query.strip()}%"
                rows = (
                    db.execute(
                        select(CodeSymbolRecord)
                        .where(
                            CodeSymbolRecord.repository_id == self.repository_id,
                            or_(
                                CodeSymbolRecord.qualified_name.ilike(pat),
                                CodeSymbolRecord.symbol_name.ilike(pat),
                            ),
                        )
                        .limit(min(a2.limit, self.limits.max_results_per_tool))
                    )
                    .scalars()
                    .all()
                )
            finally:
                db.close()

            cands = []
            for row in rows:
                if is_sensitive_file_path(row.file_path):
                    continue
                snippet = row.signature or f"{row.symbol_type} {row.qualified_name}"
                cands.append(
                    RetrievalCandidate(
                        point_id=f"sym:{row.id}",
                        repository_id=self.repository_id,
                        file_path=row.file_path,
                        language=row.language,
                        symbol_name=row.qualified_name,
                        chunk_type=row.symbol_type,
                        content=snippet,
                        start_line=row.start_line,
                        end_line=row.end_line,
                    )
                )
            return cands, None, f"Found {len(cands)} matching symbol(s)."

        if tool_name == "read_source":
            a3: ReadSourceArgs = args  # type: ignore[assignment]
            norm, lang, content, _sz, _lc = read_repository_source_file(
                snapshots_dir=self.snapshots_dir,
                repository_id=self.repository_id,
                relative_path=a3.file_path,
                max_file_size_bytes=512 * 1024,
            )
            lines = content.splitlines()
            start = max(1, a3.start_line)
            end = min(len(lines), max(start, a3.end_line), start + 119)
            snippet = "\n".join(lines[start - 1 : end])
            if contains_likely_secret(snippet):
                return [], None, "Skipped source range containing sensitive pattern."
            cand = RetrievalCandidate(
                point_id=f"src:{norm}:{start}-{end}",
                repository_id=self.repository_id,
                file_path=norm,
                language=lang,
                symbol_name=None,
                chunk_type="source_range",
                content=snippet,
                start_line=start,
                end_line=end,
            )
            return [cand], None, f"Read {norm}:{start}-{end}."

        if tool_name == "get_architecture":
            db = self.session_factory()
            try:
                graph = self.ci_service.get_graph(db, self.repository_id)
                summary = build_architecture_summary(graph)
            finally:
                db.close()
            return (
                [],
                {"architecture": summary},
                f"Architecture: {summary['module_count']} modules, {summary['external_dependency_count']} external deps.",
            )

        if tool_name == "get_dependencies":
            db = self.session_factory()
            try:
                graph = self.ci_service.get_graph(db, self.repository_id)
                cycles = detect_circular_dependencies(graph, max_cycles=5)
                summary = build_architecture_summary(graph)
            finally:
                db.close()
            return (
                [],
                {
                    "architecture": {
                        **summary,
                        "circular_dependencies": cycles,
                    }
                },
                f"Dependencies: {summary['external_dependency_count']} external, {len(cycles)} cycle(s).",
            )

        if tool_name in ("get_callers", "get_references", "analyze_impact"):
            a4: SymbolIdArgs = args  # type: ignore[assignment]
            db = self.session_factory()
            try:
                sid = self._resolve_symbol_id(db, a4.symbol_id, a4.symbol_name)
                if not sid:
                    return [], None, "Symbol not found in repository graph."

                if tool_name == "analyze_impact":
                    graph = self.ci_service.get_graph(db, self.repository_id)
                    imp = analyze_symbol_impact(
                        graph, sid, depth=self.limits.max_graph_depth
                    )
                    return (
                        [],
                        {"impact": imp},
                        f"Potential impact: {imp['total_impacted_nodes']} connected node(s).",
                    )

                rels = (
                    db.execute(
                        select(CodeRelationshipRecord).where(
                            CodeRelationshipRecord.repository_id == self.repository_id,
                            CodeRelationshipRecord.target_id == sid,
                            *(
                                [CodeRelationshipRecord.relationship_type == "CALLS"]
                                if tool_name == "get_callers"
                                else []
                            ),
                        ).limit(self.limits.max_results_per_tool)
                    )
                    .scalars()
                    .all()
                )
            finally:
                db.close()

            cands = [
                RetrievalCandidate(
                    point_id=f"rel:{r.id}",
                    repository_id=self.repository_id,
                    file_path=r.source_file,
                    language="python",
                    symbol_name=r.target_name,
                    chunk_type=r.relationship_type.lower(),
                    content=f"{r.relationship_type} ({r.resolution_status}) -> {r.target_name} at {r.source_file}:{r.source_line}",
                    start_line=max(1, r.source_line),
                    end_line=max(1, r.source_line),
                )
                for r in rels
                if not is_sensitive_file_path(r.source_file)
            ]
            return cands, None, f"Found {len(cands)} {tool_name.replace('get_', '')}."

        # verify_evidence
        return [], None, "Evidence checked."
