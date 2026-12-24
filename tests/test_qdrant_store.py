"""Unit tests for rag_engine.retrieval.qdrant_store using mocked Qdrant clients."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from qdrant_client.models import Distance

from rag_engine.chunking import CodeChunk
from rag_engine.embeddings import EmbeddedChunk
from rag_engine.retrieval import (
    DEFAULT_COLLECTION_NAME,
    DEFAULT_QDRANT_URL,
    DEFAULT_VECTOR_SIZE,
    CollectionConfigError,
    QdrantConfig,
    QdrantConnectionError,
    QdrantVectorStore,
    SearchResult,
    VectorStoreValidationError,
    generate_point_id,
)


def _dummy_vec(value: float = 0.1, dim: int = DEFAULT_VECTOR_SIZE) -> list[float]:
    return [value] * dim


def _make_collection_info(size: int = 384, distance: Distance = Distance.COSINE) -> SimpleNamespace:
    return SimpleNamespace(
        config=SimpleNamespace(
            params=SimpleNamespace(
                vectors=SimpleNamespace(size=size, distance=distance)
            )
        )
    )


def _make_embedded_chunk(
    content: str = "def add(a, b): return a + b",
    file_path: str = "src/math_utils.py",
    language: str = "python",
    chunk_type: str = "function",
    symbol_name: str | None = "add",
    start_line: int = 1,
    end_line: int = 2,
    dim: int = 384,
) -> EmbeddedChunk:
    return EmbeddedChunk(
        embedding=_dummy_vec(0.2, dim=dim),
        content=content,
        file_path=file_path,
        language=language,
        chunk_type=chunk_type,
        symbol_name=symbol_name,
        start_line=start_line,
        end_line=end_line,
        model_name="all-MiniLM-L6-v2",
        embedding_dimension=dim,
    )


class TestQdrantConfigAndPointId(unittest.TestCase):
    """Tests for QdrantConfig validation and deterministic point IDs."""

    def test_defaults(self) -> None:
        cfg = QdrantConfig()
        self.assertEqual(cfg.url, DEFAULT_QDRANT_URL)
        self.assertEqual(cfg.collection_name, DEFAULT_COLLECTION_NAME)
        self.assertEqual(cfg.collection_name, "repolens_code_chunks")
        self.assertEqual(cfg.vector_size, 384)

    def test_invalid_config_rejected(self) -> None:
        with self.assertRaises(ValueError):
            QdrantConfig(url="")
        with self.assertRaises(ValueError):
            QdrantConfig(collection_name="  ")
        with self.assertRaises(ValueError):
            QdrantConfig(vector_size=0)
        with self.assertRaises(ValueError):
            QdrantConfig(upsert_batch_size=0)
        with self.assertRaises(ValueError):
            QdrantConfig(timeout_seconds=0)

    def test_deterministic_point_id(self) -> None:
        id1 = generate_point_id(
            repository_id="repo-1",
            file_path="src\\app.py",
            chunk_type="function",
            symbol_name="run",
            start_line=1,
            end_line=10,
            content="def run(): pass",
        )
        id2 = generate_point_id(
            repository_id="repo-1",
            file_path="src/app.py",
            chunk_type="function",
            symbol_name="run",
            start_line=1,
            end_line=10,
            content="def run(): pass",
        )
        id_other_repo = generate_point_id(
            repository_id="repo-2",
            file_path="src/app.py",
            chunk_type="function",
            symbol_name="run",
            start_line=1,
            end_line=10,
            content="def run(): pass",
        )
        self.assertEqual(id1, id2)
        self.assertNotEqual(id1, id_other_repo)


class TestQdrantVectorStore(unittest.TestCase):
    """Tests for QdrantVectorStore using mocked Qdrant client and embeddings."""

    def test_ensure_collection_creates_when_missing(self) -> None:
        client = MagicMock()
        client.collection_exists.return_value = False
        store = QdrantVectorStore(client=client, embedding_service=MagicMock())

        store.ensure_collection()

        client.create_collection.assert_called_once()
        kwargs = client.create_collection.call_args.kwargs
        self.assertEqual(kwargs["collection_name"], "repolens_code_chunks")
        self.assertEqual(kwargs["vectors_config"].size, 384)
        self.assertEqual(kwargs["vectors_config"].distance, Distance.COSINE)
        self.assertEqual(client.create_payload_index.call_count, 3)

    def test_ensure_collection_validates_existing_without_deleting(self) -> None:
        client = MagicMock()
        client.collection_exists.return_value = True
        client.get_collection.return_value = _make_collection_info(384, Distance.COSINE)
        store = QdrantVectorStore(client=client, embedding_service=MagicMock())

        store.ensure_collection()

        client.create_collection.assert_not_called()
        client.delete_collection.assert_not_called()

    def test_ensure_collection_rejects_mismatched_config(self) -> None:
        for info in (
            _make_collection_info(size=768, distance=Distance.COSINE),
            _make_collection_info(size=384, distance=Distance.DOT),
        ):
            client = MagicMock()
            client.collection_exists.return_value = True
            client.get_collection.return_value = info
            store = QdrantVectorStore(client=client, embedding_service=MagicMock())

            with self.assertRaises(CollectionConfigError):
                store.ensure_collection()
            client.delete_collection.assert_not_called()

    def test_connection_error_is_wrapped(self) -> None:
        client = MagicMock()
        client.collection_exists.side_effect = RuntimeError("connection refused")
        store = QdrantVectorStore(client=client, embedding_service=MagicMock())

        with self.assertRaises(QdrantConnectionError):
            store.ensure_collection()

    def test_index_embedded_chunks_batches_dedups_and_preserves_metadata(self) -> None:
        client = MagicMock()
        client.collection_exists.return_value = True
        client.get_collection.return_value = _make_collection_info()

        store = QdrantVectorStore(
            config=QdrantConfig(upsert_batch_size=2),
            embedding_service=MagicMock(),
            client=client,
        )
        chunk_a = _make_embedded_chunk(symbol_name="a", start_line=1, end_line=2)
        chunk_a_dup = _make_embedded_chunk(symbol_name="a", start_line=1, end_line=2)
        chunk_b = _make_embedded_chunk(symbol_name="b", start_line=5, end_line=8)
        chunk_c = _make_embedded_chunk(symbol_name="c", start_line=10, end_line=12)

        ids = store.index_embedded_chunks(
            repository_id="repo-alpha",
            embedded_chunks=[chunk_a, chunk_a_dup, chunk_b, chunk_c],
        )

        # Duplicate chunk_a_dup collapses to a single deterministic point ID.
        self.assertEqual(len(ids), 3)
        self.assertEqual(client.upsert.call_count, 2)

        first_batch = client.upsert.call_args_list[0].kwargs["points"]
        second_batch = client.upsert.call_args_list[1].kwargs["points"]
        self.assertEqual(len(first_batch), 2)
        self.assertEqual(len(second_batch), 1)

        payload = first_batch[0].payload
        self.assertEqual(payload["repository_id"], "repo-alpha")
        self.assertEqual(payload["file_path"], "src/math_utils.py")
        self.assertEqual(payload["language"], "python")
        self.assertEqual(payload["symbol_name"], "a")
        self.assertEqual(payload["chunk_type"], "function")
        self.assertEqual(payload["start_line"], 1)
        self.assertEqual(payload["end_line"], 2)

    def test_index_chunks_integrates_embedding_service(self) -> None:
        client = MagicMock()
        client.collection_exists.return_value = True
        client.get_collection.return_value = _make_collection_info()

        embedder = MagicMock()
        embedder.embed_chunks.return_value = [_make_embedded_chunk()]

        store = QdrantVectorStore(client=client, embedding_service=embedder)
        code_chunks = [
            CodeChunk(
                content="def add(a, b): return a + b",
                file_path="src/math_utils.py",
                language="python",
                chunk_type="function",
                symbol_name="add",
                start_line=1,
                end_line=2,
            )
        ]

        ids = store.index_chunks("repo-1", code_chunks)
        self.assertEqual(len(ids), 1)
        embedder.embed_chunks.assert_called_once_with(code_chunks)

    def test_search_requires_repo_id_and_applies_optional_filters(self) -> None:
        client = MagicMock()
        client.collection_exists.return_value = True
        client.get_collection.return_value = _make_collection_info()
        client.query_points.return_value = SimpleNamespace(
            points=[
                SimpleNamespace(
                    id="abc-123",
                    score=0.91,
                    payload={
                        "repository_id": "repo-1",
                        "file_path": "src/auth.py",
                        "language": "python",
                        "symbol_name": "verify_token",
                        "chunk_type": "function",
                        "content": "def verify_token(tok): return True",
                        "start_line": 10,
                        "end_line": 11,
                        "model_name": "all-MiniLM-L6-v2",
                    },
                )
            ]
        )

        embedder = MagicMock()
        embedder.embed_text.return_value = _dummy_vec(0.3)

        store = QdrantVectorStore(client=client, embedding_service=embedder)

        with self.assertRaises(VectorStoreValidationError):
            store.search(repository_id="", query="verify token")
        with self.assertRaises(VectorStoreValidationError):
            store.search(repository_id="repo-1", query="   ")
        with self.assertRaises(VectorStoreValidationError):
            store.search(repository_id="repo-1", query="verify token", top_k=0)

        results = store.search(
            repository_id="repo-1",
            query="how are tokens verified?",
            top_k=3,
            language="Python",
            file_path="src\\auth.py",
        )

        self.assertEqual(len(results), 1)
        self.assertIsInstance(results[0], SearchResult)
        self.assertEqual(results[0].score, 0.91)
        self.assertEqual(results[0].repository_id, "repo-1")
        self.assertEqual(results[0].file_path, "src/auth.py")
        self.assertEqual(results[0].symbol_name, "verify_token")

        query_filter = client.query_points.call_args.kwargs["query_filter"]
        filter_map = {cond.key: cond.match.value for cond in query_filter.must}
        self.assertEqual(
            filter_map,
            {
                "repository_id": "repo-1",
                "language": "python",
                "file_path": "src/auth.py",
            },
        )

    def test_validation_rejects_bad_repo_id_and_wrong_vector_size(self) -> None:
        client = MagicMock()
        client.collection_exists.return_value = True
        client.get_collection.return_value = _make_collection_info()
        store = QdrantVectorStore(client=client, embedding_service=MagicMock())

        with self.assertRaises(VectorStoreValidationError):
            store.index_embedded_chunks("  ", [_make_embedded_chunk()])
        with self.assertRaises(VectorStoreValidationError):
            store.index_embedded_chunks("repo-1", [_make_embedded_chunk(dim=128)])
        self.assertEqual(store.index_embedded_chunks("repo-1", []), [])


if __name__ == "__main__":
    unittest.main()
