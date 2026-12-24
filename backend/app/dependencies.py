"""App-scoped dependency providers (reusing the embedding model across requests)."""

from __future__ import annotations

from functools import lru_cache

from backend.app.code_intelligence.service import CodeIntelligenceService
from backend.app.config import BackendSettings
from rag_engine.chunking import CodeChunker
from rag_engine.embeddings import EmbeddingConfig, EmbeddingService
from rag_engine.generation import GroqConfig, GroqLLMClient, RAGConfig, RAGPipeline
from rag_engine.ingestion import IngestionConfig, RepositoryLoader
from rag_engine.retrieval import (
    BM25Retriever,
    CrossEncoderReranker,
    QdrantConfig,
    QdrantVectorStore,
    RerankerConfig,
)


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
def get_code_intelligence_service() -> CodeIntelligenceService:
    """Return a shared CodeIntelligenceService with bounded LRU graph cache."""
    return CodeIntelligenceService()


@lru_cache(maxsize=1)
def get_repository_loader() -> RepositoryLoader:
    """Return a shared RepositoryLoader honoring configured upload limits."""
    settings = get_settings()
    return RepositoryLoader(
        config=IngestionConfig(max_zip_size_bytes=settings.max_upload_size_bytes)
    )


@lru_cache(maxsize=1)
def get_bm25_retriever() -> BM25Retriever:
    """Return a shared thread-safe BM25 keyword retriever cache."""
    return BM25Retriever(vector_store=get_vector_store())


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoderReranker:
    """Return a shared lazily-loaded CrossEncoder reranker singleton."""
    settings = get_settings()
    return CrossEncoderReranker(
        config=RerankerConfig(
            model_name=settings.reranker_model,
            device=settings.embedding_device,
            batch_size=settings.rerank_batch_size,
            max_candidates=settings.rerank_candidate_limit,
        )
    )


@lru_cache(maxsize=1)
def get_rag_pipeline() -> RAGPipeline:
    """Return a shared RAGPipeline instance reusing embeddings, BM25, reranker, and Qdrant."""
    settings = get_settings()
    llm_client: GroqLLMClient | None = None
    try:
        llm_client = GroqLLMClient(config=GroqConfig.from_env())
    except Exception:
        # Leave lazy so /health and non-chat endpoints still start if GROQ_API_KEY is unset.
        llm_client = None

    mode = (
        settings.retrieval_mode
        if settings.retrieval_mode in ("semantic", "hybrid", "advanced")
        else "hybrid"
    )
    return RAGPipeline(
        vector_store=get_vector_store(),
        llm_client=llm_client,
        repository_loader=get_repository_loader(),
        chunker=CodeChunker(),
        bm25_retriever=get_bm25_retriever(),
        reranker=get_reranker(),
        config=RAGConfig(
            default_top_k=settings.default_top_k,
            similarity_threshold=settings.similarity_threshold,
            max_context_chunks=settings.final_context_limit,
            retrieval_mode=mode,  # type: ignore[arg-type]
            dense_limit=settings.dense_candidate_limit,
            bm25_limit=settings.bm25_candidate_limit,
            fused_limit=settings.fused_candidate_limit,
            rrf_k=settings.rrf_k,
            rerank_candidate_limit=settings.rerank_candidate_limit,
            enable_query_rewriting=settings.enable_query_rewriting,
            context_token_budget=settings.context_token_budget,
        ),
    )
