"""Unit tests for rag_engine.embeddings using mocked model inference."""

from __future__ import annotations

import math
import unittest
from unittest.mock import MagicMock

from rag_engine.chunking import CodeChunk
from rag_engine.embeddings import (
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


def _make_vector(seed: float, dim: int = DEFAULT_EMBEDDING_DIMENSION) -> list[float]:
    """Return a deterministic normalized vector of length ``dim``."""
    raw = [seed + (i * 0.001) for i in range(dim)]
    norm = math.sqrt(sum(v * v for v in raw))
    return [v / norm for v in raw]


def _make_mock_model(dim: int = DEFAULT_EMBEDDING_DIMENSION) -> MagicMock:
    """Create a mock SentenceTransformer model returning deterministic vectors."""
    model = MagicMock()

    def fake_encode(texts: list[str], **kwargs: object) -> list[list[float]]:
        return [_make_vector(float(idx + 1), dim=dim) for idx, _ in enumerate(texts)]

    model.encode.side_effect = fake_encode
    return model


class TestEmbeddingConfig(unittest.TestCase):
    """Tests for EmbeddingConfig defaults and validation."""

    def test_defaults(self) -> None:
        cfg = EmbeddingConfig()
        self.assertEqual(cfg.model_name, DEFAULT_MODEL_NAME)
        self.assertEqual(cfg.model_name, "all-MiniLM-L6-v2")
        self.assertEqual(cfg.embedding_dimension, 384)
        self.assertEqual(cfg.batch_size, DEFAULT_BATCH_SIZE)
        self.assertEqual(cfg.device, DEFAULT_DEVICE)
        self.assertEqual(cfg.device, "cpu")
        self.assertTrue(cfg.normalize_embeddings)

    def test_invalid_config_values_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            EmbeddingConfig(model_name="")
        with self.assertRaises(ValueError):
            EmbeddingConfig(embedding_dimension=0)
        with self.assertRaises(ValueError):
            EmbeddingConfig(batch_size=0)
        with self.assertRaises(ValueError):
            EmbeddingConfig(device="   ")


class TestCosineSimilarity(unittest.TestCase):
    """Tests for cosine_similarity."""

    def test_similarity_values(self) -> None:
        self.assertAlmostEqual(cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1.0, 0.0], [0.0, 1.0]), 0.0)
        self.assertAlmostEqual(cosine_similarity([1.0, 0.0], [-1.0, 0.0]), -1.0)
        self.assertEqual(cosine_similarity([0.0, 0.0], [1.0, 2.0]), 0.0)

    def test_invalid_vectors_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            cosine_similarity([], [])
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, 2.0], [1.0])
        with self.assertRaises(ValueError):
            cosine_similarity([float("nan"), 1.0], [1.0, 1.0])


class TestEmbeddingService(unittest.TestCase):
    """Tests for EmbeddingService with mocked model loading and inference."""

    def test_lazy_loading_and_single_model_instance(self) -> None:
        mock_model = _make_mock_model()
        loader = MagicMock(return_value=mock_model)
        service = EmbeddingService(model_loader=loader)

        self.assertFalse(service.is_loaded)
        loader.assert_not_called()

        vec1 = service.embed_text("def hello(): return 'world'")
        self.assertTrue(service.is_loaded)
        loader.assert_called_once_with("all-MiniLM-L6-v2", "cpu")
        self.assertEqual(len(vec1), 384)

        vec2 = service.embed_text("class Greeter: pass")
        self.assertEqual(len(vec2), 384)
        loader.assert_called_once()

    def test_model_load_error_is_wrapped(self) -> None:
        def failing_loader(model_name: str, device: str) -> object:
            raise RuntimeError("offline cache missing")

        service = EmbeddingService(model_loader=failing_loader)
        with self.assertRaises(ModelLoadError):
            service.embed_text("hello world")
        self.assertFalse(service.is_loaded)

    def test_empty_inputs_handled_safely(self) -> None:
        loader = MagicMock(return_value=_make_mock_model())
        service = EmbeddingService(model_loader=loader)

        self.assertEqual(service.embed_texts([]), [])
        self.assertEqual(service.embed_chunks([]), [])
        loader.assert_not_called()

        with self.assertRaises(EmbeddingValidationError):
            service.embed_text("")
        with self.assertRaises(EmbeddingValidationError):
            service.embed_text("   \n\t  ")
        with self.assertRaises(EmbeddingValidationError):
            service.embed_texts(["valid", "   "])

    def test_dimension_and_finiteness_validation(self) -> None:
        wrong_dim_service = EmbeddingService(model_loader=lambda m, d: _make_mock_model(dim=128))
        with self.assertRaises(EmbeddingValidationError):
            wrong_dim_service.embed_text("dimension mismatch test")

        nan_model = MagicMock()
        nan_vec = _make_vector(1.0)
        nan_vec[0] = float("nan")
        nan_model.encode.return_value = [nan_vec]
        nan_service = EmbeddingService(model_loader=lambda m, d: nan_model)
        with self.assertRaises(EmbeddingValidationError):
            nan_service.embed_text("nan test")

    def test_encode_runtime_error_wrapped(self) -> None:
        bad_model = MagicMock()
        bad_model.encode.side_effect = RuntimeError("inference boom")
        service = EmbeddingService(model_loader=lambda m, d: bad_model)
        with self.assertRaises(EmbeddingError):
            service.embed_text("hello")

    def test_embed_chunks_preserves_metadata_and_uses_batch_size(self) -> None:
        mock_model = _make_mock_model()
        service = EmbeddingService(
            config=EmbeddingConfig(batch_size=8, model_name="all-MiniLM-L6-v2"),
            model_loader=lambda m, d: mock_model,
        )
        chunks = [
            CodeChunk(
                content="def add(a: int, b: int) -> int:\n    return a + b",
                file_path="src/math_utils.py",
                language="python",
                chunk_type="function",
                symbol_name="add",
                start_line=1,
                end_line=2,
            ),
            CodeChunk(
                content="class Calculator:\n    pass",
                file_path="src/calc.py",
                language="python",
                chunk_type="class",
                symbol_name="Calculator",
                start_line=10,
                end_line=11,
            ),
        ]

        embedded = service.embed_chunks(chunks)
        self.assertEqual(len(embedded), 2)

        for src, item in zip(chunks, embedded, strict=True):
            self.assertIsInstance(item, EmbeddedChunk)
            self.assertEqual(len(item.embedding), 384)
            self.assertEqual(item.embedding_dimension, 384)
            self.assertEqual(item.model_name, "all-MiniLM-L6-v2")
            self.assertEqual(item.file_path, src.file_path)
            self.assertEqual(item.language, src.language)
            self.assertEqual(item.chunk_type, src.chunk_type)
            self.assertEqual(item.symbol_name, src.symbol_name)
            self.assertEqual(item.start_line, src.start_line)
            self.assertEqual(item.end_line, src.end_line)
            self.assertEqual(item.content, src.content)

            meta = item.to_metadata()
            self.assertEqual(meta["file_path"], src.file_path)
            self.assertEqual(meta["start_line"], src.start_line)
            self.assertEqual(meta["end_line"], src.end_line)

        call_kwargs = mock_model.encode.call_args.kwargs
        self.assertEqual(call_kwargs["batch_size"], 8)
        self.assertTrue(call_kwargs["normalize_embeddings"])
        self.assertFalse(call_kwargs["show_progress_bar"])

    def test_embed_chunks_rejects_empty_chunk_content(self) -> None:
        service = EmbeddingService(model_loader=lambda m, d: _make_mock_model())
        empty_chunk = CodeChunk(
            content="   ",
            file_path="empty.py",
            language="python",
            chunk_type="line_window",
            symbol_name=None,
            start_line=1,
            end_line=1,
        )
        with self.assertRaises(EmbeddingValidationError):
            service.embed_chunks([empty_chunk])

    def test_format_chunk_for_embedding_contains_metadata(self) -> None:
        chunk = CodeChunk(
            content="def greet(): return 'hi'",
            file_path="app/greeter.py",
            language="python",
            chunk_type="function",
            symbol_name="greet",
            start_line=3,
            end_line=4,
        )
        formatted = format_chunk_for_embedding(chunk)
        self.assertIn("File: app/greeter.py", formatted)
        self.assertIn("Language: python", formatted)
        self.assertIn("Type: function", formatted)
        self.assertIn("Symbol: greet", formatted)
        self.assertIn("Lines: 3-4", formatted)
        self.assertIn("def greet(): return 'hi'", formatted)


if __name__ == "__main__":
    unittest.main()
