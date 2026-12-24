"""Run reproducible 5-mode Phase 11 retrieval evaluation against live Qdrant + MySQL."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from backend.app.agent.graph import build_tool_plan, classify_task
from backend.app.agent.tools import AgentToolRunner
from backend.app.database import get_session_factory
from backend.app.dependencies import (
    get_code_intelligence_service,
    get_rag_pipeline,
    get_settings,
)
from rag_engine.evaluation.benchmark import evaluate_retriever, load_eval_dataset


def main() -> None:
    questions = load_eval_dataset()
    pipeline = get_rag_pipeline()
    ci_service = get_code_intelligence_service()
    sf = get_session_factory()
    settings = get_settings()

    # Warm up embedding + reranker models before timing warm-request latency.
    warm_t0 = time.perf_counter()
    pipeline.retrieve(
        repository_id="itsdangerous-demo-1b499d9f",
        question="Signer",
        top_k=5,
        retrieval_mode="advanced",
    )
    cold_start_ms = round((time.perf_counter() - warm_t0) * 1000.0, 2)
    print(f"Cold-start warmup (embed + reranker + Qdrant): {cold_start_ms} ms")

    def make_fn(mode: str, use_graph: bool = False):
        def _fn(repo_id: str, question: str, k: int):
            if mode == "agentic":
                runner = AgentToolRunner(
                    repository_id=repo_id,
                    pipeline=pipeline,
                    ci_service=ci_service,
                    session_factory=sf,
                    snapshots_dir=settings.snapshots_dir,
                )
                task_type = classify_task(question)
                plan = build_tool_plan(question, task_type)
                collected = []
                seen_ids: set[str] = set()
                for idx, item in enumerate(plan, start=1):
                    _rec, cands, _extra = runner.execute(
                        step_index=idx,
                        tool_name=item["tool"],
                        raw_args=item["args"],
                    )
                    for c in cands:
                        if c.point_id not in seen_ids:
                            seen_ids.add(c.point_id)
                            collected.append(c)
                return collected[:k]

            graph_expander = (
                (lambda rid, files, syms: ci_service.expand_for_rag(sf, rid, files, syms))
                if use_graph
                else None
            )
            cands, _meta, _suf = pipeline.retrieve(
                repository_id=repo_id,
                question=question,
                top_k=k,
                retrieval_mode=mode,  # type: ignore[arg-type]
                graph_expander=graph_expander,
            )
            return cands

        return _fn

    def insuff_fn(mode: str):
        def _check(repo_id: str, question: str, results: list) -> bool:
            if mode == "agentic":
                return len(results) == 0
            _cands, _meta, suf = pipeline.retrieve(
                repository_id=repo_id,
                question=question,
                top_k=5,
                retrieval_mode=mode,  # type: ignore[arg-type]
            )
            return not suf

        return _check

    modes = [
        ("semantic", "semantic", False),
        ("hybrid", "hybrid", False),
        ("advanced", "advanced", False),
        ("graph_enhanced", "advanced", True),
        ("agentic", "agentic", False),
    ]

    output = {
        "dataset_count": len(questions),
        "cold_start_ms": cold_start_ms,
        "notes": (
            "Retrieval-only benchmark across 42 verified questions (itsdangerous + click). "
            "Agentic mode measures deterministic LangGraph tool-plan execution (LLM generation excluded "
            "to avoid Groq rate limits)."
        ),
        "modes": {},
    }

    for label, mode_arg, use_graph in modes:
        print(f"Evaluating {label} ({len(questions)} questions)...")
        res = evaluate_retriever(
            label,
            questions,
            make_fn(mode_arg, use_graph=use_graph),
            k=5,
            insufficient_fn=insuff_fn("advanced" if mode_arg == "agentic" else mode_arg),
        )
        # Strip per-question details into compact summary print; keep full details in JSON.
        output["modes"][label] = res
        print(
            f"  {label:14s} | R@5={res['recall_at_k']:.4f} | P@5={res['precision_at_k']:.4f} "
            f"| MRR={res['mrr']:.4f} | Hit@5={res['hit_rate_at_k']:.4f} "
            f"| Insuff={res['insufficient_accuracy']:.4f} | Avg={res['avg_latency_ms']:.1f}ms"
        )

    out_path = ROOT / "rag_engine" / "evaluation" / "results_phase11.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
