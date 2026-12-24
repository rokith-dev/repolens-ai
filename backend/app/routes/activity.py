"""Activity endpoint exposing real repository indexing jobs from MySQL."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import IndexingJob, Repository
from backend.app.schemas import ActivityJobItem, ActivityJobListResponse

router = APIRouter(prefix="/jobs", tags=["activity"])


@router.get("", response_model=ActivityJobListResponse)
def list_indexing_jobs(
    status: str | None = Query(default=None, max_length=32),
    repository_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ActivityJobListResponse:
    """Return paginated indexing job records joined with repository names."""
    conditions = []
    if status and status.strip():
        conditions.append(IndexingJob.status == status.strip().lower())
    if repository_id and repository_id.strip():
        conditions.append(IndexingJob.repository_id == repository_id.strip())

    count_stmt = select(func.count(IndexingJob.id))
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total = int(db.execute(count_stmt).scalar_one())

    stmt = (
        select(IndexingJob, Repository.name, Repository.source_type)
        .join(Repository, IndexingJob.repository_id == Repository.id)
        .order_by(IndexingJob.created_at.desc(), IndexingJob.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if conditions:
        stmt = stmt.where(*conditions)

    rows = db.execute(stmt).all()
    items = [
        ActivityJobItem(
            id=job.id,
            repository_id=job.repository_id,
            repository_name=repo_name,
            source_type=source_type,
            status=job.status,
            files_loaded=job.files_loaded,
            chunks_created=job.chunks_created,
            chunks_indexed=job.chunks_indexed,
            elapsed_seconds=job.elapsed_seconds,
            error_message=job.error_message,
            started_at=job.started_at,
            completed_at=job.completed_at,
            created_at=job.created_at,
        )
        for job, repo_name, source_type in rows
    ]
    return ActivityJobListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )
