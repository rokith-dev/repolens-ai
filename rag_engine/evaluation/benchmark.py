"""Reproducible retrieval evaluation harness for RepoLens AI."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    repository_id: str
    category: str
    question: str
    expected_files: list[str]
    expected_symbols: list[str]
    expect_insufficient: bool


@dataclass(frozen=True)
class QuestionMetrics:
    id: str
    repository_id: str
    category: str
    expect_insufficient: bool
    hit: bool
    recall_at_k: float
    precision_at_k: float
    mrr: float
    latency_ms: float
    retrieved_files: list[str]
    retrieved_symbols: list[str | None]
    insufficient_triggered: bool | None = None


def load_eval_dataset(path: str | Path = DEFAULT_DATASET_PATH) -> list[EvalQuestion]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [EvalQuestion(**item) for item in raw]


def _is_relevant(
    file_path: str,
    symbol_name: str | None,
    expected_files: set[str],
    expected_symbols: set[str],
) -> bool:
    if expected_symbols and symbol_name:
        if symbol_name in expected_symbols:
            return True
    if expected_files and file_path in expected_files:
        return True
    return False


def evaluate_retriever(
    mode_name: str,
    questions: list[EvalQuestion],
    retrieve_fn: Callable[[str, str, int], list[Any]],
    *,
    k: int = 5,
    insufficient_fn: Callable[[str, str, list[Any]], bool] | None = None,
) -> dict[str, Any]:
    """Run retrieval evaluation and compute Recall@K, Precision@K, MRR, HitRate@K."""
    per_question: list[QuestionMetrics] = []
    answerable_hits = 0
    answerable_recalls: list[float] = []
    answerable_precisions: list[float] = []
    answerable_mrrs: list[float] = []
    latencies: list[float] = []
    insuff_correct = 0
    insuff_total = 0

    for q in questions:
        t0 = time.perf_counter()
        results = retrieve_fn(q.repository_id, q.question, k)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(elapsed_ms)

        retrieved_files = [str(getattr(r, "file_path", "")) for r in results]
        retrieved_symbols = [getattr(r, "symbol_name", None) for r in results]

        if q.expect_insufficient:
            insuff_total += 1
            triggered = (
                insufficient_fn(q.repository_id, q.question, results)
                if insufficient_fn is not None
                else len(results) == 0
            )
            if triggered:
                insuff_correct += 1
            per_question.append(
                QuestionMetrics(
                    id=q.id,
                    repository_id=q.repository_id,
                    category=q.category,
                    expect_insufficient=True,
                    hit=triggered,
                    recall_at_k=1.0 if triggered else 0.0,
                    precision_at_k=1.0 if triggered else 0.0,
                    mrr=1.0 if triggered else 0.0,
                    latency_ms=round(elapsed_ms, 2),
                    retrieved_files=retrieved_files,
                    retrieved_symbols=retrieved_symbols,
                    insufficient_triggered=triggered,
                )
            )
            continue

        expected_files = set(q.expected_files)
        expected_symbols = set(q.expected_symbols)

        relevant_flags = [
            _is_relevant(fp, sym, expected_files, expected_symbols)
            for fp, sym in zip(retrieved_files, retrieved_symbols, strict=True)
        ]

        matched_files = {
            fp for fp, rel in zip(retrieved_files, relevant_flags, strict=True) if rel and fp in expected_files
        }
        recall = (
            len(matched_files) / len(expected_files)
            if expected_files
            else 0.0
        )
        precision = sum(relevant_flags) / k if k > 0 else 0.0
        hit = any(relevant_flags)
        mrr = 0.0
        for rank, is_rel in enumerate(relevant_flags, start=1):
            if is_rel:
                mrr = 1.0 / rank
                break

        if hit:
            answerable_hits += 1
        answerable_recalls.append(recall)
        answerable_precisions.append(precision)
        answerable_mrrs.append(mrr)

        per_question.append(
            QuestionMetrics(
                id=q.id,
                repository_id=q.repository_id,
                category=q.category,
                expect_insufficient=False,
                hit=hit,
                recall_at_k=round(recall, 4),
                precision_at_k=round(precision, 4),
                mrr=round(mrr, 4),
                latency_ms=round(elapsed_ms, 2),
                retrieved_files=retrieved_files,
                retrieved_symbols=retrieved_symbols,
            )
        )

    n_ans = len(answerable_recalls)
    summary = {
        "mode": mode_name,
        "k": k,
        "total_questions": len(questions),
        "answerable_questions": n_ans,
        "insufficient_questions": insuff_total,
        "recall_at_k": round(sum(answerable_recalls) / n_ans, 4) if n_ans else 0.0,
        "precision_at_k": round(sum(answerable_precisions) / n_ans, 4) if n_ans else 0.0,
        "mrr": round(sum(answerable_mrrs) / n_ans, 4) if n_ans else 0.0,
        "hit_rate_at_k": round(answerable_hits / n_ans, 4) if n_ans else 0.0,
        "insufficient_accuracy": (
            round(insuff_correct / insuff_total, 4) if insuff_total else 0.0
        ),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": (
            round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 2)
            if latencies
            else 0.0
        ),
        "details": [asdict(m) for m in per_question],
    }
    return summary
