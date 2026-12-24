"""Health-check endpoint verifying MySQL and Qdrant connectivity."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.config import BackendSettings
from backend.app.database import check_database_connection, get_db
from backend.app.dependencies import get_settings, get_vector_store
from backend.app.schemas import HealthResponse
from rag_engine.retrieval import QdrantVectorStore

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    db: Session = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    vector_store: QdrantVectorStore = Depends(get_vector_store),
) -> HealthResponse:
    """Report overall backend status along with MySQL and Qdrant health."""
    db_ok = check_database_connection(db)
    try:
        vector_store.ensure_collection()
        qdrant_ok = True
    except Exception:
        qdrant_ok = False

    overall = "ok" if (db_ok and qdrant_ok) else "degraded"
    return HealthResponse(
        status=overall,
        app_name=settings.app_name,
        database_connected=db_ok,
        qdrant_connected=qdrant_ok,
    )
