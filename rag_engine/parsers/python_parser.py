"""Python source-code parser built on Python's standard-library ``ast`` module.

Extracts classes, functions, async functions, methods, and async methods along
with their exact 1-indexed source-code line ranges and text.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class CodeSymbol:
    """A structural code symbol extracted from a Python source file."""

    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    source_code: str
    parent_name: str | None = None


@dataclass
class PythonParseResult:
    """Result of parsing a Python source file with ``ast``."""

    file_path: str
    language: str = "python"
    symbols: list[CodeSymbol] = field(default_factory=list)
    is_valid: bool = True
    error: str | None = None


def _get_symbol_start_line(node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Return the 1-indexed start line, including decorators when present."""
    if node.decorator_list:
        return min(dec.lineno for dec in node.decorator_list)
    return node.lineno


def _normalize_source_lines(source: str) -> list[str]:
    """Split source text into normalized lines without trailing line endings."""
    return source.replace("\r\n", "\n").replace("\r", "\n").splitlines()


def _extract_symbols(
    tree: ast.Module,
    lines: list[str],
) -> list[CodeSymbol]:
    """Walk the AST with scope tracking to extract classes, functions, and methods."""
    symbols: list[CodeSymbol] = []
    seen: set[tuple[str, str, int, int]] = set()
    total_lines = len(lines)

    def add_symbol(
        node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        symbol_name: str,
        symbol_type: str,
        parent_name: str | None,
    ) -> None:
        start_line = max(1, _get_symbol_start_line(node))
        raw_end = node.end_lineno if node.end_lineno is not None else node.lineno
        end_line = min(total_lines, max(start_line, raw_end))

        key = (symbol_type, symbol_name, start_line, end_line)
        if key in seen:
            return
        seen.add(key)

        snippet = "\n".join(lines[start_line - 1 : end_line])
        symbols.append(
            CodeSymbol(
                symbol_name=symbol_name,
                symbol_type=symbol_type,
                start_line=start_line,
                end_line=end_line,
                source_code=snippet,
                parent_name=parent_name,
            )
        )

    def visit_body(
        body: list[ast.stmt],
        scope_stack: list[tuple[str, str]],
    ) -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                parent_name = ".".join(name for name, _ in scope_stack) or None
                full_name = f"{parent_name}.{stmt.name}" if parent_name else stmt.name
                add_symbol(stmt, full_name, "class", parent_name)
                visit_body(stmt.body, [*scope_stack, (stmt.name, "class")])
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                parent_name = ".".join(name for name, _ in scope_stack) or None
                parent_kind = scope_stack[-1][1] if scope_stack else None
                full_name = f"{parent_name}.{stmt.name}" if parent_name else stmt.name

                is_async = isinstance(stmt, ast.AsyncFunctionDef)
                if parent_kind == "class":
                    sym_type = "async_method" if is_async else "method"
                else:
                    sym_type = "async_function" if is_async else "function"

                add_symbol(stmt, full_name, sym_type, parent_name)
                visit_body(stmt.body, [*scope_stack, (stmt.name, "function")])

    visit_body(tree.body, [])
    return symbols


def parse_python_source(
    source: str,
    file_path: str = "<string>",
) -> PythonParseResult:
    """Parse Python source code and extract classes, functions, and methods.

    Empty or whitespace-only inputs are treated as valid with no symbols.
    Syntax errors, null bytes, or invalid AST inputs are captured safely and
    returned with ``is_valid=False``.
    """
    normalized_path = str(file_path).replace("\\", "/")

    if "\x00" in source:
        return PythonParseResult(
            file_path=normalized_path,
            symbols=[],
            is_valid=False,
            error="Source contains null bytes.",
        )

    if not source.strip():
        return PythonParseResult(file_path=normalized_path, symbols=[], is_valid=True)

    normalized_source = source.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized_source.splitlines()

    try:
        tree = ast.parse(normalized_source, filename=normalized_path)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return PythonParseResult(
            file_path=normalized_path,
            symbols=[],
            is_valid=False,
            error=f"{type(exc).__name__}: {exc}",
        )

    symbols = _extract_symbols(tree, lines)
    return PythonParseResult(
        file_path=normalized_path,
        symbols=symbols,
        is_valid=True,
    )


def parse_python_file(
    file_path: str | Path,
    relative_path: str | None = None,
) -> PythonParseResult:
    """Read and parse a Python file from disk safely."""
    path = Path(file_path)
    display_path = (
        str(relative_path).replace("\\", "/")
        if relative_path is not None
        else path.as_posix()
    )

    if not path.exists() or not path.is_file():
        return PythonParseResult(
            file_path=display_path,
            symbols=[],
            is_valid=False,
            error="File does not exist or is not a regular file.",
        )

    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return PythonParseResult(
            file_path=display_path,
            symbols=[],
            is_valid=False,
            error=f"{type(exc).__name__}: {exc}",
        )

    return parse_python_source(source, file_path=display_path)
