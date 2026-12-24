"""Lazy-loaded CPU CrossEncoder reranker with graceful fallback to RRF rankings."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from rag_engine.retrieval.hybrid_retriever import RetrievalCandidate

logger = logging.getLogger(__name__)

DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
DEFAULT_RERANK_CANDIDATE_LIMIT = 12
DEFAULT_RERANK_BATCH_SIZE = 16
DEFAULT_RERANK_MAX_LENGTH = 256


@dataclass(frozen=True)
class RerankerConfig:
    model_name: str = DEFAULT_RERANKER_MODEL
    device: str = "cpu"
    batch_size: int = DEFAULT_RERANK_BATCH_SIZE
    max_candidates: int = DEFAULT_RERANK_CANDIDATE_LIMIT
    max_length: int = DEFAULT_RERANK_MAX_LENGTH

    def __post_init__(self) -> None:
        if not self.model_name.strip():
            raise ValueError("model_name must be non-empty.")
        if self.batch_size < 1:
            raise ValueError("batch_size must be at least 1.")
        if self.max_candidates < 1:
            raise ValueError("max_candidates must be at least 1.")
        if self.max_length < 32:
            raise ValueError("max_length must be at least 32.")


def _default_cross_encoder_loader(
    model_name: str, device: str, max_length: int
) -> Any:
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model_name, device=device, max_length=max_length)


def _format_candidate_for_rerank(cand: RetrievalCandidate) -> str:
    symbol = f" | Symbol: {cand.symbol_name}" if cand.symbol_name else ""
    header = f"File: {cand.file_path} | Language: {cand.language}{symbol}"
    return f"{header}\n{cand.content[:1500]}"


class CrossEncoderReranker:
    """Rerank retrieved candidates using a cached CPU CrossEncoder model."""

    def __init__(
        self,
        config: RerankerConfig | None = None,
        model_loader: Callable[[str, str, int], Any] | None = None,
    ) -> None:
        self.config = config or RerankerConfig()
        self._model_loader = model_loader or _default_cross_encoder_loader
        self._model: Any | None = None
        self._lock = threading.Lock()

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load_model(self) -> Any:
        with self._lock:
            if self._model is None:
                self._model = self._model_loader(
                    self.config.model_name,
                    self.config.device,
                    self.config.max_length,
                )
            return self._model

    def rerank(
        self,
        query: str,
        candidates: Sequence[RetrievalCandidate],
    ) -> tuple[list[RetrievalCandidate], bool]:
        """Score and reorder up to ``max_candidates`` candidates.

        Returns ``(ordered_candidates, used_reranker)``. Falls back gracefully
        to the input ordering (RRF) if model loading or scoring fails.
        """
        if not candidates or not query.strip():
            return list(candidates), False

        to_score = list(candidates[: self.config.max_candidates])
        remainder = list(candidates[self.config.max_candidates :])

        try:
            model = self.load_model()
            pairs = [(query, _format_candidate_for_rerank(c)) for c in to_score]
            raw_scores = model.predict(
                pairs,
                batch_size=self.config.batch_size,
                show_progress_bar=False,
            )
            scores = [float(s) for s in raw_scores]
            if len(scores) != len(to_score):
                raise ValueError("Reranker returned unexpected score count.")
        except Exception as exc:
            logger.warning("CrossEncoder reranking failed; falling back to RRF: %s", exc)
            return list(candidates), False

        scored_items = [
            RetrievalCandidate(**{**cand.__dict__, "rerank_score": score})
            for cand, score in zip(to_score, scores, strict=True)
        ]
        # Deterministic ordering: rerank score desc, then rrf score desc, then point_id asc.
        scored_items.sort(
            key=lambda c: (
                -(c.rerank_score if c.rerank_score is not None else -1e9),
                -(c.rrf_score if c.rrf_score is not None else 0.0),
                c.point_id,
            )
        )

        combined = scored_items + remainder
        reranked: list[RetrievalCandidate] = [
            RetrievalCandidate(**{**cand.__dict__, "retrieval_rank": idx})
            for idx, cand in enumerate(combined, start=1)
        ]
        return reranked, True
