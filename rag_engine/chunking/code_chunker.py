"""Code-aware and fallback line-based chunking for RepoLens AI.

Python files are parsed with ``ast`` to produce symbol-level chunks (classes,
functions, methods) preserving line ranges and metadata. Unsupported languages,
scripts without symbols, and unparseable source files safely fall back to
configurable line-based sliding-window chunking.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from rag_engine.parsers import detect_language, parse_python_source

if TYPE_CHECKING:
    from rag_engine.ingestion.repository_loader import LoadedFile


@dataclass(frozen=True)
class ChunkingConfig:
    """Configurable chunk size and overlap parameters."""

    chunk_size_lines: int = 80
    chunk_overlap_lines: int = 15
    max_symbol_chunk_lines: int = 200

    def __post_init__(self) -> None:
        if self.chunk_size_lines < 1:
            raise ValueError("chunk_size_lines must be at least 1.")
        if self.chunk_overlap_lines < 0:
            raise ValueError("chunk_overlap_lines cannot be negative.")
        if self.chunk_overlap_lines >= self.chunk_size_lines:
            raise ValueError(
                "chunk_overlap_lines must be strictly less than chunk_size_lines."
            )
        if self.max_symbol_chunk_lines < 1:
            raise ValueError("max_symbol_chunk_lines must be at least 1.")


@dataclass(frozen=True)
class CodeChunk:
    """A single code chunk with preserved source metadata."""

    content: str
    file_path: str
    language: str
    chunk_type: str
    symbol_name: str | None
    start_line: int
    end_line: int


def _deduplicate_chunks(chunks: list[CodeChunk]) -> list[CodeChunk]:
    """Remove duplicate chunks while preserving original ordering."""
    deduped: list[CodeChunk] = []
    seen: set[tuple[str, str, str, str | None, int, int, str]] = set()
    for chunk in chunks:
        key = (
            chunk.file_path,
            chunk.language,
            chunk.chunk_type,
            chunk.symbol_name,
            chunk.start_line,
            chunk.end_line,
            chunk.content,
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(chunk)
    return deduped


class CodeChunker:
    """Chunk source files into structured ``CodeChunk`` objects."""

    def __init__(self, config: ChunkingConfig | None = None) -> None:
        self.config = config or ChunkingConfig()

    def chunk_lines(
        self,
        source: str,
        file_path: str,
        language: str,
        *,
        chunk_type: str = "line_window",
        symbol_name: str | None = None,
        start_line_offset: int = 1,
        chunk_size: int | None = None,
        overlap: int | None = None,
    ) -> list[CodeChunk]:
        """Split source text into overlapping line-based chunks."""
        if not source or "\x00" in source or not source.strip():
            return []

        size = self.config.chunk_size_lines if chunk_size is None else chunk_size
        ovlp = self.config.chunk_overlap_lines if overlap is None else overlap

        if size < 1:
            raise ValueError("chunk_size must be at least 1.")
        if ovlp < 0 or ovlp >= size:
            raise ValueError("overlap must be >= 0 and strictly less than chunk_size.")

        normalized_path = str(file_path).replace("\\", "/")
        lines = source.replace("\r\n", "\n").replace("\r", "\n").splitlines()
        total_lines = len(lines)
        if total_lines == 0:
            return []

        chunks: list[CodeChunk] = []
        step = size - ovlp
        start_idx = 0

        while start_idx < total_lines:
            end_idx = min(total_lines, start_idx + size)
            content = "\n".join(lines[start_idx:end_idx])
            if content.strip():
                chunks.append(
                    CodeChunk(
                        content=content,
                        file_path=normalized_path,
                        language=language,
                        chunk_type=chunk_type,
                        symbol_name=symbol_name,
                        start_line=start_line_offset + start_idx,
                        end_line=start_line_offset + end_idx - 1,
                    )
                )
            if end_idx >= total_lines:
                break
            start_idx += step

        return _deduplicate_chunks(chunks)

    def chunk_source(
        self,
        source: str,
        file_path: str,
        language: str | None = None,
    ) -> list[CodeChunk]:
        """Chunk source code using AST parsing for Python and line fallback otherwise."""
        normalized_path = str(file_path).replace("\\", "/")

        if not isinstance(source, str) or "\x00" in source or not source.strip():
            return []

        detected_language = (
            language.lower() if language is not None else detect_language(normalized_path)
        )

        if detected_language == "python":
            parse_result = parse_python_source(source, file_path=normalized_path)
            if parse_result.is_valid and parse_result.symbols:
                chunks: list[CodeChunk] = []
                for sym in parse_result.symbols:
                    line_count = sym.end_line - sym.start_line + 1
                    if line_count <= self.config.max_symbol_chunk_lines:
                        if sym.source_code.strip():
                            chunks.append(
                                CodeChunk(
                                    content=sym.source_code,
                                    file_path=normalized_path,
                                    language="python",
                                    chunk_type=sym.symbol_type,
                                    symbol_name=sym.symbol_name,
                                    start_line=sym.start_line,
                                    end_line=sym.end_line,
                                )
                            )
                    else:
                        chunks.extend(
                            self.chunk_lines(
                                sym.source_code,
                                file_path=normalized_path,
                                language="python",
                                chunk_type=sym.symbol_type,
                                symbol_name=sym.symbol_name,
                                start_line_offset=sym.start_line,
                            )
                        )
                return _deduplicate_chunks(chunks)

        # Fallback for unsupported languages, symbol-less scripts, or invalid Python.
        return self.chunk_lines(
            source,
            file_path=normalized_path,
            language=detected_language,
            chunk_type="line_window",
            symbol_name=None,
        )

    def chunk_file(
        self,
        file_path: str | Path,
        relative_path: str | None = None,
        language: str | None = None,
    ) -> list[CodeChunk]:
        """Read a file safely from disk and return its chunks."""
        path = Path(file_path)
        display_path = (
            str(relative_path).replace("\\", "/")
            if relative_path is not None
            else path.as_posix()
        )

        if not path.exists() or not path.is_file():
            return []

        try:
            source = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return []

        return self.chunk_source(source, file_path=display_path, language=language)

    def chunk_loaded_file(self, loaded_file: LoadedFile) -> list[CodeChunk]:
        """Chunk a ``LoadedFile`` produced by ``RepositoryLoader``."""
        return self.chunk_file(
            file_path=loaded_file.absolute_path,
            relative_path=loaded_file.relative_path,
        )
