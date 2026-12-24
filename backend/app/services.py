"""Business-logic services coordinating MySQL persistence and the RAG pipeline."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    ChatMessage,
    ChatSession,
    CitationRecord,
    IndexingJob,
    Repository,
    utcnow,
)
from rag_engine.generation import RAGPipeline
from rag_engine.ingestion import RepositoryIngestionError
from rag_engine.retrieval import VectorStoreError

logger = logging.getLogger(__name__)

_SAFE_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def make_repository_id(name: str) -> str:
    """Create a short, URL-safe unique repository identifier."""
    slug = _SAFE_SLUG_RE.sub("-", name.lower()).strip("-")[:32] or "repo"
    return f"{slug}-{uuid.uuid4().hex[:8]}"


def _sanitize_error(exc: Exception) -> str:
    """Convert internal errors into concise user-safe messages without credentials."""
    text = str(exc).strip()
    if len(text) > 500:
        text = text[:497] + "..."
    return text or type(exc).__name__


def create_repository_and_job(
    db: Session,
    *,
    name: str,
    source_type: str,
    source_url: str,
    repository_id: str | None = None,
) -> tuple[Repository, IndexingJob]:
    """Create a pending repository record and its initial indexing job."""
    repo_id = repository_id or make_repository_id(name)
    repo = Repository(
        id=repo_id,
        name=name[:255],
        source_type=source_type,
        source_url=source_url[:1024],
        status="pending",
    )
    job = IndexingJob(
        repository_id=repo_id,
        status="pending",
    )
    db.add(repo)
    db.add(job)
    db.commit()
    db.refresh(repo)
    db.refresh(job)
    return repo, job


def find_repository_by_source(
    db: Session,
    *,
    source_type: str,
    source_url: str,
) -> Repository | None:
    """Check if a repository with the same source type and URL already exists."""
    stmt = select(Repository).where(
        Repository.source_type == source_type,
        Repository.source_url == source_url,
    )
    return db.execute(stmt).scalar_one_or_none()


def run_indexing_job(
    *,
    session_factory: sessionmaker[Session],
    pipeline: RAGPipeline,
    repository_id: str,
    job_id: int,
    source_type: str,
    source: str,
    cleanup_path: Path | None = None,
) -> None:
    """Execute repository ingestion + indexing outside the async request loop.

    Opens its own database session so request-scoped sessions are never shared
    across threads. Always removes temporary upload files when finished.
    """
    db = session_factory()
    try:
        repo = db.get(Repository, repository_id)
        job = db.get(IndexingJob, job_id)
        if repo is None or job is None:
            return

        repo.status = "processing"
        repo.error_message = None
        job.status = "processing"
        job.started_at = utcnow()
        job.error_message = None
        db.commit()

        if source_type == "github":
            loaded = pipeline.repository_loader.load_from_github(repo_url=source)
        elif source_type == "zip":
            loaded = pipeline.repository_loader.load_from_zip(zip_path=source)
        else:
            raise ValueError(f"Unsupported source_type: {source_type}")

        stats = pipeline.index_loaded_repository(
            repository_id=repository_id,
            loaded_repo=loaded,
        )
        file_paths = sorted({f.relative_path for f in loaded.files})

        repo.status = "completed"
        repo.files_loaded = stats.files_loaded
        repo.files_skipped_sensitive = stats.files_skipped_sensitive
        repo.chunks_created = stats.chunks_created
        repo.chunks_indexed = stats.chunks_indexed
        repo.file_paths_json = json.dumps(file_paths)
        repo.error_message = None
        repo.updated_at = utcnow()

        job.status = "completed"
        job.files_loaded = stats.files_loaded
        job.chunks_created = stats.chunks_created
        job.chunks_indexed = stats.chunks_indexed
        job.elapsed_seconds = stats.elapsed_seconds
        job.completed_at = utcnow()
        db.commit()
    except (RepositoryIngestionError, VectorStoreError, ValueError) as exc:
        logger.warning("Indexing failed for repo %s: %s", repository_id, exc)
        _mark_indexing_failed(db, repository_id, job_id, _sanitize_error(exc))
    except Exception:
        logger.exception("Unexpected indexing failure for repo %s", repository_id)
        _mark_indexing_failed(
            db,
            repository_id,
            job_id,
            "Repository indexing failed due to an internal error.",
        )
    finally:
        db.close()
        if cleanup_path is not None:
            try:
                cleanup_path.unlink(missing_ok=True)
            except OSError:
                pass


def _mark_indexing_failed(
    db: Session,
    repository_id: str,
    job_id: int,
    message: str,
) -> None:
    """Persist failed state for both repository and indexing job."""
    try:
        db.rollback()
        repo = db.get(Repository, repository_id)
        job = db.get(IndexingJob, job_id)
        now = utcnow()
        if repo is not None:
            repo.status = "failed"
            repo.error_message = message
            repo.updated_at = now
        if job is not None:
            job.status = "failed"
            job.error_message = message
            job.completed_at = now
        db.commit()
    except Exception:
        db.rollback()


def delete_repository_with_cleanup(
    db: Session,
    *,
    repository: Repository,
    pipeline: RAGPipeline,
) -> tuple[bool, bool, str | None]:
    """Delete repository vectors from Qdrant and metadata from MySQL.

    Reports partial failure safely if Qdrant cleanup fails.
    """
    repo_id = repository.id
    qdrant_deleted = True
    warning: str | None = None

    try:
        pipeline.vector_store.delete_repository(repo_id)
    except Exception:
        qdrant_deleted = False
        warning = (
            "Repository record was deleted from MySQL, but vector cleanup "
            "in Qdrant failed."
        )
        logger.warning("Failed to delete Qdrant vectors for repo %s", repo_id)

    db.delete(repository)
    db.commit()
    return True, qdrant_deleted, warning


def get_or_create_chat_session(
    db: Session,
    *,
    repository_id: str,
    session_id: str | None,
    first_question: str,
) -> ChatSession:
    """Fetch an existing chat session scoped to ``repository_id`` or create one."""
    if session_id:
        existing = db.get(ChatSession, session_id)
        if existing is not None:
            if existing.repository_id != repository_id:
                raise ValueError("Chat session does not belong to the specified repository.")
            existing.updated_at = utcnow()
            return existing
        new_session_id = session_id
    else:
        new_session_id = uuid.uuid4().hex

    session = ChatSession(
        id=new_session_id,
        repository_id=repository_id,
        title=first_question.strip()[:120] or "New Chat",
    )
    db.add(session)
    db.flush()
    return session


def persist_chat_exchange(
    db: Session,
    *,
    session: ChatSession,
    repository_id: str,
    question: str,
    rag_response: Any,
) -> ChatMessage:
    """Save a chat message and its verified citations to MySQL."""
    message = ChatMessage(
        session_id=session.id,
        repository_id=repository_id,
        question=question.strip(),
        answer=rag_response.answer,
        model_name=rag_response.model_name,
        retrieved_count=rag_response.retrieved_count,
        insufficient_context=rag_response.insufficient_context,
        response_time_seconds=rag_response.response_time_seconds,
    )
    db.add(message)
    db.flush()

    for citation in rag_response.citations:
        db.add(
            CitationRecord(
                message_id=message.id,
                citation_id=citation.citation_id,
                file_path=citation.file_path,
                start_line=citation.start_line,
                end_line=citation.end_line,
                symbol_name=citation.symbol_name,
                language=citation.language,
                score=citation.score,
                snippet=citation.snippet,
            )
        )

    session.updated_at = utcnow()
    db.commit()
    db.refresh(message)
    return message


def list_repositories(
    db: Session,
    *,
    limit: int,
    offset: int,
) -> tuple[list[Repository], int]:
    """Return paginated repositories and total count."""
    total = int(db.execute(select(func.count(Repository.id))).scalar_one())
    stmt = (
        select(Repository)
        .order_by(Repository.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.execute(stmt).scalars().all())
    return items, total


def parse_file_paths(file_paths_json: str) -> list[str]:
    """Safely decode stored repository file paths JSON."""
    try:
        parsed = json.loads(file_paths_json)
        if isinstance(parsed, list):
            return [str(p) for p in parsed]
    except Exception:
        pass
    return []
