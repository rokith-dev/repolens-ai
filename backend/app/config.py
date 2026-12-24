"""Environment-backed configuration for the RepoLens AI FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class BackendSettings:
    """Typed configuration loaded from ``.env`` and process environment."""

    app_name: str = "RepoLens AI"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    cors_origins: tuple[str, ...] = (
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )

    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = field(default="", repr=False)
    mysql_database: str = "repolens_db"

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection_name: str = "repolens_code_chunks"
    qdrant_vector_size: int = 384
    qdrant_api_key: str | None = field(default=None, repr=False)

    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dimension: int = 384
    embedding_batch_size: int = 32
    embedding_device: str = "cpu"

    groq_model: str = "openai/gpt-oss-120b"
    max_upload_size_mb: int = 200
    max_source_file_size_bytes: int = 512 * 1024
    upload_dir: Path = PROJECT_ROOT / "data" / "uploads"
    snapshots_dir: Path = PROJECT_ROOT / "data" / "snapshots"

    default_top_k: int = 5
    similarity_threshold: float = 0.25
    retrieval_mode: str = "hybrid"
    dense_candidate_limit: int = 20
    bm25_candidate_limit: int = 20
    fused_candidate_limit: int = 30
    rrf_k: int = 60
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_candidate_limit: int = 20
    rerank_batch_size: int = 16
    enable_query_rewriting: bool = False
    final_context_limit: int = 8
    context_token_budget: int = 3500

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    def build_mysql_url(self) -> URL:
        """Build a SQLAlchemy MySQL URL that safely escapes password characters."""
        return URL.create(
            drivername="mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password,
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database,
            query={"charset": "utf8mb4"},
        )

    @classmethod
    def from_env(cls, env_path: str | Path | None = None) -> BackendSettings:
        """Load settings from ``.env`` without overriding existing env vars."""
        target_env = Path(env_path) if env_path is not None else PROJECT_ROOT / ".env"
        if target_env.exists():
            load_dotenv(dotenv_path=target_env, override=False)

        app_env = os.getenv("APP_ENV", "development").strip()
        raw_origins = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173",
        )
        parsed_origins = [
            origin.strip().rstrip("/")
            for origin in raw_origins.split(",")
            if origin.strip() and origin.strip() != "*"
        ]
        # In local development, ensure Vite dev server origins are always allowed
        # even if an existing .env only lists legacy port 3000 origins.
        if app_env.lower() == "development":
            for local_origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
                if local_origin not in parsed_origins:
                    parsed_origins.append(local_origin)
        origins = tuple(parsed_origins) or (
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        )

        raw_upload_dir = os.getenv("UPLOAD_DIR", "./data/uploads").strip()
        upload_dir = Path(raw_upload_dir)
        if not upload_dir.is_absolute():
            upload_dir = (PROJECT_ROOT / upload_dir).resolve()

        raw_data_dir = os.getenv("DATA_DIR", "./data").strip()
        data_dir = Path(raw_data_dir)
        if not data_dir.is_absolute():
            data_dir = (PROJECT_ROOT / data_dir).resolve()
        snapshots_dir = (data_dir / "snapshots").resolve()

        return cls(
            app_name=os.getenv("APP_NAME", "RepoLens AI").strip(),
            app_env=app_env,
            app_host=os.getenv("APP_HOST", "127.0.0.1").strip(),
            app_port=int(os.getenv("APP_PORT", "8000")),
            cors_origins=origins,
            mysql_host=os.getenv("MYSQL_HOST", "localhost").strip(),
            mysql_port=int(os.getenv("MYSQL_PORT", "3306")),
            mysql_user=os.getenv("MYSQL_USER", "root").strip(),
            mysql_password=os.getenv("MYSQL_PASSWORD", ""),
            mysql_database=os.getenv("MYSQL_DATABASE", "repolens_db").strip(),
            qdrant_url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333").strip(),
            qdrant_collection_name=os.getenv(
                "QDRANT_COLLECTION_NAME", "repolens_code_chunks"
            ).strip(),
            qdrant_vector_size=int(os.getenv("QDRANT_VECTOR_SIZE", "384")),
            qdrant_api_key=os.getenv("QDRANT_API_KEY") or None,
            embedding_model=os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2").strip(),
            embedding_dimension=int(os.getenv("EMBEDDING_DIMENSION", "384")),
            embedding_batch_size=int(os.getenv("EMBEDDING_BATCH_SIZE", "32")),
            embedding_device=os.getenv("EMBEDDING_DEVICE", "cpu").strip(),
            groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
            max_upload_size_mb=int(os.getenv("MAX_REPO_SIZE_MB", "200")),
            max_source_file_size_bytes=int(os.getenv("MAX_FILE_SIZE_KB", "512")) * 1024,
            upload_dir=upload_dir,
            snapshots_dir=snapshots_dir,
            default_top_k=int(os.getenv("TOP_K_RETRIEVAL", "5")),
            similarity_threshold=float(os.getenv("SIMILARITY_THRESHOLD", "0.25")),
            retrieval_mode=os.getenv("RETRIEVAL_MODE", "hybrid").strip().lower(),
            dense_candidate_limit=int(os.getenv("DENSE_CANDIDATE_LIMIT", "20")),
            bm25_candidate_limit=int(os.getenv("BM25_CANDIDATE_LIMIT", "20")),
            fused_candidate_limit=int(os.getenv("FUSED_CANDIDATE_LIMIT", "30")),
            rrf_k=int(os.getenv("RRF_K", "60")),
            reranker_model=os.getenv(
                "RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
            ).strip(),
            rerank_candidate_limit=int(os.getenv("RERANK_CANDIDATE_LIMIT", "20")),
            rerank_batch_size=int(os.getenv("RERANK_BATCH_SIZE", "16")),
            enable_query_rewriting=os.getenv("ENABLE_QUERY_REWRITING", "false")
            .strip()
            .lower()
            in ("1", "true", "yes"),
            final_context_limit=int(os.getenv("FINAL_CONTEXT_LIMIT", "8")),
            context_token_budget=int(os.getenv("CONTEXT_TOKEN_BUDGET", "3500")),
        )
