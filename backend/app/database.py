"""SQLAlchemy engine, declarative base, and session management for MySQL."""

from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import BackendSettings


class Base(DeclarativeBase):
    """Base declarative class for all RepoLens AI ORM models."""


def create_mysql_engine(settings: BackendSettings | None = None) -> Engine:
    """Create a SQLAlchemy engine targeting the configured MySQL database."""
    cfg = settings or BackendSettings.from_env()
    return create_engine(
        cfg.build_mysql_url(),
        pool_pre_ping=True,
        pool_recycle=1800,
        future=True,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return the process-wide SQLAlchemy engine singleton."""
    return create_mysql_engine()


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return the process-wide SQLAlchemy session factory."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session per request."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_database_connection(session: Session) -> bool:
    """Execute a lightweight ping query to verify MySQL connectivity."""
    try:
        session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
