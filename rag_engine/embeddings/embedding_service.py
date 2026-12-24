"""Modular CPU-friendly embedding generation service for RepoLens AI.

Uses Sentence Transformers (default: ``all-MiniLM-L6-v2``, 384 dimensions) with
lazy model loading, batch embedding for ``CodeChunk`` instances, dimension
validation, metadata preservation, and cosine similarity comparison.

This module never executes code from ingested repositories.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from rag_engine.chunking.code_chunker import CodeChunk

DEFAULT_MODEL_NAME = "all-MiniLM-L6-v2"
DEFAULT_EMBEDDING_DIMENSION = 384
DEFAULT_BATCH_SIZE = 32
DEFAULT_DEVICE = "cpu"


class EmbeddingError(Exception):
    """Base exception for embedding service failures."""


class ModelLoadError(EmbeddingError):
    """Raised when the Sentence Transformer model cannot be imported or loaded."""


class EmbeddingValidationError(EmbeddingError):
    """Raised when inputs or generated embeddings fail validation."""


@dataclass(frozen=True)
class EmbeddingConfig:
    """Configuration for the embedding generation service."""

    model_name: str = DEFAULT_MODEL_NAME
    embedding_dimension: int = DEFAULT_EMBEDDING_DIMENSION
    batch_size: int = DEFAULT_BATCH_SIZE
    device: str = DEFAULT_DEVICE
    normalize_embeddings: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.model_name, str) or not self.model_name.strip():
            raise ValueError("model_name must be a non-empty string.")
        if self.embedding_dimension < 1:
            raise ValueError("embedding_dimension must be at least 1.")
        if self.batch_size < 1:
            raise ValueError("batch_size must be at least 1.")
        if not isinstance(self.device, str) or not self.device.strip():
            raise ValueError("device must be a non-empty string.")


@dataclass(frozen=True)
class EmbeddedChunk:
    """A ``CodeChunk`` paired with its validated embedding vector and metadata."""

    embedding: list[float]
    content: str
    file_path: str
    language: str
    chunk_type: str
    symbol_name: str | None
    start_line: int
    end_line: int
    model_name: str
    embedding_dimension: int

    def to_metadata(self) -> dict[str, Any]:
        """Return a serializable dictionary of chunk and embedding metadata."""
        return {
            "file_path": self.file_path,
            "language": self.language,
            "chunk_type": self.chunk_type,
            "symbol_name": self.symbol_name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "model_name": self.model_name,
            "embedding_dimension": self.embedding_dimension,
        }


def cosine_similarity(
    vector_a: Sequence[float],
    vector_b: Sequence[float],
) -> float:
    """Compute cosine similarity between two equal-length numeric vectors.

    Returns ``0.0`` if either vector has zero magnitude.
    """
    if len(vector_a) == 0 or len(vector_b) == 0:
        raise ValueError("Vectors must not be empty.")
    if len(vector_a) != len(vector_b):
        raise ValueError(
            f"Vector dimension mismatch: {len(vector_a)} vs {len(vector_b)}."
        )

    dot = 0.0
    norm_a_sq = 0.0
    norm_b_sq = 0.0

    for a_val, b_val in zip(vector_a, vector_b, strict=True):
        a = float(a_val)
        b = float(b_val)
        if not math.isfinite(a) or not math.isfinite(b):
            raise ValueError("Vectors must contain only finite numbers.")
        dot += a * b
        norm_a_sq += a * a
        norm_b_sq += b * b

    if norm_a_sq == 0.0 or norm_b_sq == 0.0:
        return 0.0

    return dot / (math.sqrt(norm_a_sq) * math.sqrt(norm_b_sq))


def format_chunk_for_embedding(chunk: CodeChunk) -> str:
    """Build an informative text representation for embedding a code chunk."""
    header_parts = [
        f"File: {chunk.file_path}",
        f"Language: {chunk.language}",
        f"Type: {chunk.chunk_type}",
    ]
    if chunk.symbol_name:
        header_parts.append(f"Symbol: {chunk.symbol_name}")
    header_parts.append(f"Lines: {chunk.start_line}-{chunk.end_line}")
    return "\n".join(header_parts) + f"\n\n{chunk.content}"


def _default_model_loader(model_name: str, device: str) -> Any:
    """Lazily import and instantiate ``SentenceTransformer`` on the target device."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name, device=device)


def _to_float_matrix(raw_embeddings: Any) -> list[list[float]]:
    """Convert encoder output (numpy array or nested sequence) to ``list[list[float]]``."""
    if hasattr(raw_embeddings, "tolist"):
        raw_embeddings = raw_embeddings.tolist()

    if not isinstance(raw_embeddings, Sequence) or isinstance(
        raw_embeddings, (str, bytes)
    ):
        raise EmbeddingValidationError("Model output must be a sequence of vectors.")

    if len(raw_embeddings) == 0:
        return []

    first = raw_embeddings[0]
    if isinstance(first, (int, float)):
        return [[float(v) for v in raw_embeddings]]

    matrix: list[list[float]] = []
    for row in raw_embeddings:
        if hasattr(row, "tolist"):
            row = row.tolist()
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)):
            raise EmbeddingValidationError("Each embedding vector must be a sequence.")
        matrix.append([float(v) for v in row])
    return matrix


class EmbeddingService:
    """Generate and validate text and code-chunk embeddings on CPU."""

    def __init__(
        self,
        config: EmbeddingConfig | None = None,
        model_loader: Callable[[str, str], Any] | None = None,
    ) -> None:
        self.config = config or EmbeddingConfig()
        self._model_loader = model_loader or _default_model_loader
        self._model: Any | None = None

    @property
    def is_loaded(self) -> bool:
        """Return True when the underlying embedding model has been loaded."""
        return self._model is not None

    def load_model(self) -> Any:
        """Lazily load and cache the configured Sentence Transformer model."""
        if self._model is None:
            try:
                self._model = self._model_loader(
                    self.config.model_name, self.config.device
                )
            except Exception as exc:
                raise ModelLoadError(
                    f"Failed to load embedding model {self.config.model_name!r} "
                    f"on device {self.config.device!r}: {exc}"
                ) from exc
        return self._model

    def _validate_vectors(
        self,
        vectors: list[list[float]],
        expected_count: int,
    ) -> list[list[float]]:
        """Verify vector count, configured dimensionality, and numeric finiteness."""
        if len(vectors) != expected_count:
            raise EmbeddingValidationError(
                f"Expected {expected_count} embedding(s), got {len(vectors)}."
            )

        expected_dim = self.config.embedding_dimension
        for idx, vector in enumerate(vectors):
            if len(vector) != expected_dim:
                raise EmbeddingValidationError(
                    f"Embedding at index {idx} has dimension {len(vector)}; "
                    f"expected {expected_dim}."
                )
            if not all(math.isfinite(val) for val in vector):
                raise EmbeddingValidationError(
                    f"Embedding at index {idx} contains non-finite values."
                )

        return vectors

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate validated embeddings for a batch of text inputs.

        Returns an empty list without loading the model if ``texts`` is empty.
        """
        if len(texts) == 0:
            return []

        cleaned_texts: list[str] = []
        for idx, item in enumerate(texts):
            if not isinstance(item, str) or not item.strip():
                raise EmbeddingValidationError(
                    f"Text input at index {idx} must be a non-empty string."
                )
            cleaned_texts.append(item)

        model = self.load_model()

        try:
            raw_output = model.encode(
                cleaned_texts,
                batch_size=self.config.batch_size,
                normalize_embeddings=self.config.normalize_embeddings,
                show_progress_bar=False,
            )
        except EmbeddingError:
            raise
        except Exception as exc:
            raise EmbeddingError(
                f"Embedding generation failed for batch of {len(cleaned_texts)} item(s): {exc}"
            ) from exc

        vectors = _to_float_matrix(raw_output)
        return self._validate_vectors(vectors, expected_count=len(cleaned_texts))

    def embed_text(self, text: str) -> list[float]:
        """Generate a validated embedding vector for a single text string."""
        if not isinstance(text, str) or not text.strip():
            raise EmbeddingValidationError("Text input must be a non-empty string.")
        return self.embed_texts([text])[0]

    def embed_chunks(self, chunks: Sequence[CodeChunk]) -> list[EmbeddedChunk]:
        """Generate embeddings for a batch of ``CodeChunk`` objects.

        Preserves all source metadata (file path, language, chunk type, symbol
        name, and line numbers). Returns an empty list without loading the model
        if ``chunks`` is empty.
        """
        if len(chunks) == 0:
            return []

        texts_to_embed: list[str] = []
        for idx, chunk in enumerate(chunks):
            if not isinstance(chunk.content, str) or not chunk.content.strip():
                raise EmbeddingValidationError(
                    f"CodeChunk at index {idx} ({chunk.file_path}) has empty content."
                )
            texts_to_embed.append(format_chunk_for_embedding(chunk))

        vectors = self.embed_texts(texts_to_embed)

        return [
            EmbeddedChunk(
                embedding=vector,
                content=chunk.content,
                file_path=chunk.file_path,
                language=chunk.language,
                chunk_type=chunk.chunk_type,
                symbol_name=chunk.symbol_name,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                model_name=self.config.model_name,
                embedding_dimension=len(vector),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
