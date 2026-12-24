"""Safe static code analyzer extracting symbols, imports, inheritance, and calls.

Never executes, imports, or dynamically evaluates repository code.
- Python: full AST analysis (modules, classes, functions, methods, constructors,
  imports with relative/alias resolution, decorators, inheritance, direct and
  attribute/method calls, __all__ exports).
- JavaScript / TypeScript: lightweight regex-based partial extraction (imports,
  classes, functions) clearly tagged with ``resolution_status='inferred'``.
- Other languages: module node only (unsupported for AST symbol extraction).
"""

from __future__ import annotations

import ast
import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from rag_engine.generation import is_sensitive_file_path
from rag_engine.ingestion import DEFAULT_IGNORED_DIRS
from rag_engine.parsers import detect_language

MAX_ANALYZABLE_FILE_BYTES = 512 * 1024
MAX_ANALYZABLE_FILES = 2_000

_JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[\s\S]*?\s+from\s+)?|require\s*\(\s*)['"]([^'"]+)['"]"""
)
_JS_CLASS_RE = re.compile(r"^\s*(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)", re.M)
_JS_FUNC_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)",
    re.M,
)

SUPPORTED_FULL_LANGUAGES: frozenset[str] = frozenset({"python"})
SUPPORTED_PARTIAL_LANGUAGES: frozenset[str] = frozenset({"javascript", "typescript"})


def make_symbol_id(
    repository_id: str,
    file_path: str,
    symbol_type: str,
    qualified_name: str,
    start_line: int,
) -> str:
    raw = f"{repository_id}:{file_path}:{symbol_type}:{qualified_name}:{start_line}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"sym_{digest}"


@dataclass(frozen=True)
class ExtractedSymbol:
    id: str
    repository_id: str
    file_path: str
    symbol_name: str
    qualified_name: str
    symbol_type: str
    language: str
    start_line: int
    end_line: int
    parent_symbol: str | None = None
    signature: str | None = None
    decorators: tuple[str, ...] = ()
    bases: tuple[str, ...] = ()
    is_exported: bool = False


@dataclass(frozen=True)
class ExtractedRelationship:
    repository_id: str
    source_id: str
    target_id: str | None
    target_name: str
    relationship_type: str
    resolution_status: str  # "resolved" | "inferred" | "external" | "unresolved"
    source_file: str
    source_line: int
    is_external: bool = False


@dataclass
class RepositoryAnalysisResult:
    repository_id: str
    symbols: list[ExtractedSymbol] = field(default_factory=list)
    relationships: list[ExtractedRelationship] = field(default_factory=list)
    files_analyzed: int = 0
    supported_languages: dict[str, int] = field(default_factory=dict)


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = [arg.arg for arg in node.args.posonlyargs]
    if args:
        args.append("/")
    args.extend(arg.arg for arg in node.args.args)
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    elif node.args.kwonlyargs:
        args.append("*")
    args.extend(arg.arg for arg in node.args.kwonlyargs)
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    return f"{prefix}{node.name}({', '.join(args)})"


def _decorator_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_decorator_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return _decorator_name(node.func)
    return "decorator"


def _base_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_base_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Subscript):
        return _base_name(node.value)
    return ""


def _call_target_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name):
            return f"{node.value.id}.{node.attr}"
        return node.attr
    return None


def _module_name_from_path(rel_path: str) -> str:
    """Convert e.g. ``src/click/core.py`` -> ``click.core``."""
    p = rel_path.replace("\\", "/")
    if p.startswith("src/"):
        p = p[4:]
    if p.endswith(".py"):
        p = p[:-3]
    if p.endswith("/__init__"):
        p = p[:-9]
    return p.replace("/", ".").strip(".")


def _resolve_relative_module(
    current_rel_path: str, module: str | None, level: int
) -> str:
    current_mod = _module_name_from_path(current_rel_path)
    is_pkg_init = current_rel_path.replace("\\", "/").endswith("/__init__.py")
    parts = current_mod.split(".") if current_mod else []
    if not is_pkg_init and parts:
        parts = parts[:-1]
    drop = max(0, level - 1)
    if drop > 0:
        parts = parts[:-drop] if drop <= len(parts) else []
    if module:
        parts.extend(module.split("."))
    return ".".join(p for p in parts if p)


def _extract_python_all_exports(tree: ast.Module) -> set[str]:
    exports: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    if isinstance(stmt.value, (ast.List, ast.Tuple, ast.Set)):
                        for elt in stmt.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                exports.add(elt.value)
    return exports


def _analyze_python_file(
    repo_id: str,
    rel_path: str,
    source: str,
) -> tuple[
    list[ExtractedSymbol],
    list[tuple[str, str, int]],  # raw imports: (target_module, alias_or_name, line)
    list[tuple[str, str, int]],  # raw calls: (caller_symbol_id, target_name, line)
    list[tuple[str, str, int]],  # raw inherits: (class_symbol_id, base_name, line)
    list[ExtractedRelationship],
    dict[str, str],  # local alias map -> full imported name
]:
    symbols: list[ExtractedSymbol] = []
    raw_imports: list[tuple[str, str, int]] = []
    raw_calls: list[tuple[str, str, int]] = []
    raw_inherits: list[tuple[str, str, int]] = []
    local_rels: list[ExtractedRelationship] = []
    alias_map: dict[str, str] = {}

    mod_name = _module_name_from_path(rel_path) or PurePosixPath(rel_path).stem
    line_count = max(1, len(source.splitlines()))
    mod_id = make_symbol_id(repo_id, rel_path, "module", mod_name, 1)
    symbols.append(
        ExtractedSymbol(
            id=mod_id,
            repository_id=repo_id,
            file_path=rel_path,
            symbol_name=PurePosixPath(rel_path).name,
            qualified_name=mod_name,
            symbol_type="module",
            language="python",
            start_line=1,
            end_line=line_count,
            parent_symbol=None,
            signature=None,
            is_exported=True,
        )
    )

    try:
        tree = ast.parse(source, filename=rel_path)
    except (SyntaxError, ValueError, RecursionError):
        return symbols, raw_imports, raw_calls, raw_inherits, local_rels, alias_map

    all_exports = _extract_python_all_exports(tree)

    for stmt in ast.walk(tree):
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                raw_imports.append((alias.name, alias.asname or alias.name.split(".")[0], stmt.lineno))
                alias_map[alias.asname or alias.name.split(".")[0]] = alias.name
        elif isinstance(stmt, ast.ImportFrom):
            resolved_mod = (
                _resolve_relative_module(rel_path, stmt.module, stmt.level)
                if stmt.level > 0
                else (stmt.module or "")
            )
            if resolved_mod:
                raw_imports.append((resolved_mod, resolved_mod, stmt.lineno))
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                full = f"{resolved_mod}.{alias.name}" if resolved_mod else alias.name
                alias_map[alias.asname or alias.name] = full

    def collect_calls(body: list[ast.stmt], caller_id: str) -> None:
        for stmt in body:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Call):
                    target = _call_target_name(node.func)
                    if target:
                        raw_calls.append((caller_id, target, node.lineno))

    def visit_body(
        body: list[ast.stmt],
        parent_id: str,
        parent_qname: str | None,
        parent_kind: str | None,
    ) -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                qname = f"{parent_qname}.{stmt.name}" if parent_qname else stmt.name
                decorators = tuple(_decorator_name(d) for d in stmt.decorator_list)
                bases = tuple(b for b in (_base_name(x) for x in stmt.bases) if b)
                end_line = max(stmt.lineno, stmt.end_lineno or stmt.lineno)
                sym_id = make_symbol_id(repo_id, rel_path, "class", qname, stmt.lineno)
                is_exp = (not stmt.name.startswith("_")) if not all_exports else (stmt.name in all_exports)
                symbols.append(
                    ExtractedSymbol(
                        id=sym_id,
                        repository_id=repo_id,
                        file_path=rel_path,
                        symbol_name=stmt.name,
                        qualified_name=qname,
                        symbol_type="class",
                        language="python",
                        start_line=stmt.lineno,
                        end_line=end_line,
                        parent_symbol=parent_qname,
                        signature=f"class {stmt.name}({', '.join(bases)})" if bases else f"class {stmt.name}",
                        decorators=decorators,
                        bases=bases,
                        is_exported=is_exp,
                    )
                )
                local_rels.append(
                    ExtractedRelationship(
                        repository_id=repo_id,
                        source_id=parent_id,
                        target_id=sym_id,
                        target_name=qname,
                        relationship_type="CONTAINS" if parent_kind == "class" else "DEFINES",
                        resolution_status="resolved",
                        source_file=rel_path,
                        source_line=stmt.lineno,
                    )
                )
                if is_exp and stmt.name in all_exports:
                    local_rels.append(
                        ExtractedRelationship(
                            repository_id=repo_id,
                            source_id=mod_id,
                            target_id=sym_id,
                            target_name=stmt.name,
                            relationship_type="EXPORTS",
                            resolution_status="resolved",
                            source_file=rel_path,
                            source_line=stmt.lineno,
                        )
                    )
                for base in bases:
                    raw_inherits.append((sym_id, base, stmt.lineno))
                visit_body(stmt.body, sym_id, qname, "class")

            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_async = isinstance(stmt, ast.AsyncFunctionDef)
                if parent_kind == "class":
                    sym_type = (
                        "constructor"
                        if stmt.name == "__init__"
                        else ("async_method" if is_async else "method")
                    )
                else:
                    sym_type = "async_function" if is_async else "function"

                qname = f"{parent_qname}.{stmt.name}" if parent_qname else stmt.name
                decorators = tuple(_decorator_name(d) for d in stmt.decorator_list)
                end_line = max(stmt.lineno, stmt.end_lineno or stmt.lineno)
                sym_id = make_symbol_id(repo_id, rel_path, sym_type, qname, stmt.lineno)
                is_exp = (
                    parent_kind is None
                    and ((not stmt.name.startswith("_")) if not all_exports else (stmt.name in all_exports))
                )
                symbols.append(
                    ExtractedSymbol(
                        id=sym_id,
                        repository_id=repo_id,
                        file_path=rel_path,
                        symbol_name=stmt.name,
                        qualified_name=qname,
                        symbol_type=sym_type,
                        language="python",
                        start_line=stmt.lineno,
                        end_line=end_line,
                        parent_symbol=parent_qname,
                        signature=_format_signature(stmt),
                        decorators=decorators,
                        is_exported=is_exp,
                    )
                )
                local_rels.append(
                    ExtractedRelationship(
                        repository_id=repo_id,
                        source_id=parent_id,
                        target_id=sym_id,
                        target_name=qname,
                        relationship_type="CONTAINS" if parent_kind == "class" else "DEFINES",
                        resolution_status="resolved",
                        source_file=rel_path,
                        source_line=stmt.lineno,
                    )
                )
                if is_exp and stmt.name in all_exports:
                    local_rels.append(
                        ExtractedRelationship(
                            repository_id=repo_id,
                            source_id=mod_id,
                            target_id=sym_id,
                            target_name=stmt.name,
                            relationship_type="EXPORTS",
                            resolution_status="resolved",
                            source_file=rel_path,
                            source_line=stmt.lineno,
                        )
                    )
                collect_calls(stmt.body, sym_id)
                visit_body(stmt.body, sym_id, qname, "function")

    visit_body(tree.body, mod_id, None, None)
    return symbols, raw_imports, raw_calls, raw_inherits, local_rels, alias_map


def _analyze_js_ts_file(
    repo_id: str, rel_path: str, source: str, language: str
) -> tuple[list[ExtractedSymbol], list[ExtractedRelationship]]:
    """Lightweight partial extraction for JavaScript/TypeScript (regex-based)."""
    symbols: list[ExtractedSymbol] = []
    rels: list[ExtractedRelationship] = []
    line_count = max(1, len(source.splitlines()))
    mod_id = make_symbol_id(repo_id, rel_path, "module", rel_path, 1)
    symbols.append(
        ExtractedSymbol(
            id=mod_id,
            repository_id=repo_id,
            file_path=rel_path,
            symbol_name=PurePosixPath(rel_path).name,
            qualified_name=rel_path,
            symbol_type="module",
            language=language,
            start_line=1,
            end_line=line_count,
            is_exported=True,
        )
    )
    for match in _JS_CLASS_RE.finditer(source):
        name = match.group(1)
        line = source.count("\n", 0, match.start()) + 1
        sid = make_symbol_id(repo_id, rel_path, "class", name, line)
        symbols.append(
            ExtractedSymbol(
                id=sid, repository_id=repo_id, file_path=rel_path, symbol_name=name,
                qualified_name=name, symbol_type="class", language=language,
                start_line=line, end_line=line, signature=f"class {name}",
            )
        )
        rels.append(
            ExtractedRelationship(
                repository_id=repo_id, source_id=mod_id, target_id=sid,
                target_name=name, relationship_type="DEFINES",
                resolution_status="inferred", source_file=rel_path, source_line=line,
            )
        )
    for match in _JS_FUNC_RE.finditer(source):
        name = match.group(1)
        params = match.group(2).strip()
        line = source.count("\n", 0, match.start()) + 1
        sid = make_symbol_id(repo_id, rel_path, "function", name, line)
        symbols.append(
            ExtractedSymbol(
                id=sid, repository_id=repo_id, file_path=rel_path, symbol_name=name,
                qualified_name=name, symbol_type="function", language=language,
                start_line=line, end_line=line, signature=f"function {name}({params})",
            )
        )
        rels.append(
            ExtractedRelationship(
                repository_id=repo_id, source_id=mod_id, target_id=sid,
                target_name=name, relationship_type="DEFINES",
                resolution_status="inferred", source_file=rel_path, source_line=line,
            )
        )
    for match in _JS_IMPORT_RE.finditer(source):
        target = match.group(1)
        line = source.count("\n", 0, match.start()) + 1
        is_ext = not target.startswith(".")
        rels.append(
            ExtractedRelationship(
                repository_id=repo_id, source_id=mod_id, target_id=None,
                target_name=target, relationship_type="IMPORTS",
                resolution_status="external" if is_ext else "inferred",
                source_file=rel_path, source_line=line, is_external=is_ext,
            )
        )
    return symbols, rels


def analyze_repository_directory(
    repository_id: str,
    root_dir: Path,
) -> RepositoryAnalysisResult:
    """Statically analyze a repository snapshot directory without executing any code."""
    result = RepositoryAnalysisResult(repository_id=repository_id)
    resolved_root = root_dir.resolve()
    if not resolved_root.exists() or not resolved_root.is_dir():
        return result

    module_to_id: dict[str, str] = {}
    qname_to_ids: dict[str, list[str]] = {}
    name_to_ids: dict[str, list[str]] = {}
    py_pending_imports: list[tuple[str, str, str, int]] = []
    py_pending_calls: list[tuple[str, str, str, int]] = []
    py_pending_inherits: list[tuple[str, str, str, int]] = []
    alias_maps_by_file: dict[str, dict[str, str]] = {}

    ignored_lower = {d.lower() for d in DEFAULT_IGNORED_DIRS}

    for current_root, dir_names, file_names in os.walk(resolved_root, followlinks=False):
        current_path = Path(current_root)
        dir_names[:] = [
            d
            for d in dir_names
            if d.lower() not in ignored_lower and not (current_path / d).is_symlink()
        ]

        for fname in sorted(file_names):
            if result.files_analyzed >= MAX_ANALYZABLE_FILES:
                break
            fpath = current_path / fname
            if fpath.is_symlink():
                continue
            resolved_file = fpath.resolve()
            if not resolved_file.is_relative_to(resolved_root):
                continue

            rel_path = resolved_file.relative_to(resolved_root).as_posix()
            if is_sensitive_file_path(rel_path):
                continue

            try:
                if resolved_file.stat().st_size > MAX_ANALYZABLE_FILE_BYTES:
                    continue
                raw = resolved_file.read_bytes()
                if b"\x00" in raw:
                    continue
                source = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            except (OSError, UnicodeDecodeError):
                continue

            language = detect_language(rel_path)
            if language == "python":
                result.files_analyzed += 1
                result.supported_languages["python"] = result.supported_languages.get("python", 0) + 1
                syms, raw_imps, raw_calls, raw_inh, local_rels, aliases = _analyze_python_file(
                    repository_id, rel_path, source
                )
                result.symbols.extend(syms)
                result.relationships.extend(local_rels)
                alias_maps_by_file[rel_path] = aliases

                mod_id = syms[0].id
                mod_qname = syms[0].qualified_name
                module_to_id[mod_qname] = mod_id
                for s in syms:
                    qname_to_ids.setdefault(s.qualified_name, []).append(s.id)
                    name_to_ids.setdefault(s.symbol_name, []).append(s.id)

                for target_mod, _alias, line in raw_imps:
                    py_pending_imports.append((mod_id, rel_path, target_mod, line))
                for caller_id, target_name, line in raw_calls:
                    py_pending_calls.append((caller_id, rel_path, target_name, line))
                for cls_id, base_name, line in raw_inh:
                    py_pending_inherits.append((cls_id, rel_path, base_name, line))

            elif language in SUPPORTED_PARTIAL_LANGUAGES:
                result.files_analyzed += 1
                result.supported_languages[language] = result.supported_languages.get(language, 0) + 1
                syms, rels = _analyze_js_ts_file(repository_id, rel_path, source, language)
                result.symbols.extend(syms)
                result.relationships.extend(rels)
                for s in syms:
                    qname_to_ids.setdefault(s.qualified_name, []).append(s.id)
                    name_to_ids.setdefault(s.symbol_name, []).append(s.id)

    # Resolve Python imports (internal vs external packages)
    seen_edges: set[tuple[str, str | None, str, str, int]] = set()
    for mod_id, rel_path, target_mod, line in py_pending_imports:
        target_id = module_to_id.get(target_mod)
        if target_id is None:
            # Check parent module match for `from pkg.mod import ...`
            parts = target_mod.split(".")
            while len(parts) > 1 and target_id is None:
                parts.pop()
                target_id = module_to_id.get(".".join(parts))
        is_ext = target_id is None
        status = "resolved" if target_id is not None else "external"
        key = (mod_id, target_id, target_mod, "IMPORTS", line)
        if key in seen_edges:
            continue
        seen_edges.add(key)
        result.relationships.append(
            ExtractedRelationship(
                repository_id=repository_id,
                source_id=mod_id,
                target_id=target_id,
                target_name=target_mod,
                relationship_type="IMPORTS",
                resolution_status=status,
                source_file=rel_path,
                source_line=line,
                is_external=is_ext,
            )
        )

    # Resolve Python class inheritance
    for cls_id, rel_path, base_name, line in py_pending_inherits:
        aliases = alias_maps_by_file.get(rel_path, {})
        resolved_base = aliases.get(base_name, base_name)
        target_id: str | None = None
        status = "unresolved"

        cand_q = qname_to_ids.get(base_name) or qname_to_ids.get(resolved_base.split(".")[-1])
        if cand_q and len(cand_q) == 1:
            target_id = cand_q[0]
            status = "resolved"
        elif name_to_ids.get(base_name) and len(name_to_ids[base_name]) == 1:
            target_id = name_to_ids[base_name][0]
            status = "inferred"

        result.relationships.append(
            ExtractedRelationship(
                repository_id=repository_id,
                source_id=cls_id,
                target_id=target_id,
                target_name=base_name,
                relationship_type="INHERITS",
                resolution_status=status,
                source_file=rel_path,
                source_line=line,
                is_external=target_id is None,
            )
        )

    # Resolve Python function & method calls
    for caller_id, rel_path, target_name, line in py_pending_calls:
        if target_name.startswith("self."):
            attr = target_name.split(".", 1)[1]
            cands = name_to_ids.get(attr, [])
            if len(cands) == 1:
                target_id, status = cands[0], "inferred"
            else:
                continue  # skip highly ambiguous bare self.* calls
        else:
            aliases = alias_maps_by_file.get(rel_path, {})
            if target_name in qname_to_ids and len(qname_to_ids[target_name]) == 1:
                target_id, status = qname_to_ids[target_name][0], "resolved"
            elif target_name in aliases:
                alias_leaf = aliases[target_name].split(".")[-1]
                cands = qname_to_ids.get(alias_leaf) or name_to_ids.get(alias_leaf, [])
                if len(cands) == 1:
                    target_id, status = cands[0], "resolved"
                else:
                    continue
            else:
                cands = name_to_ids.get(target_name, [])
                if len(cands) == 1:
                    target_id, status = cands[0], "inferred"
                else:
                    continue  # skip builtins/ambiguous unresolved calls to keep graph clean

        if target_id == caller_id:
            continue
        key = (caller_id, target_id, target_name, "CALLS", line)
        if key in seen_edges:
            continue
        seen_edges.add(key)
        result.relationships.append(
            ExtractedRelationship(
                repository_id=repository_id,
                source_id=caller_id,
                target_id=target_id,
                target_name=target_name,
                relationship_type="CALLS",
                resolution_status=status,
                source_file=rel_path,
                source_line=line,
                is_external=False,
            )
        )

    return result
