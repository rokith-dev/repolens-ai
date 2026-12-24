"""Hybrid retrieval combining dense Qdrant search and BM25 using Reciprocal Rank Fusion."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from rag_engine.retrieval.bm25_retriever import BM25Retriever, BM25SearchResult
from rag_engine.retrieval.qdrant_store import QdrantVectorStore, SearchResult

DEFAULT_RRF_K = 60
DEFAULT_DENSE_LIMIT = 20
DEFAULT_BM25_LIMIT = 20
DEFAULT_FUSED_LIMIT = 30


@dataclass(frozen=True)
class RetrievalCandidate:
    """A unified retrieval candidate carrying separate scores from each stage."""

    point_id: str
    repository_id: str
    file_path: str
    language: str
    symbol_name: str | None
    chunk_type: str
    content: str
    start_line: int
    end_line: int
    dense_score: float | None = None
    bm25_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    retrieval_rank: int = 0
    model_name: str | None = None

    def to_search_result(self, *, score_override: float | None = None) -> SearchResult:
        """Convert to ``SearchResult`` preserving source metadata."""
        if score_override is not None:
            score = score_override
        elif self.dense_score is not None:
            score = self.dense_score
        elif self.rrf_score is not None:
            score = self.rrf_score
        elif self.bm25_score is not None:
            score = self.bm25_score
        else:
            score = 0.0

        return SearchResult(
            point_id=self.point_id,
            score=score,
            repository_id=self.repository_id,
            file_path=self.file_path,
            language=self.language,
            symbol_name=self.symbol_name,
            chunk_type=self.chunk_type,
            content=self.content,
            start_line=self.start_line,
            end_line=self.end_line,
            model_name=self.model_name,
        )


def reciprocal_rank_fusion(
    dense_results: Sequence[SearchResult],
    bm25_results: Sequence[BM25SearchResult],
    *,
    rrf_k: int = DEFAULT_RRF_K,
    limit: int = DEFAULT_FUSED_LIMIT,
) -> list[RetrievalCandidate]:
    """Fuse dense and BM25 ranked lists using Reciprocal Rank Fusion (RRF).

    Formula: ``RRF score = sum(1 / (rrf_k + rank))`` (1-indexed rank).
    Raw cosine similarity and BM25 scores are preserved separately and never
    summed directly because they live on different scales.
    """
    if rrf_k < 1:
        raise ValueError("rrf_k must be at least 1.")
    if limit < 1:
        raise ValueError("limit must be at least 1.")

    by_id: dict[str, RetrievalCandidate] = {}
    rrf_scores: dict[str, float] = {}

    for rank, item in enumerate(dense_results, start=1):
        pid = item.point_id
        rrf_scores[pid] = rrf_scores.get(pid, 0.0) + (1.0 / (rrf_k + rank))
        existing = by_id.get(pid)
        if existing is None:
            by_id[pid] = RetrievalCandidate(
                point_id=pid,
                repository_id=item.repository_id,
                file_path=item.file_path,
                language=item.language,
                symbol_name=item.symbol_name,
                chunk_type=item.chunk_type,
                content=item.content,
                start_line=item.start_line,
                end_line=item.end_line,
                dense_score=item.score,
                model_name=item.model_name,
            )
        elif existing.dense_score is None or item.score > existing.dense_score:
            by_id[pid] = RetrievalCandidate(
                **{**existing.__dict__, "dense_score": item.score}
            )

    for rank, item in enumerate(bm25_results, start=1):
        pid = item.point_id
        rrf_scores[pid] = rrf_scores.get(pid, 0.0) + (1.0 / (rrf_k + rank))
        existing = by_id.get(pid)
        if existing is None:
            by_id[pid] = RetrievalCandidate(
                point_id=pid,
                repository_id=item.repository_id,
                file_path=item.file_path,
                language=item.language,
                symbol_name=item.symbol_name,
                chunk_type=item.chunk_type,
                content=item.content,
                start_line=item.start_line,
                end_line=item.end_line,
                bm25_score=item.score,
                model_name=item.model_name,
            )
        elif existing.bm25_score is None or item.score > existing.bm25_score:
            by_id[pid] = RetrievalCandidate(
                **{**existing.__dict__, "bm25_score": item.score}
            )

    ranked_ids = sorted(
        by_id.keys(),
        key=lambda pid: (-rrf_scores[pid], pid),
    )[:limit]

    fused: list[RetrievalCandidate] = []
    for final_rank, pid in enumerate(ranked_ids, start=1):
        cand = by_id[pid]
        fused.append(
            RetrievalCandidate(
                **{
                    **cand.__dict__,
                    "rrf_score": round(rrf_scores[pid], 6),
                    "retrieval_rank": final_rank,
                }
            )
        )
    return fused


class HybridRetriever:
    """Combines dense Qdrant retrieval and BM25 lexical retrieval via RRF."""

    def __init__(
        self,
        vector_store: QdrantVectorStore,
        bm25_retriever: BM25Retriever | None = None,
        *,
        dense_limit: int = DEFAULT_DENSE_LIMIT,
        bm25_limit: int = DEFAULT_BM25_LIMIT,
        rrf_k: int = DEFAULT_RRF_K,
        fused_limit: int = DEFAULT_FUSED_LIMIT,
    ) -> None:
        self.vector_store = vector_store
        self.bm25_retriever = bm25_retriever or BM25Retriever(vector_store=vector_store)
        self.dense_limit = dense_limit
        self.bm25_limit = bm25_limit
        self.rrf_k = rrf_k
        self.fused_limit = fused_limit

    def retrieve(
        self,
        repository_id: str,
        queries: Sequence[str] | str,
        *,
        language: str | None = None,
        file_path: str | None = None,
        dense_limit: int | None = None,
        bm25_limit: int | None = None,
        fused_limit: int | None = None,
    ) -> tuple[list[RetrievalCandidate], int, int]:
        """Execute dense + BM25 search across one or more queries and fuse via RRF.

        Returns ``(fused_candidates, dense_candidate_count, bm25_candidate_count)``.
        """
        query_list = [queries] if isinstance(queries, str) else [q for q in queries if q.strip()]
        if not query_list:
            return [], 0, 0

        eff_dense = self.dense_limit if dense_limit is None else dense_limit
        eff_bm25 = self.bm25_limit if bm25_limit is None else bm25_limit
        eff_fused = self.fused_limit if fused_limit is None else fused_limit

        dense_by_id: dict[str, SearchResult] = {}
        bm25_by_id: dict[str, BM25SearchResult] = {}

        for q in query_list:
            dense_hits = self.vector_store.search(
                repository_id=repository_id,
                query=q,
                top_k=eff_dense,
                language=language,
                file_path=file_path,
            )
            for hit in dense_hits:
                if hit.repository_id != repository_id:
                    continue
                prev = dense_by_id.get(hit.point_id)
                if prev is None or hit.score > prev.score:
                    dense_by_id[hit.point_id] = hit

            bm25_hits = self.bm25_retriever.search(
                repository_id=repository_id,
                query=q,
                top_k=eff_bm25,
                language=language,
                file_path=file_path,
            )
            for hit in bm25_hits:
                if hit.repository_id != repository_id:
                    continue
                prev = bm25_by_id.get(hit.point_id)
                if prev is None or hit.score > prev.score:
                    bm25_by_id[hit.point_id] = hit

        dense_sorted = sorted(dense_by_id.values(), key=lambda r: (-r.score, r.point_id))
        bm25_sorted = sorted(bm25_by_id.values(), key=lambda r: (-r.score, r.point_id))

        fused = reciprocal_rank_fusion(
            dense_sorted,
            bm25_sorted,
            rrf_k=self.rrf_k,
            limit=eff_fused,
        )
        return fused, len(dense_sorted), len(bm25_sorted)
