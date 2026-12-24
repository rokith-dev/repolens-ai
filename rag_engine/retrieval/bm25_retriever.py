"""Repository-aware, code-tokenized BM25 keyword retrieval for RepoLens AI.

Builds per-repository BM25 indexes lazily from existing Qdrant payloads (zero
re-embedding required), uses a thread-safe bounded LRU cache, and never executes
imported repository code.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from qdrant_client.models import FieldCondition, Filter, MatchValue
from rank_bm25 import BM25Okapi

from rag_engine.retrieval.qdrant_store import QdrantVectorStore, SearchResult

# Matches dotted identifiers, file paths, or plain word identifiers.
_COMPOUND_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+(?:[./\\-][A-Za-z0-9_]+)*")
_CAMEL_BOUNDARY_RE_1 = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_BOUNDARY_RE_2 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_SPLIT_PUNCT_RE = re.compile(r"[./\\_-]+")


_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
        "from", "how", "in", "is", "it", "of", "on", "or", "that", "the",
        "this", "to", "what", "when", "where", "which", "who", "why", "with",
        "work", "works", "explain", "show", "tell", "me", "about", "using",
        "between", "repository", "repo", "project", "code", "file",
    }
)


def tokenize_code(text: str, *, remove_stopwords: bool = False) -> list[str]:
    """Tokenize source code and identifiers while preserving exact symbols.

    Examples:
        ``Command.invoke`` -> ``['command.invoke', 'command', 'invoke']``
        ``getUserById``    -> ``['getuserbyid', 'get', 'user', 'by', 'id']``
        ``src/click/core.py`` -> ``['src/click/core.py', 'src', 'click', 'core', 'py']``
    """
    if not text:
        return []

    tokens: list[str] = []
    for raw in _COMPOUND_TOKEN_RE.findall(text):
        lowered = raw.lower()
        tokens.append(lowered)

        # Split dotted/path/snake/kebab segments and camelCase/PascalCase parts.
        parts = _SPLIT_PUNCT_RE.split(raw)
        for part in parts:
            if not part:
                continue
            part_lower = part.lower()
            if part_lower != lowered:
                tokens.append(part_lower)

            camel_split = _CAMEL_BOUNDARY_RE_2.sub(r"\1 \2", part)
            camel_split = _CAMEL_BOUNDARY_RE_1.sub(r"\1 \2", camel_split)
            for sub in camel_split.split():
                sub_lower = sub.lower()
                if sub_lower and sub_lower != part_lower and sub_lower != lowered:
                    tokens.append(sub_lower)

    if remove_stopwords:
        filtered = [t for t in tokens if t not in _STOPWORDS]
        return filtered if filtered else tokens
    return tokens


@dataclass(frozen=True)
class BM25SearchResult:
    """A single BM25 lexical retrieval result with chunk metadata."""

    point_id: str
    score: float
    repository_id: str
    file_path: str
    language: str
    symbol_name: str | None
    chunk_type: str
    content: str
    start_line: int
    end_line: int
    model_name: str | None = None


@dataclass
class _RepoBM25Index:
    documents: list[SearchResult]
    bm25: BM25Okapi


def _build_document_text(doc: SearchResult) -> str:
    """Combine code and metadata fields (boosting symbol and file path slightly)."""
    parts: list[str] = [
        doc.file_path,
        doc.language,
        doc.chunk_type,
    ]
    if doc.symbol_name:
        # Repeat symbol name twice so exact symbol matches carry strong lexical weight.
        parts.extend([doc.symbol_name, doc.symbol_name])
    parts.append(doc.content)
    return "\n".join(parts)


class BM25Retriever:
    """Thread-safe, bounded-memory BM25 keyword retriever scoped per repository."""

    def __init__(
        self,
        vector_store: QdrantVectorStore | None = None,
        *,
        max_cached_repos: int = 8,
        scroll_batch_size: int = 512,
    ) -> None:
        if max_cached_repos < 1:
            raise ValueError("max_cached_repos must be at least 1.")
        self.vector_store = vector_store
        self.max_cached_repos = max_cached_repos
        self.scroll_batch_size = scroll_batch_size
        self._cache: OrderedDict[str, _RepoBM25Index] = OrderedDict()
        self._lock = threading.RLock()

    def index_documents(
        self,
        repository_id: str,
        documents: Sequence[SearchResult],
    ) -> None:
        """Build or replace the BM25 index for ``repository_id`` from documents."""
        repo_id = repository_id.strip()
        if not repo_id:
            raise ValueError("repository_id must be a non-empty string.")

        docs = [d for d in documents if d.repository_id == repo_id]
        if not docs:
            self.invalidate(repo_id)
            return

        tokenized_corpus = [tokenize_code(_build_document_text(d)) for d in docs]
        # Guarantee every document has at least one token so BM25Okapi never divides by zero.
        tokenized_corpus = [t if t else ["_empty_"] for t in tokenized_corpus]
        bm25 = BM25Okapi(tokenized_corpus)

        with self._lock:
            self._cache[repo_id] = _RepoBM25Index(documents=docs, bm25=bm25)
            self._cache.move_to_end(repo_id)
            while len(self._cache) > self.max_cached_repos:
                self._cache.popitem(last=False)

    def invalidate(self, repository_id: str) -> None:
        """Remove a repository's cached BM25 index (e.g., on delete or re-index)."""
        with self._lock:
            self._cache.pop(repository_id.strip(), None)

    def list_documents(self, repository_id: str) -> list[SearchResult]:
        """Return indexed documents for a repository (used by overview retrieval)."""
        index = self._get_or_load_index(repository_id)
        if index is None:
            return []
        return list(index.documents)

    def _load_documents_from_qdrant(self, repository_id: str) -> list[SearchResult]:
        if self.vector_store is None:
            return []

        client = self.vector_store._ensure_ready()
        repo_filter = Filter(
            must=[
                FieldCondition(
                    key="repository_id",
                    match=MatchValue(value=repository_id),
                )
            ]
        )

        docs: list[SearchResult] = []
        offset: Any = None
        while True:
            points, next_offset = client.scroll(
                collection_name=self.vector_store.config.collection_name,
                scroll_filter=repo_filter,
                limit=self.scroll_batch_size,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for pt in points:
                payload = getattr(pt, "payload", None) or {}
                docs.append(
                    SearchResult(
                        point_id=str(pt.id),
                        score=0.0,
                        repository_id=str(payload.get("repository_id", "")),
                        file_path=str(payload.get("file_path", "")),
                        language=str(payload.get("language", "")),
                        symbol_name=payload.get("symbol_name"),
                        chunk_type=str(payload.get("chunk_type", "")),
                        content=str(payload.get("content", "")),
                        start_line=int(payload.get("start_line", 0)),
                        end_line=int(payload.get("end_line", 0)),
                        model_name=payload.get("model_name"),
                    )
                )
            if next_offset is None or not points:
                break
            offset = next_offset
        return docs

    def _get_or_load_index(self, repository_id: str) -> _RepoBM25Index | None:
        repo_id = repository_id.strip()
        with self._lock:
            cached = self._cache.get(repo_id)
            if cached is not None:
                self._cache.move_to_end(repo_id)
                return cached

        docs = self._load_documents_from_qdrant(repo_id)
        if not docs:
            return None
        self.index_documents(repo_id, docs)
        with self._lock:
            return self._cache.get(repo_id)

    def search(
        self,
        repository_id: str,
        query: str,
        *,
        top_k: int = 20,
        language: str | None = None,
        file_path: str | None = None,
    ) -> list[BM25SearchResult]:
        """Run code-aware BM25 search scoped strictly to ``repository_id``."""
        repo_id = repository_id.strip()
        if not repo_id:
            raise ValueError("repository_id must be a non-empty string.")
        if not query or not query.strip():
            return []
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        index = self._get_or_load_index(repo_id)
        if index is None:
            return []

        query_tokens = tokenize_code(query, remove_stopwords=True)
        if not query_tokens:
            return []

        scores = index.bm25.get_scores(query_tokens)
        lang_filter = language.strip().lower() if language and language.strip() else None
        path_filter = (
            file_path.replace("\\", "/").strip()
            if file_path and file_path.strip()
            else None
        )

        scored: list[tuple[float, str, SearchResult]] = []
        for doc, score in zip(index.documents, scores, strict=True):
            numeric_score = float(score)
            if numeric_score <= 0.0:
                continue
            if doc.repository_id != repo_id:
                continue
            if lang_filter and doc.language.lower() != lang_filter:
                continue
            if path_filter and doc.file_path != path_filter:
                continue
            scored.append((numeric_score, doc.point_id, doc))

        # Deterministic ranking: highest score first, tie-break by point_id.
        scored.sort(key=lambda item: (-item[0], item[1]))

        return [
            BM25SearchResult(
                point_id=doc.point_id,
                score=score,
                repository_id=doc.repository_id,
                file_path=doc.file_path,
                language=doc.language,
                symbol_name=doc.symbol_name,
                chunk_type=doc.chunk_type,
                content=doc.content,
                start_line=doc.start_line,
                end_line=doc.end_line,
                model_name=doc.model_name,
            )
            for score, _pid, doc in scored[:top_k]
        ]
