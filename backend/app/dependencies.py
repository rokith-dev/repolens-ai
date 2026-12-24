"""App-scoped dependency providers (reusing the embedding model across requests)."""

from __future__ import annotations

from functools import lru_cache

from backend.app.config import BackendSettings
from rag_engine.chunking import CodeChunker
from rag_engine.embeddings import EmbeddingConfig, EmbeddingService
from rag_engine.generation import GroqConfig, GroqLLMClient, RAGConfig, RAGPipeline
from rag_engine.ingestion import IngestionConfig, RepositoryLoader
from rag_engine.retrieval import QdrantConfig, QdrantVectorStore


@lru_cache(maxsize=1)
def get_settings() -> BackendSettings:
    """Return cached backend settings."""
    return BackendSettings.from_env()


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Return a single shared EmbeddingService instance across all requests."""
    settings = get_settings()
    return EmbeddingService(
        config=EmbeddingConfig(
            model_name=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
            batch_size=settings.embedding_batch_size,
            device=settings.embedding_device,
        )
    )


@lru_cache(maxsize=1)
def get_vector_store() -> QdrantVectorStore:
    """Return a shared QdrantVectorStore wired to the singleton EmbeddingService."""
    settings = get_settings()
    return QdrantVectorStore(
        config=QdrantConfig(
            url=settings.qdrant_url,
            collection_name=settings.qdrant_collection_name,
            vector_size=settings.qdrant_vector_size,
            api_key=settings.qdrant_api_key,
        ),
        embedding_service=get_embedding_service(),
    )


@lru_cache(maxsize=1)
def get_repository_loader() -> RepositoryLoader:
    """Return a shared RepositoryLoader honoring configured upload limits."""
    settings = get_settings()
    return RepositoryLoader(
        config=IngestionConfig(max_zip_size_bytes=settings.max_upload_size_bytes)
    )


@lru_cache(maxsize=1)
def get_rag_pipeline() -> RAGPipeline:
    """Return a shared RAGPipeline instance reusing embeddings and Qdrant."""
    settings = get_settings()
    llm_client: GroqLLMClient | None = None
    try:
        llm_client = GroqLLMClient(config=GroqConfig.from_env())
    except Exception:
        # Leave lazy so /health and non-chat endpoints still start if GROQ_API_KEY is unset.
        llm_client = None

    return RAGPipeline(
        vector_store=get_vector_store(),
        llm_client=llm_client,
        repository_loader=get_repository_loader(),
        chunker=CodeChunker(),
        config=RAGConfig(
            default_top_k=settings.default_top_k,
            similarity_threshold=settings.similarity_threshold,
        ),
    )
