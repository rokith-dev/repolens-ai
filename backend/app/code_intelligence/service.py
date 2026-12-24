"""Persistence, indexing, caching, and RAG-expansion service for code intelligence."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import networkx as nx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.code_intelligence.analyzer import analyze_repository_directory
from backend.app.code_intelligence.graph_builder import (
    GraphCache,
    build_networkx_graph,
    detect_circular_dependencies,
    find_related_symbols_for_rag,
)
from backend.app.models import (
    CodeRelationshipRecord,
    CodeSymbolRecord,
    GraphIndexRecord,
    utcnow,
)

logger = logging.getLogger(__name__)


class CodeIntelligenceService:
    """Manages static analysis persistence and cached NetworkX graphs per repository."""

    def __init__(self, graph_cache: GraphCache | None = None) -> None:
        self.graph_cache = graph_cache or GraphCache()

    def invalidate(self, repository_id: str) -> None:
        self.graph_cache.invalidate(repository_id)

    def build_and_persist_graph(
        self,
        db: Session,
        *,
        repository_id: str,
        snapshots_dir: Path,
    ) -> GraphIndexRecord:
        """Analyze the stored snapshot and idempotently replace graph records in MySQL."""
        snapshot_root = (snapshots_dir / repository_id).resolve()
        status_rec = db.get(GraphIndexRecord, repository_id)
        if status_rec is None:
            status_rec = GraphIndexRecord(repository_id=repository_id, status="processing")
            db.add(status_rec)
        else:
            status_rec.status = "processing"
            status_rec.error_message = None
            status_rec.updated_at = utcnow()
        db.commit()

        if not snapshot_root.exists() or not snapshot_root.is_dir():
            status_rec.status = "unavailable"
            status_rec.error_message = (
                "No source snapshot is available for this repository. "
                "Re-index the repository to enable code graph analysis."
            )
            status_rec.updated_at = utcnow()
            db.commit()
            db.refresh(status_rec)
            self.invalidate(repository_id)
            return status_rec

        try:
            analysis = analyze_repository_directory(repository_id, snapshot_root)

            # Idempotent replacement inside a single transaction for this repo only.
            db.execute(
                delete(CodeRelationshipRecord).where(
                    CodeRelationshipRecord.repository_id == repository_id
                )
            )
            db.execute(
                delete(CodeSymbolRecord).where(
                    CodeSymbolRecord.repository_id == repository_id
                )
            )

            seen_sym_ids: set[str] = set()
            sym_records: list[CodeSymbolRecord] = []
            for sym in analysis.symbols:
                if sym.id in seen_sym_ids:
                    continue
                seen_sym_ids.add(sym.id)
                sym_records.append(
                    CodeSymbolRecord(
                        id=sym.id,
                        repository_id=repository_id,
                        file_path=sym.file_path[:1024],
                        symbol_name=sym.symbol_name[:255],
                        qualified_name=sym.qualified_name[:512],
                        symbol_type=sym.symbol_type[:32],
                        language=sym.language[:64],
                        start_line=sym.start_line,
                        end_line=sym.end_line,
                        parent_symbol=(sym.parent_symbol[:255] if sym.parent_symbol else None),
                        signature=sym.signature,
                        decorators_json=json.dumps(list(sym.decorators)),
                        bases_json=json.dumps(list(sym.bases)),
                        is_exported=sym.is_exported,
                    )
                )

            rel_records = [
                CodeRelationshipRecord(
                    repository_id=repository_id,
                    source_id=rel.source_id,
                    target_id=rel.target_id,
                    target_name=rel.target_name[:512],
                    relationship_type=rel.relationship_type[:32],
                    resolution_status=rel.resolution_status[:32],
                    source_file=rel.source_file[:1024],
                    source_line=rel.source_line,
                    is_external=rel.is_external,
                )
                for rel in analysis.relationships
            ]

            db.bulk_save_objects(sym_records)
            db.bulk_save_objects(rel_records)

            graph = build_networkx_graph(sym_records, rel_records)
            cycles = detect_circular_dependencies(graph, max_cycles=10)
            external_deps = {r.target_name for r in rel_records if r.is_external}

            status_rec.status = "completed"
            status_rec.symbols_count = len(sym_records)
            status_rec.relationships_count = len(rel_records)
            status_rec.files_analyzed = analysis.files_analyzed
            status_rec.external_deps_count = len(external_deps)
            status_rec.circular_deps_count = len(cycles)
            status_rec.supported_languages_json = json.dumps(analysis.supported_languages)
            status_rec.error_message = None
            status_rec.indexed_at = utcnow()
            status_rec.updated_at = utcnow()
            db.commit()
            db.refresh(status_rec)

            self.graph_cache.put(repository_id, graph)
            return status_rec
        except Exception as exc:
            logger.exception("Graph indexing failed for repo %s", repository_id)
            db.rollback()
            rec = db.get(GraphIndexRecord, repository_id)
            if rec is None:
                rec = GraphIndexRecord(repository_id=repository_id)
                db.add(rec)
            rec.status = "failed"
            rec.error_message = f"Graph analysis failed: {type(exc).__name__}"
            rec.updated_at = utcnow()
            db.commit()
            db.refresh(rec)
            self.invalidate(repository_id)
            return rec

    def get_graph(self, db: Session, repository_id: str) -> nx.DiGraph:
        cached = self.graph_cache.get(repository_id)
        if cached is not None:
            return cached

        symbols = (
            db.execute(
                select(CodeSymbolRecord).where(
                    CodeSymbolRecord.repository_id == repository_id
                )
            )
            .scalars()
            .all()
        )
        relationships = (
            db.execute(
                select(CodeRelationshipRecord).where(
                    CodeRelationshipRecord.repository_id == repository_id
                )
            )
            .scalars()
            .all()
        )
        graph = build_networkx_graph(symbols, relationships)
        self.graph_cache.put(repository_id, graph)
        return graph

    def expand_for_rag(
        self,
        session_factory: sessionmaker[Session],
        repository_id: str,
        seed_file_paths: list[str],
        seed_symbol_names: list[str],
        max_related: int = 6,
    ) -> list[dict[str, Any]]:
        """Safely expand 1-hop graph neighbors for Graph-Enhanced RAG."""
        db = session_factory()
        try:
            graph = self.get_graph(db, repository_id)
            if graph.number_of_nodes() == 0:
                return []
            return find_related_symbols_for_rag(
                graph,
                seed_file_paths=seed_file_paths,
                seed_symbol_names=seed_symbol_names,
                max_related=max_related,
            )
        except Exception as exc:
            logger.warning("Graph RAG expansion skipped for %s: %s", repository_id, exc)
            return []
        finally:
            db.close()


def run_graph_indexing_task(
    *,
    session_factory: sessionmaker[Session],
    service: CodeIntelligenceService,
    repository_id: str,
    snapshots_dir: Path,
) -> None:
    db = session_factory()
    try:
        service.build_and_persist_graph(
            db,
            repository_id=repository_id,
            snapshots_dir=snapshots_dir,
        )
    finally:
        db.close()
