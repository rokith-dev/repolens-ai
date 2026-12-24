"""Repository ingestion, listing, status, files, and deletion endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import BackendSettings
from backend.app.database import get_db, get_session_factory
from backend.app.dependencies import get_rag_pipeline, get_settings
from backend.app.models import IndexingJob, Repository
from backend.app.schemas import (
    DeleteRepositoryResponse,
    GitHubRepositoryRequest,
    IndexingJobResponse,
    RepositoryFileContentResponse,
    RepositoryFilesResponse,
    RepositoryListResponse,
    RepositoryResponse,
    RepositoryStatusResponse,
)
from backend.app.services import (
    create_repository_and_job,
    delete_repository_with_cleanup,
    find_repository_by_source,
    list_repositories,
    parse_file_paths,
    read_repository_source_file,
    run_indexing_job,
)
from rag_engine.generation import RAGPipeline
from rag_engine.ingestion import InvalidRepositoryError, validate_github_url

router = APIRouter(prefix="/repositories", tags=["repositories"])

_UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MB


@router.post(
    "/github",
    response_model=RepositoryResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def index_github_repository(
    payload: GitHubRepositoryRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
) -> RepositoryResponse:
    """Validate a public GitHub URL and queue background indexing."""
    try:
        normalized_url = validate_github_url(payload.url)
    except InvalidRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    existing = find_repository_by_source(
        db, source_type="github", source_url=normalized_url
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository is already registered with id '{existing.id}'.",
        )

    repo_name = (
        payload.name.strip()
        if payload.name and payload.name.strip()
        else normalized_url.rstrip("/").split("/")[-1].removesuffix(".git")
    )
    repo, job = create_repository_and_job(
        db,
        name=repo_name,
        source_type="github",
        source_url=normalized_url,
    )

    background_tasks.add_task(
        run_indexing_job,
        session_factory=get_session_factory(),
        pipeline=pipeline,
        repository_id=repo.id,
        job_id=job.id,
        source_type="github",
        source=normalized_url,
        snapshots_dir=settings.snapshots_dir,
    )
    return RepositoryResponse.model_validate(repo)


@router.post(
    "/upload",
    response_model=RepositoryResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_zip_repository(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    db: Session = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
) -> RepositoryResponse:
    """Accept a ZIP repository upload safely and queue background indexing."""
    filename = Path(file.filename or "").name
    if not filename or not filename.lower().endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .zip repository archives are supported.",
        )

    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    temp_zip_path = settings.upload_dir / f"{uuid.uuid4().hex}_{filename}"

    total_written = 0
    max_bytes = settings.max_upload_size_bytes
    try:
        with temp_zip_path.open("wb") as out:
            while True:
                chunk = await file.read(_UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Uploaded ZIP exceeds the {settings.max_upload_size_mb} MB limit.",
                    )
                out.write(chunk)
    except HTTPException:
        temp_zip_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        temp_zip_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save uploaded archive.",
        ) from exc
    finally:
        await file.close()

    if total_written == 0:
        temp_zip_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded ZIP file is empty.",
        )

    repo_name = (
        name.strip()
        if name and name.strip()
        else Path(filename).stem
    )
    repo, job = create_repository_and_job(
        db,
        name=repo_name,
        source_type="zip",
        source_url=f"upload://{filename}",
    )

    background_tasks.add_task(
        run_indexing_job,
        session_factory=get_session_factory(),
        pipeline=pipeline,
        repository_id=repo.id,
        job_id=job.id,
        source_type="zip",
        source=str(temp_zip_path),
        cleanup_path=temp_zip_path,
        snapshots_dir=settings.snapshots_dir,
    )
    return RepositoryResponse.model_validate(repo)


@router.get("", response_model=RepositoryListResponse)
def get_repositories(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RepositoryListResponse:
    """List repositories with pagination."""
    items, total = list_repositories(db, limit=limit, offset=offset)
    return RepositoryListResponse(
        items=[RepositoryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{repository_id}", response_model=RepositoryResponse)
def get_repository(
    repository_id: str,
    db: Session = Depends(get_db),
) -> RepositoryResponse:
    """Fetch metadata for a single repository."""
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    return RepositoryResponse.model_validate(repo)


@router.get("/{repository_id}/status", response_model=RepositoryStatusResponse)
def get_repository_status(
    repository_id: str,
    db: Session = Depends(get_db),
) -> RepositoryStatusResponse:
    """Fetch current indexing status and latest indexing job for a repository."""
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )

    stmt = (
        select(IndexingJob)
        .where(IndexingJob.repository_id == repository_id)
        .order_by(IndexingJob.created_at.desc(), IndexingJob.id.desc())
        .limit(1)
    )
    latest_job = db.execute(stmt).scalar_one_or_none()
    return RepositoryStatusResponse(
        repository_id=repo.id,
        status=repo.status,
        error_message=repo.error_message,
        latest_job=(
            IndexingJobResponse.model_validate(latest_job) if latest_job else None
        ),
    )


@router.get("/{repository_id}/files", response_model=RepositoryFilesResponse)
def get_repository_files(
    repository_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RepositoryFilesResponse:
    """List indexed file paths for a repository with pagination."""
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )

    all_files = parse_file_paths(repo.file_paths_json)
    page = all_files[offset : offset + limit]
    return RepositoryFilesResponse(
        repository_id=repo.id,
        total=len(all_files),
        limit=limit,
        offset=offset,
        files=page,
    )


@router.get(
    "/{repository_id}/files/content",
    response_model=RepositoryFileContentResponse,
)
def get_repository_file_content(
    repository_id: str,
    path: str = Query(..., min_length=1, max_length=1024),
    db: Session = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
) -> RepositoryFileContentResponse:
    """Safely return read-only full source content from the indexed snapshot."""
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )

    try:
        normalized_path, language, content, size_bytes, line_count = (
            read_repository_source_file(
                snapshots_dir=settings.snapshots_dir,
                repository_id=repository_id,
                relative_path=path,
                max_file_size_bytes=settings.max_source_file_size_bytes,
            )
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return RepositoryFileContentResponse(
        repository_id=repo.id,
        file_path=normalized_path,
        language=language,
        content=content,
        size_bytes=size_bytes,
        line_count=line_count,
    )


@router.delete("/{repository_id}", response_model=DeleteRepositoryResponse)
def delete_repository(
    repository_id: str,
    db: Session = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    pipeline: RAGPipeline = Depends(get_rag_pipeline),
) -> DeleteRepositoryResponse:
    """Delete a repository from MySQL and Qdrant, reporting partial failures safely."""
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )

    mysql_ok, qdrant_ok, warning = delete_repository_with_cleanup(
        db,
        repository=repo,
        pipeline=pipeline,
        snapshots_dir=settings.snapshots_dir,
    )
    return DeleteRepositoryResponse(
        repository_id=repository_id,
        deleted_from_mysql=mysql_ok,
        deleted_from_qdrant=qdrant_ok,
        warning=warning,
    )
