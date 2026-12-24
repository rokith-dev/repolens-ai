"""Business-logic services coordinating MySQL persistence and the RAG pipeline."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import uuid
from collections.abc import Callable
from pathlib import Path, PurePosixPath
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
from rag_engine.generation import RAGPipeline, is_sensitive_file_path
from rag_engine.ingestion import RepositoryIngestionError
from rag_engine.parsers import detect_language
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


def _remove_readonly(func: Callable[..., Any], path: str, exc: BaseException) -> None:
    if isinstance(exc, PermissionError):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    else:
        raise exc


def _safe_rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onexc=_remove_readonly)


def read_repository_source_file(
    *,
    snapshots_dir: Path,
    repository_id: str,
    relative_path: str,
    max_file_size_bytes: int,
) -> tuple[str, str, str, int, int]:
    """Safely read a single indexed source file from the repository snapshot.

    Returns ``(normalized_path, language, content, size_bytes, line_count)``.
    Raises ``PermissionError`` for traversal/symlink/sensitive violations,
    ``FileNotFoundError`` when snapshot or file is absent, and ``ValueError``
    for binary or oversized files.
    """
    if not relative_path or "\x00" in relative_path:
        raise PermissionError("Invalid file path.")

    normalized = relative_path.replace("\\", "/").strip()
    if (
        normalized.startswith("/")
        or re.match(r"^[A-Za-z]:", normalized)
        or ".." in PurePosixPath(normalized).parts
    ):
        raise PermissionError("Path traversal is not permitted.")

    if is_sensitive_file_path(normalized):
        raise PermissionError("Access to sensitive files is denied.")

    snapshot_root = (snapshots_dir / repository_id).resolve()
    if not snapshot_root.exists() or not snapshot_root.is_dir():
        raise FileNotFoundError(
            "Full source snapshot is not available for this repository."
        )

    candidate = snapshot_root.joinpath(*PurePosixPath(normalized).parts)
    if candidate.is_symlink():
        raise PermissionError("Access to symbolic links is denied.")

    resolved = candidate.resolve()
    if not resolved.is_relative_to(snapshot_root):
        raise PermissionError("Resolved file path escapes repository root.")

    if not resolved.exists() or not resolved.is_file():
        raise FileNotFoundError(f"File '{normalized}' was not found in snapshot.")

    size_bytes = resolved.stat().st_size
    if size_bytes > max_file_size_bytes:
        raise ValueError(
            f"File exceeds the maximum readable size limit ({max_file_size_bytes} bytes)."
        )

    raw_bytes = resolved.read_bytes()
    if b"\x00" in raw_bytes:
        raise ValueError("Binary files cannot be displayed as source code.")

    try:
        content = raw_bytes.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise ValueError("File is not valid UTF-8 text.") from exc

    language = detect_language(normalized)
    line_count = len(content.splitlines()) if content else 0
    return normalized, language, content, size_bytes, line_count


def run_indexing_job(
    *,
    session_factory: sessionmaker[Session],
    pipeline: RAGPipeline,
    repository_id: str,
    job_id: int,
    source_type: str,
    source: str,
    cleanup_path: Path | None = None,
    snapshots_dir: Path | None = None,
) -> None:
    """Execute repository ingestion + indexing outside the async request loop.

    Opens its own database session so request-scoped sessions are never shared
    across threads. Always removes temporary upload files when finished.
    """
    db = session_factory()
    snapshot_dest: Path | None = None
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

        if snapshots_dir is not None:
            snapshots_dir.mkdir(parents=True, exist_ok=True)
            snapshot_dest = snapshots_dir / repository_id
            _safe_rmtree(snapshot_dest)

        if source_type == "github":
            loaded = pipeline.repository_loader.load_from_github(
                repo_url=source,
                destination_dir=snapshot_dest,
            )
        elif source_type == "zip":
            loaded = pipeline.repository_loader.load_from_zip(
                zip_path=source,
                destination_dir=snapshot_dest,
            )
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

        # Build code intelligence graph non-destructively after successful indexing.
        if snapshots_dir is not None:
            try:
                from backend.app.dependencies import get_code_intelligence_service

                get_code_intelligence_service().build_and_persist_graph(
                    db,
                    repository_id=repository_id,
                    snapshots_dir=snapshots_dir,
                )
            except Exception as graph_exc:
                logger.warning(
                    "Post-index graph build failed for repo %s: %s",
                    repository_id,
                    graph_exc,
                )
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
    snapshots_dir: Path | None = None,
) -> tuple[bool, bool, str | None]:
    """Delete repository vectors from Qdrant, local snapshot, and metadata from MySQL.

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

    try:
        pipeline.invalidate_repository_index(repo_id)
    except Exception:
        pass

    try:
        from backend.app.dependencies import get_code_intelligence_service

        get_code_intelligence_service().invalidate(repo_id)
    except Exception:
        pass

    if snapshots_dir is not None:
        try:
            _safe_rmtree(snapshots_dir / repo_id)
        except Exception:
            logger.warning("Failed to delete snapshot directory for repo %s", repo_id)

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
