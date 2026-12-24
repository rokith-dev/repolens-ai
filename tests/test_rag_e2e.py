"""End-to-end RAG smoke test using a sample ZIP, real embeddings, Qdrant, and Groq.

Requires:
- Qdrant running on http://127.0.0.1:6333 (`docker compose up -d`).
- GROQ_API_KEY configured in `.env`.

Run explicitly with:
    python -m pytest tests/test_rag_e2e.py -m e2e -v -s
"""

from __future__ import annotations

import tempfile
import uuid
import zipfile
from pathlib import Path

import pytest

from rag_engine.generation import GroqConfig, GroqLLMClient, RAGConfig, RAGPipeline
from rag_engine.retrieval import QdrantConfig, QdrantVectorStore


@pytest.mark.e2e
def test_rag_end_to_end_with_zip_qdrant_and_groq() -> None:
    """Index a tiny non-sensitive ZIP repo and ask grounded questions via Groq."""
    repo_id = f"repolens-e2e-{uuid.uuid4().hex[:8]}"
    store = QdrantVectorStore(
        config=QdrantConfig(
            url="http://127.0.0.1:6333",
            collection_name="repolens_code_chunks",
            vector_size=384,
        )
    )
    groq_client = GroqLLMClient(config=GroqConfig.from_env())
    pipeline = RAGPipeline(
        vector_store=store,
        llm_client=groq_client,
        config=RAGConfig(default_top_k=4, similarity_threshold=0.2),
    )

    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "tiny_repo.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr(
                "tiny_repo/pricing.py",
                (
                    "def apply_discount(price: float, percent: float) -> float:\n"
                    "    \"\"\"Apply a percentage discount to a product price.\"\"\"\n"
                    "    if percent < 0 or percent > 100:\n"
                    "        raise ValueError('percent must be between 0 and 100')\n"
                    "    return round(price * (1 - percent / 100.0), 2)\n"
                ),
            )
            zf.writestr(
                "tiny_repo/greeting.py",
                (
                    "def format_welcome(name: str) -> str:\n"
                    "    return f'Welcome to RepoLens, {name}!'\n"
                ),
            )

        try:
            stats = pipeline.index_repository_zip(repository_id=repo_id, zip_path=zip_path)
            assert stats.chunks_indexed == 2

            # Re-index same ZIP -> deterministic IDs prevent duplicates.
            pipeline.index_repository_zip(repository_id=repo_id, zip_path=zip_path)
            assert store.count_repository_chunks(repo_id) == 2

            response = pipeline.ask(
                repository_id=repo_id,
                question="How does apply_discount validate the discount percentage?",
            )
            print("\n--- E2E SAMPLE ANSWER ---")
            print(response.answer)
            print("--- E2E CITATIONS ---")
            for c in response.citations:
                print(
                    f"[{c.citation_id}] {c.file_path}:{c.start_line}-{c.end_line} "
                    f"(symbol={c.symbol_name}, score={c.score:.4f})"
                )
            print(f"model={response.model_name} time={response.response_time_seconds:.2f}s")

            assert not response.insufficient_context
            assert len(response.citations) >= 1
            assert response.invalid_citation_ids == []
            assert any(c.file_path == "tiny_repo/pricing.py" for c in response.citations)
            assert "0" in response.answer and "100" in response.answer
        finally:
            store.delete_repository(repo_id)
