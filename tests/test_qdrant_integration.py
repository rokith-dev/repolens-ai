"""Integration test against local Qdrant (Docker) and real all-MiniLM-L6-v2 embeddings.

Requires Qdrant running on http://127.0.0.1:6333 (`docker compose up -d`).
Run explicitly with:
    python -m pytest tests/test_qdrant_integration.py -m integration -v
"""

from __future__ import annotations

import uuid

import pytest
from qdrant_client import QdrantClient
from qdrant_client.models import Distance

from rag_engine.chunking import CodeChunk
from rag_engine.embeddings import EmbeddingConfig, EmbeddingService
from rag_engine.retrieval import QdrantConfig, QdrantVectorStore


@pytest.mark.integration
def test_qdrant_end_to_end_indexing_search_isolation_and_dedup() -> None:
    """Verify Qdrant collection config, dedup, isolation, filters, and semantic search."""
    run_id = uuid.uuid4().hex[:8]
    repo_a = f"repolens-it-a-{run_id}"
    repo_b = f"repolens-it-b-{run_id}"

    config = QdrantConfig(
        url="http://127.0.0.1:6333",
        collection_name="repolens_code_chunks",
        vector_size=384,
    )
    embedder = EmbeddingService(
        EmbeddingConfig(model_name="all-MiniLM-L6-v2", batch_size=8, device="cpu")
    )
    store = QdrantVectorStore(config=config, embedding_service=embedder)

    repo_a_chunks = [
        CodeChunk(
            content=(
                "def calculate_compound_interest(principal: float, rate: float, years: int) -> float:\n"
                "    return principal * ((1 + rate) ** years)\n"
            ),
            file_path="src/finance.py",
            language="python",
            chunk_type="function",
            symbol_name="calculate_compound_interest",
            start_line=1,
            end_line=2,
        ),
        CodeChunk(
            content=(
                "export function renderNavigationHeader(title: string) {\n"
                "  return `<header><h1>${title}</h1></header>`;\n"
                "}\n"
            ),
            file_path="frontend/header.ts",
            language="typescript",
            chunk_type="line_window",
            symbol_name=None,
            start_line=1,
            end_line=3,
        ),
    ]
    repo_b_chunks = [
        CodeChunk(
            content=(
                "def authenticate_jwt_token(token: str, secret: str) -> bool:\n"
                "    return token.startswith('jwt_') and len(secret) > 0\n"
            ),
            file_path="src/auth.py",
            language="python",
            chunk_type="function",
            symbol_name="authenticate_jwt_token",
            start_line=10,
            end_line=11,
        ),
    ]

    try:
        store.ensure_collection()

        # Verify actual Qdrant collection schema (384 dims, Cosine distance).
        raw_client = QdrantClient(url=config.url)
        info = raw_client.get_collection(config.collection_name)
        assert info.config.params.vectors.size == 384
        assert info.config.params.vectors.distance == Distance.COSINE

        # Insert chunks into both repositories.
        ids_a_first = store.index_chunks(repo_a, repo_a_chunks)
        assert len(ids_a_first) == 2
        assert store.count_repository_chunks(repo_a) == 2

        ids_b = store.index_chunks(repo_b, repo_b_chunks)
        assert len(ids_b) == 1
        assert store.count_repository_chunks(repo_b) == 1

        # Re-index same chunks -> deterministic IDs prevent duplicate records.
        ids_a_second = store.index_chunks(repo_a, repo_a_chunks)
        assert ids_a_second == ids_a_first
        assert store.count_repository_chunks(repo_a) == 2

        # Semantic search scoped to repo_a must rank finance function first and exclude repo_b.
        results_a = store.search(
            repository_id=repo_a,
            query="function that computes compound interest over years",
            top_k=5,
        )
        assert len(results_a) == 2
        assert all(r.repository_id == repo_a for r in results_a)
        top = results_a[0]
        assert top.symbol_name == "calculate_compound_interest"
        assert top.file_path == "src/finance.py"
        assert top.language == "python"
        assert (top.start_line, top.end_line) == (1, 2)
        assert top.score > results_a[1].score

        # Optional language filter.
        ts_results = store.search(
            repository_id=repo_a,
            query="render navigation header",
            top_k=5,
            language="typescript",
        )
        assert len(ts_results) == 1
        assert ts_results[0].file_path == "frontend/header.ts"

        # Optional file_path filter.
        file_results = store.search(
            repository_id=repo_a,
            query="calculate",
            top_k=5,
            file_path="src/finance.py",
        )
        assert len(file_results) == 1
        assert file_results[0].symbol_name == "calculate_compound_interest"

        # Repository isolation check: searching repo_b never returns repo_a chunks.
        results_b = store.search(
            repository_id=repo_b,
            query="compound interest finance",
            top_k=5,
        )
        assert len(results_b) == 1
        assert results_b[0].repository_id == repo_b
        assert results_b[0].symbol_name == "authenticate_jwt_token"
    finally:
        store.delete_repository(repo_a)
        store.delete_repository(repo_b)
