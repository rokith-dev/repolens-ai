"""Embedding generation package for RepoLens AI."""

from rag_engine.embeddings.embedding_service import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_DEVICE,
    DEFAULT_EMBEDDING_DIMENSION,
    DEFAULT_MODEL_NAME,
    EmbeddedChunk,
    EmbeddingConfig,
    EmbeddingError,
    EmbeddingService,
    EmbeddingValidationError,
    ModelLoadError,
    cosine_similarity,
    format_chunk_for_embedding,
)

__all__ = [
    "DEFAULT_BATCH_SIZE",
    "DEFAULT_DEVICE",
    "DEFAULT_EMBEDDING_DIMENSION",
    "DEFAULT_MODEL_NAME",
    "EmbeddedChunk",
    "EmbeddingConfig",
    "EmbeddingError",
    "EmbeddingService",
    "EmbeddingValidationError",
    "ModelLoadError",
    "cosine_similarity",
    "format_chunk_for_embedding",
]
