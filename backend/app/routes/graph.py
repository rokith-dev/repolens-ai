"""FastAPI routes for code intelligence, symbols, dependency graphs, architecture, and impact."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.code_intelligence.graph_builder import (
    DEFAULT_MAX_EDGES,
    DEFAULT_MAX_NODES,
    DEFAULT_TRAVERSAL_DEPTH,
    analyze_symbol_impact,
    build_architecture_summary,
    detect_circular_dependencies,
    export_subgraph,
)
from backend.app.code_intelligence.service import (
    CodeIntelligenceService,
    run_graph_indexing_task,
)
from backend.app.config import BackendSettings
from backend.app.database import get_db, get_session_factory
from backend.app.dependencies import get_code_intelligence_service, get_settings
from backend.app.models import (
    CodeRelationshipRecord,
    CodeSymbolRecord,
    GraphIndexRecord,
    Repository,
)

router = APIRouter(prefix="/repositories/{repository_id}", tags=["code-intelligence"])


def _require_repo(db: Session, repository_id: str) -> Repository:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    return repo


def _serialize_symbol(sym: CodeSymbolRecord) -> dict[str, Any]:
    return {
        "id": sym.id,
        "repository_id": sym.repository_id,
        "file_path": sym.file_path,
        "symbol_name": sym.symbol_name,
        "qualified_name": sym.qualified_name,
        "symbol_type": sym.symbol_type,
        "language": sym.language,
        "start_line": sym.start_line,
        "end_line": sym.end_line,
        "parent_symbol": sym.parent_symbol,
        "signature": sym.signature,
        "decorators": json.loads(sym.decorators_json or "[]"),
        "bases": json.loads(sym.bases_json or "[]"),
        "is_exported": sym.is_exported,
    }


def _serialize_graph_status(rec: GraphIndexRecord | None, repo_id: str) -> dict[str, Any]:
    if rec is None:
        return {
            "repository_id": repo_id,
            "status": "not_indexed",
            "symbols_count": 0,
            "relationships_count": 0,
            "files_analyzed": 0,
            "external_deps_count": 0,
            "circular_deps_count": 0,
            "supported_languages": {},
            "error_message": None,
            "indexed_at": None,
        }
    return {
        "repository_id": rec.repository_id,
        "status": rec.status,
        "symbols_count": rec.symbols_count,
        "relationships_count": rec.relationships_count,
        "files_analyzed": rec.files_analyzed,
        "external_deps_count": rec.external_deps_count,
        "circular_deps_count": rec.circular_deps_count,
        "supported_languages": json.loads(rec.supported_languages_json or "{}"),
        "error_message": rec.error_message,
        "indexed_at": rec.indexed_at.isoformat() if rec.indexed_at else None,
    }


@router.get("/graph/status")
def get_graph_status(
    repository_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    rec = db.get(GraphIndexRecord, repository_id)
    return _serialize_graph_status(rec, repository_id)


@router.post("/graph/rebuild", status_code=status.HTTP_202_ACCEPTED)
def rebuild_graph(
    repository_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    ci_service: CodeIntelligenceService = Depends(get_code_intelligence_service),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    snapshot_root = (settings.snapshots_dir / repository_id).resolve()
    if not snapshot_root.exists() or not snapshot_root.is_dir():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No source snapshot is available for this repository. "
                "Re-index the repository to build its code graph."
            ),
        )

    rec = db.get(GraphIndexRecord, repository_id)
    if rec is None:
        rec = GraphIndexRecord(repository_id=repository_id, status="pending")
        db.add(rec)
    else:
        rec.status = "pending"
        rec.error_message = None
    db.commit()
    db.refresh(rec)

    background_tasks.add_task(
        run_graph_indexing_task,
        session_factory=get_session_factory(),
        service=ci_service,
        repository_id=repository_id,
        snapshots_dir=settings.snapshots_dir,
    )
    return _serialize_graph_status(rec, repository_id)


@router.get("/graph")
def get_repository_graph(
    repository_id: str,
    focus_symbol_id: str | None = Query(default=None, max_length=64),
    relationship_type: str | None = Query(default=None, max_length=32),
    language: str | None = Query(default=None, max_length=64),
    include_external: bool = Query(default=True),
    depth: int = Query(default=DEFAULT_TRAVERSAL_DEPTH, ge=1, le=4),
    max_nodes: int = Query(default=DEFAULT_MAX_NODES, ge=10, le=250),
    max_edges: int = Query(default=DEFAULT_MAX_EDGES, ge=10, le=500),
    db: Session = Depends(get_db),
    ci_service: CodeIntelligenceService = Depends(get_code_intelligence_service),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    graph = ci_service.get_graph(db, repository_id)
    subgraph = export_subgraph(
        graph,
        focus_node_id=focus_symbol_id,
        depth=depth,
        max_nodes=max_nodes,
        max_edges=max_edges,
        relationship_type=relationship_type,
        language=language,
        include_external=include_external,
    )
    status_rec = db.get(GraphIndexRecord, repository_id)
    return {
        "repository_id": repository_id,
        "status": status_rec.status if status_rec else "not_indexed",
        **subgraph,
    }


@router.get("/symbols")
def list_symbols(
    repository_id: str,
    q: str | None = Query(default=None, max_length=128),
    symbol_type: str | None = Query(default=None, max_length=32),
    file_path: str | None = Query(default=None, max_length=1024),
    language: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    conditions = [CodeSymbolRecord.repository_id == repository_id]
    if symbol_type and symbol_type.strip():
        conditions.append(CodeSymbolRecord.symbol_type == symbol_type.strip().lower())
    if file_path and file_path.strip():
        conditions.append(
            CodeSymbolRecord.file_path == file_path.replace("\\", "/").strip()
        )
    if language and language.strip():
        conditions.append(CodeSymbolRecord.language == language.strip().lower())
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(
                CodeSymbolRecord.symbol_name.ilike(pattern),
                CodeSymbolRecord.qualified_name.ilike(pattern),
                CodeSymbolRecord.file_path.ilike(pattern),
            )
        )

    total = int(
        db.execute(select(func.count(CodeSymbolRecord.id)).where(*conditions)).scalar_one()
    )
    rows = (
        db.execute(
            select(CodeSymbolRecord)
            .where(*conditions)
            .order_by(CodeSymbolRecord.file_path, CodeSymbolRecord.start_line)
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return {
        "repository_id": repository_id,
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_symbol(s) for s in rows],
    }


@router.get("/symbols/{symbol_id}")
def get_symbol(
    repository_id: str,
    symbol_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    sym = db.execute(
        select(CodeSymbolRecord).where(
            CodeSymbolRecord.repository_id == repository_id,
            CodeSymbolRecord.id == symbol_id,
        )
    ).scalar_one_or_none()
    if sym is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol_id}' not found in repository '{repository_id}'.",
        )
    return _serialize_symbol(sym)


@router.get("/symbols/{symbol_id}/references")
def get_symbol_references(
    repository_id: str,
    symbol_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    sym = db.execute(
        select(CodeSymbolRecord).where(
            CodeSymbolRecord.repository_id == repository_id,
            CodeSymbolRecord.id == symbol_id,
        )
    ).scalar_one_or_none()
    if sym is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol_id}' not found in repository '{repository_id}'.",
        )

    incoming = (
        db.execute(
            select(CodeRelationshipRecord).where(
                CodeRelationshipRecord.repository_id == repository_id,
                CodeRelationshipRecord.target_id == symbol_id,
            )
        )
        .scalars()
        .all()
    )
    outgoing = (
        db.execute(
            select(CodeRelationshipRecord).where(
                CodeRelationshipRecord.repository_id == repository_id,
                CodeRelationshipRecord.source_id == symbol_id,
            )
        )
        .scalars()
        .all()
    )

    def ser_rel(r: CodeRelationshipRecord) -> dict[str, Any]:
        return {
            "source_id": r.source_id,
            "target_id": r.target_id,
            "target_name": r.target_name,
            "relationship_type": r.relationship_type,
            "resolution_status": r.resolution_status,
            "source_file": r.source_file,
            "source_line": r.source_line,
            "is_external": r.is_external,
        }

    return {
        "repository_id": repository_id,
        "symbol": _serialize_symbol(sym),
        "incoming": [ser_rel(r) for r in incoming],
        "outgoing": [ser_rel(r) for r in outgoing],
    }


@router.get("/dependencies")
def get_dependencies(
    repository_id: str,
    db: Session = Depends(get_db),
    ci_service: CodeIntelligenceService = Depends(get_code_intelligence_service),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    imports = (
        db.execute(
            select(CodeRelationshipRecord).where(
                CodeRelationshipRecord.repository_id == repository_id,
                CodeRelationshipRecord.relationship_type == "IMPORTS",
            )
        )
        .scalars()
        .all()
    )
    internal = [
        {
            "source_file": r.source_file,
            "source_line": r.source_line,
            "target_name": r.target_name,
            "resolution_status": r.resolution_status,
        }
        for r in imports
        if not r.is_external
    ]
    external = sorted({r.target_name for r in imports if r.is_external})
    graph = ci_service.get_graph(db, repository_id)
    cycles = detect_circular_dependencies(graph, max_cycles=10)
    return {
        "repository_id": repository_id,
        "internal_dependencies": internal[:200],
        "external_dependencies": external[:100],
        "circular_dependencies": cycles,
    }


@router.get("/architecture")
def get_architecture(
    repository_id: str,
    db: Session = Depends(get_db),
    ci_service: CodeIntelligenceService = Depends(get_code_intelligence_service),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    graph = ci_service.get_graph(db, repository_id)
    status_rec = db.get(GraphIndexRecord, repository_id)
    return {
        "repository_id": repository_id,
        "status": status_rec.status if status_rec else "not_indexed",
        "supported_languages": (
            json.loads(status_rec.supported_languages_json or "{}")
            if status_rec
            else {}
        ),
        **build_architecture_summary(graph),
    }


@router.get("/impact/{symbol_id}")
def get_symbol_impact(
    repository_id: str,
    symbol_id: str,
    depth: int = Query(default=2, ge=1, le=4),
    db: Session = Depends(get_db),
    ci_service: CodeIntelligenceService = Depends(get_code_intelligence_service),
) -> dict[str, Any]:
    _require_repo(db, repository_id)
    graph = ci_service.get_graph(db, repository_id)
    try:
        return {
            "repository_id": repository_id,
            **analyze_symbol_impact(graph, symbol_id, depth=depth),
        }
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol_id}' not found in repository graph.",
        ) from exc
