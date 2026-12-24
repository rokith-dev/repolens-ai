"""Chat Q&A and conversation history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.agent.graph import RepoLensAgent
from backend.app.agent.service import persist_agent_run
from backend.app.agent.tools import AgentToolRunner
from backend.app.code_intelligence.service import CodeIntelligenceService
from backend.app.database import get_db, get_session_factory
from backend.app.dependencies import get_code_intelligence_service, get_rag_pipeline, get_settings
from backend.app.models import ChatMessage, Repository
from backend.app.schemas import (
    AgentMetadataResponse,
    AgentStepResponse,
    ChatHistoryItem,
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    CitationResponse,
    RetrievalMetadataResponse,
)
from backend.app.services import get_or_create_chat_session, persist_chat_exchange
from rag_engine.generation import GroqServiceError, RAGPipeline, RAGResponse
from rag_engine.retrieval import VectorStoreError

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def ask_repository_question(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
    ci_service: CodeIntelligenceService = Depends(get_code_intelligence_service),
) -> ChatResponse:
    """Run grounded RAG Q&A for a repository and persist the exchange in MySQL."""
    repo = db.get(Repository, payload.repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{payload.repository_id}' not found.",
        )

    if repo.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository '{repo.id}' is not ready for chat (status: {repo.status}).",
        )

    try:
        session = get_or_create_chat_session(
            db,
            repository_id=repo.id,
            session_id=payload.session_id,
            first_question=payload.question,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    agent_meta: AgentMetadataResponse | None = None
    if payload.retrieval_mode == "agentic":
        recent_rows = (
            db.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.session_id == session.id,
                    ChatMessage.repository_id == repo.id,
                )
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
                .limit(3)
            )
            .scalars()
            .all()
        )
        conv_lines = [
            f"Q: {m.question[:300]}\nA: {m.answer[:300]}" for m in reversed(recent_rows)
        ]
        settings = get_settings()
        tool_runner = AgentToolRunner(
            repository_id=repo.id,
            pipeline=pipeline,
            ci_service=ci_service,
            session_factory=get_session_factory(),
            snapshots_dir=settings.snapshots_dir,
            file_path_filter=payload.file_path,
            language_filter=payload.language,
        )
        agent = RepoLensAgent(
            tool_runner=tool_runner,
            llm_client=getattr(pipeline, "llm_client", None),
        )
        try:
            agent_result = agent.run(
                question=payload.question,
                session_id=session.id,
                conversation_context="\n---\n".join(conv_lines),
                file_path_filter=payload.file_path,
                language_filter=payload.language,
            )
        except (GroqServiceError, VectorStoreError) as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

        persist_agent_run(db, agent_result)
        rag_response = RAGResponse(
            repository_id=repo.id,
            question=payload.question,
            answer=agent_result.answer,
            citations=agent_result.citations,
            invalid_citation_ids=agent_result.invalid_citation_ids,
            retrieved_count=agent_result.retrieved_count,
            insufficient_context=agent_result.insufficient_context,
            model_name=agent_result.model_name,
            response_time_seconds=agent_result.response_time_seconds,
            retrieval=agent_result.retrieval_metadata,
        )
        agent_meta = AgentMetadataResponse(
            run_id=agent_result.run_id,
            task_type=agent_result.task_type,
            termination_reason=agent_result.termination_reason,
            iteration_count=agent_result.iteration_count,
            tool_call_count=agent_result.tool_call_count,
            steps=[
                AgentStepResponse(
                    step_index=s.step_index,
                    tool_name=s.tool_name,
                    status=s.status,
                    duration_ms=s.duration_ms,
                    evidence_count=s.evidence_count,
                    summary=s.summary,
                    error_message=s.error_message,
                )
                for s in agent_result.tool_steps
            ],
        )
    else:
        graph_expander = (
            (
                lambda rid, files, syms: ci_service.expand_for_rag(
                    get_session_factory(), rid, files, syms
                )
            )
            if payload.use_graph_expansion
            else None
        )

        try:
            ask_kwargs = {
                "repository_id": repo.id,
                "question": payload.question,
                "top_k": payload.top_k,
                "similarity_threshold": payload.similarity_threshold,
                "language": payload.language,
                "file_path": payload.file_path,
                "retrieval_mode": payload.retrieval_mode,  # type: ignore[arg-type]
            }
            if graph_expander is not None:
                ask_kwargs["graph_expander"] = graph_expander
            rag_response = pipeline.ask(**ask_kwargs)
        except (GroqServiceError, VectorStoreError) as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc
        except ValueError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

    saved = persist_chat_exchange(
        db,
        session=session,
        repository_id=repo.id,
        question=payload.question,
        rag_response=rag_response,
    )

    citations = [
        CitationResponse(
            citation_id=c.citation_id,
            file_path=c.file_path,
            start_line=c.start_line,
            end_line=c.end_line,
            symbol_name=c.symbol_name,
            language=c.language,
            score=c.score,
            snippet=c.snippet,
            dense_score=getattr(c, "dense_score", None),
            bm25_score=getattr(c, "bm25_score", None),
            rrf_score=getattr(c, "rrf_score", None),
            rerank_score=getattr(c, "rerank_score", None),
        )
        for c in rag_response.citations
    ]
    raw_retrieval = getattr(rag_response, "retrieval", None)
    retrieval_meta = (
        RetrievalMetadataResponse(
            retrieval_mode=raw_retrieval.retrieval_mode,
            dense_candidates=raw_retrieval.dense_candidates,
            bm25_candidates=raw_retrieval.bm25_candidates,
            fused_candidates=raw_retrieval.fused_candidates,
            reranked_candidates=raw_retrieval.reranked_candidates,
            final_context_count=raw_retrieval.final_context_count,
            used_reranker=raw_retrieval.used_reranker,
            is_overview=raw_retrieval.is_overview,
            rewritten_queries=raw_retrieval.rewritten_queries,
            retrieval_latency_ms=raw_retrieval.retrieval_latency_ms,
            reranking_latency_ms=raw_retrieval.reranking_latency_ms,
            generation_latency_ms=raw_retrieval.generation_latency_ms,
            graph_expansion_used=getattr(raw_retrieval, "graph_expansion_used", False),
            graph_nodes_explored=getattr(raw_retrieval, "graph_nodes_explored", 0),
            graph_related_symbols=getattr(raw_retrieval, "graph_related_symbols", None),
            graph_extra_chunks=getattr(raw_retrieval, "graph_extra_chunks", 0),
            graph_latency_ms=getattr(raw_retrieval, "graph_latency_ms", 0.0),
        )
        if raw_retrieval is not None
        else None
    )
    return ChatResponse(
        message_id=saved.id,
        session_id=session.id,
        repository_id=repo.id,
        question=saved.question,
        answer=saved.answer,
        citations=citations,
        invalid_citation_ids=rag_response.invalid_citation_ids,
        retrieved_count=saved.retrieved_count,
        insufficient_context=saved.insufficient_context,
        model_name=saved.model_name,
        response_time_seconds=saved.response_time_seconds,
        created_at=saved.created_at,
        retrieval=retrieval_meta,
        agent=agent_meta,
    )


@router.get("/history", response_model=ChatHistoryResponse)
def get_chat_history(
    repository_id: str | None = Query(default=None, max_length=64),
    session_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ChatHistoryResponse:
    """Return persisted chat messages and citations with optional filtering."""
    conditions = []
    if repository_id:
        conditions.append(ChatMessage.repository_id == repository_id)
    if session_id:
        conditions.append(ChatMessage.session_id == session_id)

    count_stmt = select(func.count(ChatMessage.id))
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total = int(db.execute(count_stmt).scalar_one())

    stmt = (
        select(ChatMessage)
        .options(selectinload(ChatMessage.citations))
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if conditions:
        stmt = stmt.where(*conditions)

    messages = db.execute(stmt).scalars().all()
    items = [
        ChatHistoryItem(
            message_id=msg.id,
            session_id=msg.session_id,
            repository_id=msg.repository_id,
            question=msg.question,
            answer=msg.answer,
            citations=[
                CitationResponse(
                    citation_id=c.citation_id,
                    file_path=c.file_path,
                    start_line=c.start_line,
                    end_line=c.end_line,
                    symbol_name=c.symbol_name,
                    language=c.language,
                    score=c.score,
                    snippet=c.snippet,
                )
                for c in msg.citations
            ],
            retrieved_count=msg.retrieved_count,
            insufficient_context=msg.insufficient_context,
            model_name=msg.model_name,
            response_time_seconds=msg.response_time_seconds,
            created_at=msg.created_at,
        )
        for msg in messages
    ]
    return ChatHistoryResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )
