"""Real-model smoke test for rag_engine.embeddings (CPU, all-MiniLM-L6-v2).

Run explicitly with:
    python -m pytest tests/test_embedding_smoke.py -m smoke -v
"""

from __future__ import annotations

import pytest

from rag_engine.chunking import CodeChunk
from rag_engine.embeddings import EmbeddingConfig, EmbeddingService, cosine_similarity


@pytest.mark.smoke
def test_real_model_smoke_embedding_and_similarity() -> None:
    """Verify real Sentence Transformers model loads on CPU and produces 384-dim vectors."""
    service = EmbeddingService(
        EmbeddingConfig(model_name="all-MiniLM-L6-v2", batch_size=2, device="cpu")
    )
    assert not service.is_loaded

    chunks = [
        CodeChunk(
            content="def add_numbers(a: int, b: int) -> int:\n    return a + b\n",
            file_path="src/math_ops.py",
            language="python",
            chunk_type="function",
            symbol_name="add_numbers",
            start_line=1,
            end_line=2,
        ),
        CodeChunk(
            content="def connect_database(url: str) -> None:\n    pass\n",
            file_path="src/db.py",
            language="python",
            chunk_type="function",
            symbol_name="connect_database",
            start_line=1,
            end_line=2,
        ),
    ]

    embedded = service.embed_chunks(chunks)
    assert service.is_loaded
    assert len(embedded) == 2

    for item in embedded:
        assert len(item.embedding) == 384
        assert item.embedding_dimension == 384

    assert embedded[0].file_path == "src/math_ops.py"
    assert (embedded[0].start_line, embedded[0].end_line) == (1, 2)

    query_vec = service.embed_text("Python function that computes the sum of two integers")
    assert len(query_vec) == 384

    sim_math = cosine_similarity(query_vec, embedded[0].embedding)
    sim_db = cosine_similarity(query_vec, embedded[1].embedding)
    assert sim_math > sim_db
