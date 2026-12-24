"""NetworkX-backed bounded graph traversal, architecture summary, and impact analysis."""

from __future__ import annotations

import threading
from collections import OrderedDict, deque
from collections.abc import Sequence
from typing import Any

import networkx as nx

DEFAULT_TRAVERSAL_DEPTH = 2
DEFAULT_MAX_NODES = 120
DEFAULT_MAX_EDGES = 240
MAX_CACHED_GRAPHS = 6


def build_networkx_graph(
    symbols: Sequence[Any],
    relationships: Sequence[Any],
) -> nx.DiGraph:
    """Build a directed NetworkX graph from persisted or extracted symbols & edges."""
    graph = nx.DiGraph()

    for sym in symbols:
        graph.add_node(
            sym.id,
            id=sym.id,
            name=sym.symbol_name,
            qualified_name=sym.qualified_name,
            symbol_type=sym.symbol_type,
            file_path=sym.file_path,
            language=sym.language,
            start_line=sym.start_line,
            end_line=sym.end_line,
            signature=sym.signature,
            is_external=False,
        )

    for rel in relationships:
        target_id = rel.target_id
        if not target_id:
            if rel.is_external:
                target_id = f"ext:{rel.target_name}"
                if not graph.has_node(target_id):
                    graph.add_node(
                        target_id,
                        id=target_id,
                        name=rel.target_name,
                        qualified_name=rel.target_name,
                        symbol_type="external",
                        file_path="",
                        language="",
                        start_line=0,
                        end_line=0,
                        signature=None,
                        is_external=True,
                    )
            else:
                continue

        if not graph.has_node(rel.source_id):
            continue
        if not graph.has_node(target_id):
            continue

        graph.add_edge(
            rel.source_id,
            target_id,
            relationship_type=rel.relationship_type,
            resolution_status=rel.resolution_status,
            source_file=rel.source_file,
            source_line=rel.source_line,
            is_external=bool(rel.is_external),
        )

    return graph


class GraphCache:
    """Thread-safe bounded LRU cache for per-repository NetworkX graphs."""

    def __init__(self, max_cached: int = MAX_CACHED_GRAPHS) -> None:
        self.max_cached = max_cached
        self._cache: OrderedDict[str, nx.DiGraph] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, repository_id: str) -> nx.DiGraph | None:
        with self._lock:
            graph = self._cache.get(repository_id)
            if graph is not None:
                self._cache.move_to_end(repository_id)
            return graph

    def put(self, repository_id: str, graph: nx.DiGraph) -> None:
        with self._lock:
            self._cache[repository_id] = graph
            self._cache.move_to_end(repository_id)
            while len(self._cache) > self.max_cached:
                self._cache.popitem(last=False)

    def invalidate(self, repository_id: str) -> None:
        with self._lock:
            self._cache.pop(repository_id, None)


def export_subgraph(
    graph: nx.DiGraph,
    *,
    focus_node_id: str | None = None,
    depth: int = DEFAULT_TRAVERSAL_DEPTH,
    max_nodes: int = DEFAULT_MAX_NODES,
    max_edges: int = DEFAULT_MAX_EDGES,
    relationship_type: str | None = None,
    language: str | None = None,
    include_external: bool = True,
) -> dict[str, Any]:
    """Export a bounded, filterable subgraph suitable for React Flow visualization."""
    rel_filter = relationship_type.upper() if relationship_type else None
    lang_filter = language.lower() if language else None

    if focus_node_id and graph.has_node(focus_node_id):
        visited: set[str] = {focus_node_id}
        queue: deque[tuple[str, int]] = deque([(focus_node_id, 0)])
        while queue and len(visited) < max_nodes:
            curr, d = queue.popleft()
            if d >= depth:
                continue
            neighbors = list(graph.successors(curr)) + list(graph.predecessors(curr))
            for nxt in neighbors:
                if nxt in visited:
                    continue
                if not include_external and graph.nodes[nxt].get("is_external"):
                    continue
                visited.add(nxt)
                queue.append((nxt, d + 1))
                if len(visited) >= max_nodes:
                    break
        selected_ids = visited
    else:
        # Rank nodes by degree so large repos display the most connected architecture first.
        candidates = [
            (nid, graph.degree(nid))
            for nid, data in graph.nodes(data=True)
            if (include_external or not data.get("is_external"))
            and (
                not lang_filter
                or data.get("is_external")
                or data.get("language", "").lower() == lang_filter
            )
        ]
        candidates.sort(key=lambda item: (-item[1], item[0]))
        selected_ids = {nid for nid, _ in candidates[:max_nodes]}

    nodes = [
        {"id": nid, **graph.nodes[nid]}
        for nid in sorted(selected_ids)
        if graph.has_node(nid)
    ]

    edges: list[dict[str, Any]] = []
    for src, dst, data in graph.edges(data=True):
        if src not in selected_ids or dst not in selected_ids:
            continue
        if rel_filter and data.get("relationship_type") != rel_filter:
            continue
        edges.append(
            {
                "id": f"{src}->{dst}:{data.get('relationship_type')}:{data.get('source_line', 0)}",
                "source": src,
                "target": dst,
                **data,
            }
        )
        if len(edges) >= max_edges:
            break

    return {
        "nodes": nodes,
        "edges": edges,
        "total_graph_nodes": graph.number_of_nodes(),
        "total_graph_edges": graph.number_of_edges(),
        "truncated": len(nodes) < graph.number_of_nodes(),
    }


def detect_circular_dependencies(
    graph: nx.DiGraph, *, max_cycles: int = 10
) -> list[list[str]]:
    """Detect circular module IMPORTS dependencies safely with a bounded cycle limit."""
    module_graph = nx.DiGraph()
    for src, dst, data in graph.edges(data=True):
        if data.get("relationship_type") != "IMPORTS":
            continue
        if data.get("is_external"):
            continue
        src_name = graph.nodes[src].get("qualified_name", src)
        dst_name = graph.nodes[dst].get("qualified_name", dst)
        if src_name != dst_name:
            module_graph.add_edge(src_name, dst_name)

    cycles: list[list[str]] = []
    for cycle in nx.simple_cycles(module_graph):
        cycles.append(cycle)
        if len(cycles) >= max_cycles:
            break
    return cycles


def build_architecture_summary(graph: nx.DiGraph) -> dict[str, Any]:
    """Summarize repository entry points, modules, dependencies, and hubs."""
    modules = [
        data
        for _, data in graph.nodes(data=True)
        if data.get("symbol_type") == "module" and not data.get("is_external")
    ]
    external_deps = sorted(
        {
            data.get("name", "")
            for _, data in graph.nodes(data=True)
            if data.get("is_external") and data.get("name")
        }
    )
    entry_points = [
        {
            "id": m["id"],
            "file_path": m["file_path"],
            "qualified_name": m["qualified_name"],
        }
        for m in modules
        if m["file_path"].split("/")[-1].lower()
        in ("main.py", "app.py", "cli.py", "__main__.py", "core.py", "__init__.py")
    ][:15]

    hub_candidates = [
        (
            nid,
            graph.in_degree(nid),
            graph.out_degree(nid),
            graph.nodes[nid],
        )
        for nid, data in graph.nodes(data=True)
        if not data.get("is_external")
        and data.get("symbol_type") in ("module", "class")
    ]
    hub_candidates.sort(key=lambda x: (-(x[1] + x[2]), x[0]))
    top_hubs = [
        {
            "id": nid,
            "name": data.get("qualified_name"),
            "file_path": data.get("file_path"),
            "symbol_type": data.get("symbol_type"),
            "in_degree": in_d,
            "out_degree": out_d,
        }
        for nid, in_d, out_d, data in hub_candidates[:12]
    ]

    cycles = detect_circular_dependencies(graph, max_cycles=10)
    internal_edges = sum(
        1 for _, _, d in graph.edges(data=True) if not d.get("is_external")
    )

    return {
        "module_count": len(modules),
        "internal_relationship_count": internal_edges,
        "external_dependency_count": len(external_deps),
        "external_dependencies": external_deps[:50],
        "entry_points": entry_points,
        "top_connected": top_hubs,
        "circular_dependencies": cycles,
    }


def analyze_symbol_impact(
    graph: nx.DiGraph,
    symbol_id: str,
    *,
    depth: int = 2,
    max_items: int = 50,
) -> dict[str, Any]:
    """Read-only static potential impact analysis for modifying ``symbol_id``."""
    if not graph.has_node(symbol_id):
        raise KeyError(symbol_id)

    visited: dict[str, int] = {}
    queue: deque[tuple[str, int]] = deque([(symbol_id, 0)])
    while queue and len(visited) < max_items:
        curr, d = queue.popleft()
        if d >= depth:
            continue
        for pred in graph.predecessors(curr):
            if pred == symbol_id or pred in visited:
                continue
            visited[pred] = d + 1
            queue.append((pred, d + 1))
            if len(visited) >= max_items:
                break

    dependent_functions: list[dict[str, Any]] = []
    dependent_classes: list[dict[str, Any]] = []
    dependent_modules: list[dict[str, Any]] = []
    related_tests: list[dict[str, Any]] = []

    for nid, hop in visited.items():
        data = graph.nodes[nid]
        if data.get("is_external"):
            continue
        entry = {
            "id": nid,
            "name": data.get("qualified_name"),
            "file_path": data.get("file_path"),
            "start_line": data.get("start_line"),
            "end_line": data.get("end_line"),
            "symbol_type": data.get("symbol_type"),
            "hop": hop,
        }
        fp_lower = (data.get("file_path") or "").lower()
        if "test" in fp_lower:
            related_tests.append(entry)
        elif data.get("symbol_type") in ("function", "async_function", "method", "async_method", "constructor"):
            dependent_functions.append(entry)
        elif data.get("symbol_type") == "class":
            dependent_classes.append(entry)
        elif data.get("symbol_type") == "module":
            dependent_modules.append(entry)

    return {
        "symbol": {"id": symbol_id, **graph.nodes[symbol_id]},
        "note": (
            "Potential impacts inferred from static analysis only. "
            "Dynamic dispatch and runtime reflection are not captured."
        ),
        "dependent_functions": dependent_functions,
        "dependent_classes": dependent_classes,
        "dependent_modules": dependent_modules,
        "related_tests": related_tests,
        "total_impacted_nodes": len(visited),
    }


def find_related_symbols_for_rag(
    graph: nx.DiGraph,
    seed_file_paths: Sequence[str],
    seed_symbol_names: Sequence[str],
    *,
    max_related: int = 8,
) -> list[dict[str, Any]]:
    """Expand 1-hop graph neighborhood for Graph-Enhanced RAG retrieval."""
    seed_ids: set[str] = set()
    file_set = set(seed_file_paths)
    sym_set = set(seed_symbol_names)

    for nid, data in graph.nodes(data=True):
        if data.get("is_external"):
            continue
        if data.get("qualified_name") in sym_set or data.get("name") in sym_set:
            if not file_set or data.get("file_path") in file_set:
                seed_ids.add(nid)

    related: list[dict[str, Any]] = []
    seen: set[str] = set(seed_ids)

    for sid in seed_ids:
        neighbors = list(graph.successors(sid)) + list(graph.predecessors(sid))
        for nid in neighbors:
            if nid in seen:
                continue
            data = graph.nodes[nid]
            if data.get("is_external"):
                continue
            if data.get("symbol_type") == "module":
                continue
            seen.add(nid)
            related.append(
                {
                    "id": nid,
                    "symbol_name": data.get("qualified_name") or data.get("name"),
                    "file_path": data.get("file_path"),
                    "start_line": data.get("start_line"),
                    "end_line": data.get("end_line"),
                    "language": data.get("language"),
                }
            )
            if len(related) >= max_related:
                return related

    return related
