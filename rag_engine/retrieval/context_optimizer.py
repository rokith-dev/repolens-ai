"""Context selection, deduplication, token budgeting, and repository overview retrieval."""

from __future__ import annotations

from collections.abc import Sequence

from rag_engine.retrieval.hybrid_retriever import RetrievalCandidate
from rag_engine.retrieval.qdrant_store import SearchResult

_OVERVIEW_PRIORITY_NAMES = (
    "readme.md",
    "readme.rst",
    "readme.txt",
    "pyproject.toml",
    "setup.py",
    "package.json",
    "__init__.py",
    "main.py",
    "app.py",
    "cli.py",
)


def estimate_tokens(text: str) -> int:
    """Fast conservative token estimate (~4 characters per token)."""
    return max(1, (len(text) + 3) // 4)


def _ranges_overlap(a: RetrievalCandidate, b: RetrievalCandidate) -> bool:
    if a.file_path != b.file_path:
        return False
    overlap = min(a.end_line, b.end_line) - max(a.start_line, b.start_line) + 1
    if overlap <= 0:
        return False
    len_a = max(1, a.end_line - a.start_line + 1)
    len_b = max(1, b.end_line - b.start_line + 1)
    # Suppress only strongly overlapping ranges (>70% of the smaller chunk).
    return (overlap / min(len_a, len_b)) > 0.7


def select_overview_candidates(
    documents: Sequence[SearchResult],
    *,
    limit: int = 8,
) -> list[RetrievalCandidate]:
    """Select diverse high-signal repository overview chunks (README, config, core modules)."""
    if not documents:
        return []

    def priority_key(doc: SearchResult) -> tuple[int, str, int]:
        lower_path = doc.file_path.lower()
        name = lower_path.split("/")[-1]
        if name.startswith("readme"):
            rank = 0
        elif name in ("pyproject.toml", "setup.py", "package.json"):
            rank = 1
        elif name == "__init__.py" and "src/" in lower_path:
            rank = 2
        elif name in _OVERVIEW_PRIORITY_NAMES:
            rank = 3
        elif lower_path.startswith("src/") and doc.chunk_type in ("class", "function"):
            rank = 4
        else:
            rank = 5
        return (rank, doc.file_path, doc.start_line)

    ordered = sorted(documents, key=priority_key)
    selected: list[RetrievalCandidate] = []
    per_file_count: dict[str, int] = {}

    for doc in ordered:
        # Enforce file diversity so overview answers never come from a single file.
        count = per_file_count.get(doc.file_path, 0)
        if count >= 2:
            continue
        per_file_count[doc.file_path] = count + 1
        selected.append(
            RetrievalCandidate(
                point_id=doc.point_id,
                repository_id=doc.repository_id,
                file_path=doc.file_path,
                language=doc.language,
                symbol_name=doc.symbol_name,
                chunk_type=doc.chunk_type,
                content=doc.content,
                start_line=doc.start_line,
                end_line=doc.end_line,
                model_name=doc.model_name,
                retrieval_rank=len(selected) + 1,
            )
        )
        if len(selected) >= limit:
            break

    return selected


def optimize_context(
    candidates: Sequence[RetrievalCandidate],
    *,
    max_chunks: int = 8,
    token_budget: int = 3500,
    prefer_diversity: bool = False,
    max_per_file: int = 3,
) -> list[RetrievalCandidate]:
    """Deduplicate, suppress heavy overlaps, diversify, and enforce token budget."""
    selected: list[RetrievalCandidate] = []
    seen_ids: set[str] = set()
    per_file: dict[str, int] = {}
    used_tokens = 0

    for cand in candidates:
        if cand.point_id in seen_ids:
            continue
        if any(_ranges_overlap(cand, prev) for prev in selected):
            continue
        if prefer_diversity and per_file.get(cand.file_path, 0) >= max_per_file:
            continue

        chunk_tokens = estimate_tokens(cand.content) + 32  # include header metadata overhead
        if selected and (used_tokens + chunk_tokens > token_budget):
            continue

        selected.append(cand)
        seen_ids.add(cand.point_id)
        per_file[cand.file_path] = per_file.get(cand.file_path, 0) + 1
        used_tokens += chunk_tokens

        if len(selected) >= max_chunks:
            break

    return selected
