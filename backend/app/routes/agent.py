"""API endpoints for inspecting persisted bounded agent runs and tool executions."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import AgentRunRecord, AgentToolExecutionRecord, Repository

router = APIRouter(tags=["agent"])


def _ser_run(rec: AgentRunRecord) -> dict[str, Any]:
    return {
        "id": rec.id,
        "repository_id": rec.repository_id,
        "session_id": rec.session_id,
        "question": rec.question,
        "task_type": rec.task_type,
        "status": rec.status,
        "termination_reason": rec.termination_reason,
        "iteration_count": rec.iteration_count,
        "tool_call_count": rec.tool_call_count,
        "evidence_count": rec.evidence_count,
        "elapsed_seconds": rec.elapsed_seconds,
        "created_at": rec.created_at.isoformat(),
    }


def _ser_step(step: AgentToolExecutionRecord) -> dict[str, Any]:
    return {
        "id": step.id,
        "run_id": step.run_id,
        "step_index": step.step_index,
        "tool_name": step.tool_name,
        "arguments": json.loads(step.arguments_json or "{}"),
        "status": step.status,
        "duration_ms": step.duration_ms,
        "evidence_count": step.evidence_count,
        "error_message": step.error_message,
        "created_at": step.created_at.isoformat(),
    }


@router.get("/agent/runs/{run_id}")
def get_agent_run(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    rec = db.get(AgentRunRecord, run_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent run '{run_id}' not found.",
        )
    return _ser_run(rec)


@router.get("/agent/runs/{run_id}/steps")
def get_agent_run_steps(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    rec = db.get(AgentRunRecord, run_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent run '{run_id}' not found.",
        )
    steps = (
        db.execute(
            select(AgentToolExecutionRecord)
            .where(AgentToolExecutionRecord.run_id == run_id)
            .order_by(AgentToolExecutionRecord.step_index)
        )
        .scalars()
        .all()
    )
    return {"run_id": run_id, "steps": [_ser_step(s) for s in steps]}


@router.get("/repositories/{repository_id}/agent/runs")
def list_repository_agent_runs(
    repository_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repository_id}' not found.",
        )
    total = int(
        db.execute(
            select(func.count(AgentRunRecord.id)).where(
                AgentRunRecord.repository_id == repository_id
            )
        ).scalar_one()
    )
    rows = (
        db.execute(
            select(AgentRunRecord)
            .where(AgentRunRecord.repository_id == repository_id)
            .order_by(AgentRunRecord.created_at.desc())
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
        "items": [_ser_run(r) for r in rows],
    }
