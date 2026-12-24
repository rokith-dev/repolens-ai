"""Qdrant vector database storage and semantic search service for RepoLens AI.

Stores 384-dimensional code chunk embeddings in Qdrant using cosine distance,
validates existing collections without deleting data, generates deterministic
point IDs to prevent duplicate records, and enforces repository-level filtering
during semantic search.

This module never executes code from ingested repositories.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from rag_engine.embeddings import (
    DEFAULT_EMBEDDING_DIMENSION,
    EmbeddedChunk,
    EmbeddingService,
)

if TYPE_CHECKING:
    from rag_engine.chunking.code_chunker import CodeChunk

DEFAULT_QDRANT_URL = "http://127.0.0.1:6333"
DEFAULT_COLLECTION_NAME = "repolens_code_chunks"
DEFAULT_VECTOR_SIZE = DEFAULT_EMBEDDING_DIMENSION
DEFAULT_UPSERT_BATCH_SIZE = 64
DEFAULT_TOP_K = 5
DEFAULT_TIMEOUT_SECONDS = 30.0


class VectorStoreError(Exception):
    """Base exception for vector store operations."""


class QdrantConnectionError(VectorStoreError):
    """Raised when connecting to or communicating with Qdrant fails."""


class CollectionConfigError(VectorStoreError):
    """Raised when an existing Qdrant collection has incompatible settings."""


class VectorStoreValidationError(VectorStoreError):
    """Raised when inputs, filters, or vector dimensions are invalid."""


@dataclass(frozen=True)
class QdrantConfig:
    """Configuration for connecting to Qdrant and managing the code collection."""

    url: str = DEFAULT_QDRANT_URL
    collection_name: str = DEFAULT_COLLECTION_NAME
    vector_size: int = DEFAULT_VECTOR_SIZE
    upsert_batch_size: int = DEFAULT_UPSERT_BATCH_SIZE
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    api_key: str | None = None
    prefer_grpc: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.url, str) or not self.url.strip():
            raise ValueError("url must be a non-empty string.")
        if not isinstance(self.collection_name, str) or not self.collection_name.strip():
            raise ValueError("collection_name must be a non-empty string.")
        if self.vector_size < 1:
            raise ValueError("vector_size must be at least 1.")
        if self.upsert_batch_size < 1:
            raise ValueError("upsert_batch_size must be at least 1.")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than 0.")


@dataclass(frozen=True)
class SearchResult:
    """A single semantic search match returned from Qdrant."""

    point_id: str
    score: float
    repository_id: str
    file_path: str
    language: str
    symbol_name: str | None
    chunk_type: str
    content: str
    start_line: int
    end_line: int
    model_name: str | None = None


def generate_point_id(
    repository_id: str,
    file_path: str,
    chunk_type: str,
    symbol_name: str | None,
    start_line: int,
    end_line: int,
    content: str,
) -> str:
    """Generate a deterministic UUID string for a code chunk record."""
    normalized_repo = repository_id.strip()
    normalized_path = file_path.replace("\\", "/").strip()
    payload = json.dumps(
        {
            "repository_id": normalized_repo,
            "file_path": normalized_path,
            "chunk_type": chunk_type,
            "symbol_name": symbol_name,
            "start_line": start_line,
            "end_line": end_line,
            "content": content,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest[:16]))


def _validate_repository_id(repository_id: str) -> str:
    """Validate and normalize a required repository identifier."""
    if not isinstance(repository_id, str) or not repository_id.strip():
        raise VectorStoreValidationError("repository_id must be a non-empty string.")
    return repository_id.strip()


def _default_client_factory(config: QdrantConfig) -> QdrantClient:
    """Instantiate an official ``QdrantClient`` from ``QdrantConfig``."""
    return QdrantClient(
        url=config.url,
        api_key=config.api_key or None,
        timeout=config.timeout_seconds,
        prefer_grpc=config.prefer_grpc,
    )


def _extract_vector_params(collection_info: Any) -> Any:
    """Extract the default ``VectorParams`` object from Qdrant collection info."""
    config = getattr(collection_info, "config", None)
    params = getattr(config, "params", None)
    vectors = getattr(params, "vectors", None)
    if vectors is None:
        raise CollectionConfigError(
            "Existing collection configuration does not expose vector parameters."
        )
    if isinstance(vectors, dict):
        raise CollectionConfigError(
            "Existing collection uses named vectors instead of a single unnamed vector."
        )
    return vectors


class QdrantVectorStore:
    """Manage Qdrant storage, batch indexing, and filtered semantic search."""

    def __init__(
        self,
        config: QdrantConfig | None = None,
        embedding_service: EmbeddingService | None = None,
        client: Any | None = None,
        client_factory: Callable[[QdrantConfig], Any] | None = None,
    ) -> None:
        self.config = config or QdrantConfig()
        self.embedding_service = embedding_service or EmbeddingService()
        self._client = client
        self._client_factory = client_factory or _default_client_factory
        self._collection_verified = False

    def _get_client(self) -> Any:
        """Lazily create and return the Qdrant client."""
        if self._client is None:
            try:
                self._client = self._client_factory(self.config)
            except Exception as exc:
                raise QdrantConnectionError(
                    f"Failed to initialize Qdrant client for {self.config.url!r}: {exc}"
                ) from exc
        return self._client

    def ensure_collection(self) -> None:
        """Create the collection if missing, or validate it without deleting data."""
        client = self._get_client()
        name = self.config.collection_name

        try:
            exists = client.collection_exists(collection_name=name)
        except Exception as exc:
            raise QdrantConnectionError(
                f"Failed to connect to Qdrant at {self.config.url!r}: {exc}"
            ) from exc

        if not exists:
            try:
                client.create_collection(
                    collection_name=name,
                    vectors_config=VectorParams(
                        size=self.config.vector_size,
                        distance=Distance.COSINE,
                    ),
                )
            except Exception as exc:
                raise QdrantConnectionError(
                    f"Failed to create Qdrant collection {name!r}: {exc}"
                ) from exc

            # Create keyword payload indexes to speed up filtered search.
            for field_name in ("repository_id", "language", "file_path"):
                try:
                    client.create_payload_index(
                        collection_name=name,
                        field_name=field_name,
                        field_schema=PayloadSchemaType.KEYWORD,
                    )
                except Exception:
                    # Non-fatal if server/mock skips optional index creation.
                    pass

            self._collection_verified = True
            return

        try:
            info = client.get_collection(collection_name=name)
        except Exception as exc:
            raise QdrantConnectionError(
                f"Failed to inspect existing Qdrant collection {name!r}: {exc}"
            ) from exc

        vectors = _extract_vector_params(info)
        actual_size = getattr(vectors, "size", None)
        actual_distance = getattr(vectors, "distance", None)

        if actual_size != self.config.vector_size:
            raise CollectionConfigError(
                f"Collection {name!r} has vector size {actual_size}; "
                f"expected {self.config.vector_size}. Refusing to delete existing data."
            )

        distance_value = getattr(actual_distance, "value", actual_distance)
        expected_distance = Distance.COSINE.value
        if str(distance_value).lower() != str(expected_distance).lower():
            raise CollectionConfigError(
                f"Collection {name!r} uses distance {actual_distance!r}; "
                f"expected {Distance.COSINE.value!r}. Refusing to delete existing data."
            )

        self._collection_verified = True

    def _ensure_ready(self) -> Any:
        """Ensure the client is connected and the target collection is validated."""
        if not self._collection_verified:
            self.ensure_collection()
        return self._get_client()

    def index_embedded_chunks(
        self,
        repository_id: str,
        embedded_chunks: Sequence[EmbeddedChunk],
    ) -> list[str]:
        """Batch-upsert pre-computed ``EmbeddedChunk`` objects into Qdrant.

        Uses deterministic UUID point IDs so re-indexing the same chunk updates
        it in place rather than creating duplicates.
        """
        repo_id = _validate_repository_id(repository_id)
        if len(embedded_chunks) == 0:
            return []

        client = self._ensure_ready()

        points_by_id: dict[str, PointStruct] = {}
        for idx, item in enumerate(embedded_chunks):
            if len(item.embedding) != self.config.vector_size:
                raise VectorStoreValidationError(
                    f"Chunk at index {idx} has vector dimension {len(item.embedding)}; "
                    f"expected {self.config.vector_size}."
                )
            normalized_path = item.file_path.replace("\\", "/").strip()
            point_id = generate_point_id(
                repository_id=repo_id,
                file_path=normalized_path,
                chunk_type=item.chunk_type,
                symbol_name=item.symbol_name,
                start_line=item.start_line,
                end_line=item.end_line,
                content=item.content,
            )
            payload = {
                "repository_id": repo_id,
                "file_path": normalized_path,
                "language": item.language.lower(),
                "symbol_name": item.symbol_name,
                "chunk_type": item.chunk_type,
                "content": item.content,
                "start_line": item.start_line,
                "end_line": item.end_line,
                "model_name": item.model_name,
                "embedding_dimension": item.embedding_dimension,
            }
            points_by_id[point_id] = PointStruct(
                id=point_id,
                vector=list(item.embedding),
                payload=payload,
            )

        points = list(points_by_id.values())
        batch_size = self.config.upsert_batch_size

        try:
            for start in range(0, len(points), batch_size):
                batch = points[start : start + batch_size]
                client.upsert(
                    collection_name=self.config.collection_name,
                    points=batch,
                    wait=True,
                )
        except Exception as exc:
            raise QdrantConnectionError(
                f"Failed to upsert {len(points)} point(s) into "
                f"{self.config.collection_name!r}: {exc}"
            ) from exc

        return list(points_by_id.keys())

    def index_chunks(
        self,
        repository_id: str,
        chunks: Sequence[CodeChunk],
    ) -> list[str]:
        """Embed ``CodeChunk`` instances using the embedding service and upsert them."""
        repo_id = _validate_repository_id(repository_id)
        if len(chunks) == 0:
            return []

        embedded = self.embedding_service.embed_chunks(chunks)
        return self.index_embedded_chunks(repository_id=repo_id, embedded_chunks=embedded)

    def search(
        self,
        repository_id: str,
        query: str,
        *,
        top_k: int = DEFAULT_TOP_K,
        language: str | None = None,
        file_path: str | None = None,
    ) -> list[SearchResult]:
        """Embed a user query and retrieve top-K chunks scoped to ``repository_id``."""
        repo_id = _validate_repository_id(repository_id)

        if not isinstance(query, str) or not query.strip():
            raise VectorStoreValidationError("query must be a non-empty string.")
        if top_k < 1:
            raise VectorStoreValidationError("top_k must be at least 1.")

        client = self._ensure_ready()

        query_vector = self.embedding_service.embed_text(query)
        if len(query_vector) != self.config.vector_size:
            raise VectorStoreValidationError(
                f"Query embedding dimension {len(query_vector)} does not match "
                f"configured collection size {self.config.vector_size}."
            )

        conditions: list[FieldCondition] = [
            FieldCondition(
                key="repository_id",
                match=MatchValue(value=repo_id),
            )
        ]
        if language is not None and language.strip():
            conditions.append(
                FieldCondition(
                    key="language",
                    match=MatchValue(value=language.strip().lower()),
                )
            )
        if file_path is not None and file_path.strip():
            conditions.append(
                FieldCondition(
                    key="file_path",
                    match=MatchValue(value=file_path.replace("\\", "/").strip()),
                )
            )

        query_filter = Filter(must=conditions)

        try:
            response = client.query_points(
                collection_name=self.config.collection_name,
                query=query_vector,
                query_filter=query_filter,
                limit=top_k,
                with_payload=True,
            )
        except Exception as exc:
            raise QdrantConnectionError(
                f"Semantic search failed on collection "
                f"{self.config.collection_name!r}: {exc}"
            ) from exc

        hits = getattr(response, "points", response)
        results: list[SearchResult] = []
        for hit in hits:
            payload = getattr(hit, "payload", None) or {}
            results.append(
                SearchResult(
                    point_id=str(hit.id),
                    score=float(hit.score),
                    repository_id=str(payload.get("repository_id", "")),
                    file_path=str(payload.get("file_path", "")),
                    language=str(payload.get("language", "")),
                    symbol_name=payload.get("symbol_name"),
                    chunk_type=str(payload.get("chunk_type", "")),
                    content=str(payload.get("content", "")),
                    start_line=int(payload.get("start_line", 0)),
                    end_line=int(payload.get("end_line", 0)),
                    model_name=payload.get("model_name"),
                )
            )
        return results

    def count_repository_chunks(self, repository_id: str) -> int:
        """Count indexed chunks belonging to a specific repository."""
        repo_id = _validate_repository_id(repository_id)
        client = self._ensure_ready()

        repo_filter = Filter(
            must=[
                FieldCondition(
                    key="repository_id",
                    match=MatchValue(value=repo_id),
                )
            ]
        )
        try:
            result = client.count(
                collection_name=self.config.collection_name,
                count_filter=repo_filter,
                exact=True,
            )
        except Exception as exc:
            raise QdrantConnectionError(
                f"Failed to count chunks for repository {repo_id!r}: {exc}"
            ) from exc
        return int(result.count)

    def delete_repository(self, repository_id: str) -> None:
        """Delete all indexed points belonging to ``repository_id`` only."""
        repo_id = _validate_repository_id(repository_id)
        client = self._ensure_ready()

        repo_filter = Filter(
            must=[
                FieldCondition(
                    key="repository_id",
                    match=MatchValue(value=repo_id),
                )
            ]
        )
        try:
            client.delete(
                collection_name=self.config.collection_name,
                points_selector=FilterSelector(filter=repo_filter),
                wait=True,
            )
        except Exception as exc:
            raise QdrantConnectionError(
                f"Failed to delete chunks for repository {repo_id!r}: {exc}"
            ) from exc
