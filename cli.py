"""Simple CLI demonstration for RepoLens AI indexing and RAG Q&A.

Examples (Windows PowerShell):
    .\\.venv\\Scripts\\python.exe cli.py index --repo-id demo --zip path\\to\\repo.zip
    .\\.venv\\Scripts\\python.exe cli.py index --repo-id demo --github https://github.com/owner/repo
    .\\.venv\\Scripts\\python.exe cli.py ask --repo-id demo --question "How does ingestion work?"
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from rag_engine.generation import (
    DEFAULT_GROQ_MODEL,
    GroqConfig,
    GroqLLMClient,
    GroqServiceError,
    RAGConfig,
    RAGPipeline,
)
from rag_engine.retrieval import (
    DEFAULT_COLLECTION_NAME,
    DEFAULT_QDRANT_URL,
    DEFAULT_VECTOR_SIZE,
    QdrantConfig,
    QdrantVectorStore,
    VectorStoreError,
)


def _build_vector_store(
    qdrant_url: str | None = None,
    collection_name: str | None = None,
) -> QdrantVectorStore:
    load_dotenv(override=False)
    url = qdrant_url or os.getenv("QDRANT_URL", DEFAULT_QDRANT_URL)
    collection = collection_name or os.getenv(
        "QDRANT_COLLECTION_NAME", DEFAULT_COLLECTION_NAME
    )
    vector_size = int(os.getenv("QDRANT_VECTOR_SIZE", str(DEFAULT_VECTOR_SIZE)))
    api_key = os.getenv("QDRANT_API_KEY") or None
    return QdrantVectorStore(
        config=QdrantConfig(
            url=url,
            collection_name=collection,
            vector_size=vector_size,
            api_key=api_key,
        )
    )


def _cmd_index(args: argparse.Namespace) -> int:
    store = _build_vector_store(args.qdrant_url, args.collection)
    pipeline = RAGPipeline(vector_store=store)

    def log_progress(message: str) -> None:
        print(f"[index] {message}")

    if args.zip:
        stats = pipeline.index_repository_zip(
            repository_id=args.repo_id,
            zip_path=Path(args.zip),
            progress_callback=log_progress,
        )
    else:
        stats = pipeline.index_repository_github(
            repository_id=args.repo_id,
            repo_url=args.github,
            progress_callback=log_progress,
        )

    print("\n=== Indexing Summary ===")
    print(f"Repository ID          : {stats.repository_id}")
    print(f"Source Type            : {stats.source_type}")
    print(f"Source                 : {stats.source}")
    print(f"Files Loaded           : {stats.files_loaded}")
    print(f"Sensitive Files Skipped: {stats.files_skipped_sensitive}")
    print(f"Chunks Created         : {stats.chunks_created}")
    print(f"Secret Chunks Skipped  : {stats.chunks_skipped_sensitive}")
    print(f"Chunks Indexed         : {stats.chunks_indexed}")
    print(f"Elapsed Time           : {stats.elapsed_seconds:.2f}s")
    return 0


def _cmd_ask(args: argparse.Namespace) -> int:
    store = _build_vector_store(args.qdrant_url, args.collection)
    groq_config = GroqConfig.from_env(model_override=args.model)
    llm_client = GroqLLMClient(config=groq_config)
    pipeline = RAGPipeline(
        vector_store=store,
        llm_client=llm_client,
        config=RAGConfig(
            default_top_k=args.top_k,
            similarity_threshold=args.threshold,
        ),
    )

    response = pipeline.ask(
        repository_id=args.repo_id,
        question=args.question,
        top_k=args.top_k,
        similarity_threshold=args.threshold,
        language=args.language,
        file_path=args.file_path,
    )

    print("\n=== Answer ===")
    print(response.answer)

    print("\n=== Citations ===")
    if not response.citations:
        print("None (no verified citations).")
    else:
        for citation in response.citations:
            symbol = f" | symbol={citation.symbol_name}" if citation.symbol_name else ""
            print(
                f"[{citation.citation_id}] {citation.file_path}:"
                f"{citation.start_line}-{citation.end_line} "
                f"({citation.language}{symbol}) | score={citation.score:.4f}"
            )
            preview = citation.snippet.splitlines()[0] if citation.snippet else ""
            if preview:
                print(f"    {preview}")

    if response.invalid_citation_ids:
        print(
            "\n[warning] Unverified citation tags ignored: "
            + ", ".join(response.invalid_citation_ids)
        )

    print("\n=== Metadata ===")
    print(f"Repository ID       : {response.repository_id}")
    print(f"Model               : {response.model_name}")
    print(f"Retrieved Chunks    : {response.retrieved_count}")
    print(f"Insufficient Context: {response.insufficient_context}")
    print(f"Response Time       : {response.response_time_seconds:.2f}s")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repolens-cli",
        description="RepoLens AI Phase 6 CLI: index repositories and ask grounded questions.",
    )
    parser.add_argument("--qdrant-url", default=None, help="Override QDRANT_URL.")
    parser.add_argument(
        "--collection",
        default=None,
        help="Override QDRANT_COLLECTION_NAME.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    index_parser = subparsers.add_parser("index", help="Index a ZIP or GitHub repository.")
    index_parser.add_argument("--repo-id", required=True, help="Logical repository ID.")
    source_group = index_parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--zip", help="Path to a local ZIP archive.")
    source_group.add_argument("--github", help="Public GitHub HTTPS repository URL.")
    index_parser.set_defaults(func=_cmd_index)

    ask_parser = subparsers.add_parser("ask", help="Ask a question about an indexed repository.")
    ask_parser.add_argument("--repo-id", required=True, help="Indexed repository ID.")
    ask_parser.add_argument("--question", required=True, help="Question to answer.")
    ask_parser.add_argument("--top-k", type=int, default=5, help="Max chunks to retrieve.")
    ask_parser.add_argument(
        "--threshold",
        type=float,
        default=0.25,
        help="Minimum cosine similarity threshold.",
    )
    ask_parser.add_argument("--language", default=None, help="Optional language filter.")
    ask_parser.add_argument("--file-path", default=None, help="Optional file path filter.")
    ask_parser.add_argument(
        "--model",
        default=None,
        help=f"Override GROQ_MODEL (default: {DEFAULT_GROQ_MODEL}).",
    )
    ask_parser.set_defaults(func=_cmd_ask)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (GroqServiceError, VectorStoreError, ValueError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[error] Unexpected failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
