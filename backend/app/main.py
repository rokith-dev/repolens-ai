"""FastAPI application entry point for RepoLens AI."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.dependencies import get_settings
from backend.app.routes import activity, agent, chat, graph, health, repositories

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    app = FastAPI(
        title=f"{settings.app_name} API",
        description=(
            "FastAPI backend for RepoLens AI: repository ingestion, "
            "Qdrant semantic retrieval, grounded Groq RAG Q&A, and MySQL persistence."
        ),
        version="0.7.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept", "X-Requested-With"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        # Never expose internal exception details or credentials to API clients.
        logger.exception("Unhandled server error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    app.include_router(health.router)
    app.include_router(repositories.router)
    app.include_router(graph.router)
    app.include_router(agent.router)
    app.include_router(activity.router)
    app.include_router(chat.router)
    return app


app = create_app()
