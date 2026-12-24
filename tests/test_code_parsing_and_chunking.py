"""Unit tests for rag_engine.parsers and rag_engine.chunking."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from rag_engine.chunking import ChunkingConfig, CodeChunk, CodeChunker
from rag_engine.ingestion import LoadedFile
from rag_engine.parsers import detect_language, parse_python_file, parse_python_source


SAMPLE_PYTHON = '''\
def top_level(x: int) -> int:
    return x + 1


async def async_helper() -> str:
    return "ok"


def outer() -> int:
    def inner() -> int:
        return 42

    return inner()


class Service:
    def __init__(self, name: str) -> None:
        self.name = name

    @staticmethod
    def greet(who: str) -> str:
        return f"hi {who}"

    async def fetch(self) -> dict[str, str]:
        return {"name": self.name}

    class Nested:
        def ping(self) -> str:
            return "pong"
'''


class TestLanguageDetector(unittest.TestCase):
    """Tests for extension- and filename-based language detection."""

    def test_known_extensions_and_filenames(self) -> None:
        cases = {
            "src/app.py": "python",
            "types/models.pyi": "python",
            "web\\components\\App.tsx": "typescript",
            "web/index.js": "javascript",
            "cmd/main.go": "go",
            "src/lib.rs": "rust",
            "README.md": "markdown",
            "Dockerfile": "dockerfile",
            "infra/Makefile": "makefile",
            "build/CMakeLists.txt": "cmake",
            "data/file.unknownext": "unknown",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(detect_language(path), expected)


class TestPythonParser(unittest.TestCase):
    """Tests for Python AST parsing."""

    def test_extracts_classes_functions_and_methods_with_lines(self) -> None:
        result = parse_python_source(SAMPLE_PYTHON, file_path="src\\service.py")
        self.assertTrue(result.is_valid)
        self.assertIsNone(result.error)
        self.assertEqual(result.file_path, "src/service.py")
        self.assertEqual(result.language, "python")

        by_name = {sym.symbol_name: sym for sym in result.symbols}

        self.assertIn("top_level", by_name)
        self.assertEqual(by_name["top_level"].symbol_type, "function")
        self.assertEqual(by_name["top_level"].start_line, 1)
        self.assertEqual(by_name["top_level"].end_line, 2)

        self.assertEqual(by_name["async_helper"].symbol_type, "async_function")
        self.assertEqual(by_name["outer.inner"].symbol_type, "function")

        self.assertEqual(by_name["Service"].symbol_type, "class")
        self.assertIsNone(by_name["Service"].parent_name)

        self.assertEqual(by_name["Service.__init__"].symbol_type, "method")
        self.assertEqual(by_name["Service.__init__"].parent_name, "Service")

        greet = by_name["Service.greet"]
        self.assertEqual(greet.symbol_type, "method")
        self.assertTrue(greet.source_code.startswith("    @staticmethod"))

        self.assertEqual(by_name["Service.fetch"].symbol_type, "async_method")
        self.assertEqual(by_name["Service.Nested"].symbol_type, "class")
        self.assertEqual(by_name["Service.Nested.ping"].symbol_type, "method")

    def test_empty_and_whitespace_files_are_valid(self) -> None:
        for content in ("", "   \n\t\n"):
            result = parse_python_source(content, file_path="empty.py")
            self.assertTrue(result.is_valid)
            self.assertEqual(result.symbols, [])

    def test_invalid_syntax_and_null_bytes_handled_safely(self) -> None:
        bad = parse_python_source("def broken(:\n    pass\n", file_path="bad.py")
        self.assertFalse(bad.is_valid)
        self.assertEqual(bad.symbols, [])
        self.assertIsNotNone(bad.error)

        null_src = parse_python_source("x = 1\x00y = 2", file_path="null.py")
        self.assertFalse(null_src.is_valid)
        self.assertEqual(null_src.symbols, [])

    def test_crlf_line_endings_and_missing_file(self) -> None:
        crlf_src = "def hello():\r\n    return 1\r\n"
        result = parse_python_source(crlf_src, file_path="win.py")
        self.assertTrue(result.is_valid)
        self.assertEqual(len(result.symbols), 1)
        self.assertNotIn("\r", result.symbols[0].source_code)
        self.assertEqual(result.symbols[0].start_line, 1)
        self.assertEqual(result.symbols[0].end_line, 2)

        missing = parse_python_file("does/not/exist.py")
        self.assertFalse(missing.is_valid)
        self.assertIsNotNone(missing.error)


class TestCodeChunker(unittest.TestCase):
    """Tests for AST-based and line-based fallback chunking."""

    def test_invalid_chunking_config_rejected(self) -> None:
        with self.assertRaises(ValueError):
            ChunkingConfig(chunk_size_lines=0)
        with self.assertRaises(ValueError):
            ChunkingConfig(chunk_size_lines=10, chunk_overlap_lines=-1)
        with self.assertRaises(ValueError):
            ChunkingConfig(chunk_size_lines=10, chunk_overlap_lines=10)
        with self.assertRaises(ValueError):
            ChunkingConfig(max_symbol_chunk_lines=0)

    def test_python_chunks_preserve_metadata_and_no_duplicates(self) -> None:
        chunker = CodeChunker()
        chunks = chunker.chunk_source(SAMPLE_PYTHON, file_path="pkg\\service.py")
        self.assertTrue(len(chunks) > 0)

        keys = [
            (
                c.file_path,
                c.language,
                c.chunk_type,
                c.symbol_name,
                c.start_line,
                c.end_line,
            )
            for c in chunks
        ]
        self.assertEqual(len(keys), len(set(keys)))

        for chunk in chunks:
            self.assertIsInstance(chunk, CodeChunk)
            self.assertEqual(chunk.file_path, "pkg/service.py")
            self.assertEqual(chunk.language, "python")
            self.assertIsNotNone(chunk.symbol_name)
            self.assertGreaterEqual(chunk.start_line, 1)
            self.assertGreaterEqual(chunk.end_line, chunk.start_line)

    def test_unsupported_language_line_fallback_and_boundaries(self) -> None:
        lines = [f"line {i}" for i in range(1, 13)]
        source = "\n".join(lines)
        chunker = CodeChunker(
            ChunkingConfig(chunk_size_lines=5, chunk_overlap_lines=2)
        )
        chunks = chunker.chunk_source(source, file_path="notes/data.xyz")

        self.assertEqual(
            [(c.start_line, c.end_line) for c in chunks],
            [(1, 5), (4, 8), (7, 11), (10, 12)],
        )
        for chunk in chunks:
            self.assertEqual(chunk.language, "unknown")
            self.assertEqual(chunk.chunk_type, "line_window")
            self.assertIsNone(chunk.symbol_name)
            self.assertEqual(chunk.file_path, "notes/data.xyz")

    def test_large_python_symbol_splits_with_metadata(self) -> None:
        body = "\n".join(f"    value_{i} = {i}" for i in range(1, 15))
        source = f"def big_func() -> None:\n{body}\n"
        chunker = CodeChunker(
            ChunkingConfig(
                chunk_size_lines=6,
                chunk_overlap_lines=2,
                max_symbol_chunk_lines=6,
            )
        )
        chunks = chunker.chunk_source(source, file_path="big.py")
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertEqual(chunk.chunk_type, "function")
            self.assertEqual(chunk.symbol_name, "big_func")
            self.assertEqual(chunk.language, "python")

    def test_empty_invalid_binary_and_missing_files_handled_safely(self) -> None:
        chunker = CodeChunker(ChunkingConfig(chunk_size_lines=5, chunk_overlap_lines=1))

        self.assertEqual(chunker.chunk_source("", file_path="empty.py"), [])
        self.assertEqual(chunker.chunk_source("   \n\n", file_path="blank.js"), [])
        self.assertEqual(chunker.chunk_source("abc\x00def", file_path="bin.py"), [])

        # Invalid Python syntax falls back safely to line chunks without raising.
        invalid_chunks = chunker.chunk_source(
            "def broken(:\n    x = 1\n", file_path="broken.py"
        )
        self.assertEqual(len(invalid_chunks), 1)
        self.assertEqual(invalid_chunks[0].chunk_type, "line_window")
        self.assertEqual(invalid_chunks[0].language, "python")

        self.assertEqual(chunker.chunk_file("missing/file.py"), [])

    def test_chunk_loaded_file_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            py_file = Path(tmp) / "example.py"
            py_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            loaded = LoadedFile(
                relative_path="src/example.py",
                absolute_path=py_file,
                extension=".py",
                size_bytes=py_file.stat().st_size,
            )
            chunks = CodeChunker().chunk_loaded_file(loaded)
            self.assertEqual(len(chunks), 1)
            self.assertEqual(chunks[0].file_path, "src/example.py")
            self.assertEqual(chunks[0].symbol_name, "add")
            self.assertEqual(chunks[0].chunk_type, "function")
            self.assertEqual((chunks[0].start_line, chunks[0].end_line), (1, 2))


if __name__ == "__main__":
    unittest.main()
