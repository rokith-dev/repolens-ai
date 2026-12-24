"""Persistence helper for bounded agent execution metadata (no secrets/reasoning)."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from backend.app.agent.state import AgentRunResult
from backend.app.models import AgentRunRecord, AgentToolExecutionRecord


def persist_agent_run(db: Session, result: AgentRunResult) -> AgentRunRecord:
    """Persist operational metadata for an agent run and its tool executions."""
    run_rec = AgentRunRecord(
        id=result.run_id,
        repository_id=result.repository_id,
        session_id=result.session_id,
        question=result.question[:2000],
        task_type=result.task_type[:64],
        status="failed" if result.termination_reason == "service_error" else "completed",
        termination_reason=result.termination_reason[:64],
        iteration_count=result.iteration_count,
        tool_call_count=result.tool_call_count,
        evidence_count=result.retrieved_count,
        elapsed_seconds=result.response_time_seconds,
    )
    db.add(run_rec)
    db.flush()

    for step in result.tool_steps:
        db.add(
            AgentToolExecutionRecord(
                run_id=result.run_id,
                step_index=step.step_index,
                tool_name=step.tool_name[:64],
                arguments_json=json.dumps(step.arguments)[:2000],
                status=step.status[:32],
                duration_ms=step.duration_ms,
                evidence_count=step.evidence_count,
                error_message=(step.error_message[:500] if step.error_message else None),
            )
        )
    db.commit()
    db.refresh(run_rec)
    return run_rec
