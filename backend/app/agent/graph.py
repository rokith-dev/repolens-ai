"""Bounded LangGraph StateGraph orchestrating read-only agentic RAG."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

from langgraph.graph import END, StateGraph

from backend.app.agent.state import AgentLimits, AgentRunResult, AgentState
from backend.app.agent.tools import AgentToolRunner, tool_call_fingerprint
from rag_engine.generation import (
    INSUFFICIENT_CONTEXT_MESSAGE,
    GroqLLMClient,
    RetrievalMetadata,
    build_citation_map,
    build_rag_prompts,
    validate_citations,
)
from rag_engine.retrieval import RetrievalCandidate, is_overview_question, optimize_context

_SYMBOL_EXTRACT_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*|[A-Z][A-Za-z0-9_]{2,})\b")


def classify_task(question: str) -> str:
    """Deterministically classify question type to avoid unnecessary LLM routing calls."""
    q = question.lower()
    if re.search(r"\b(impact|affect|break|change|modify)\b", q):
        return "impact_analysis"
    if re.search(r"\b(caller|callers|who calls|calls|invoke chain)\b", q):
        return "call_analysis"
    if re.search(r"\b(depend|dependencies|imports|circular)\b", q):
        return "dependency_investigation"
    if is_overview_question(question) or "architecture" in q:
        return "architecture"
    if _SYMBOL_EXTRACT_RE.search(question):
        return "exact_symbol"
    return "conceptual"


def build_tool_plan(question: str, task_type: str) -> list[dict[str, Any]]:
    """Build a concise, bounded read-only tool plan for ``task_type``."""
    symbols = _SYMBOL_EXTRACT_RE.findall(question)
    primary_sym = symbols[0] if symbols else None

    if task_type == "architecture":
        return [
            {"tool": "get_architecture", "args": {}},
            {"tool": "search_code", "args": {"query": question, "top_k": 6, "mode": "advanced"}},
        ]
    if task_type == "dependency_investigation":
        return [
            {"tool": "get_dependencies", "args": {}},
            {"tool": "search_code", "args": {"query": question, "top_k": 5, "mode": "advanced"}},
        ]
    if task_type == "impact_analysis" and primary_sym:
        return [
            {"tool": "find_symbol", "args": {"query": primary_sym, "limit": 5}},
            {"tool": "analyze_impact", "args": {"symbol_name": primary_sym}},
            {"tool": "get_callers", "args": {"symbol_name": primary_sym}},
            {"tool": "search_code", "args": {"query": question, "top_k": 5, "mode": "advanced"}},
        ]
    if task_type == "call_analysis" and primary_sym:
        return [
            {"tool": "find_symbol", "args": {"query": primary_sym, "limit": 5}},
            {"tool": "get_callers", "args": {"symbol_name": primary_sym}},
            {"tool": "get_references", "args": {"symbol_name": primary_sym}},
            {"tool": "search_code", "args": {"query": question, "top_k": 5, "mode": "advanced"}},
        ]
    if task_type == "exact_symbol" and primary_sym:
        return [
            {"tool": "find_symbol", "args": {"query": primary_sym, "limit": 4}},
            {"tool": "search_code", "args": {"query": question, "top_k": 6, "mode": "advanced"}},
        ]
    return [
        {"tool": "search_code", "args": {"query": question, "top_k": 6, "mode": "advanced"}},
    ]


class RepoLensAgent:
    """Bounded LangGraph agent wrapping RepoLens RAG and code intelligence tools."""

    def __init__(
        self,
        *,
        tool_runner: AgentToolRunner,
        llm_client: GroqLLMClient | None = None,
        limits: AgentLimits | None = None,
    ) -> None:
        self.tool_runner = tool_runner
        self.llm_client = llm_client
        self.limits = limits or AgentLimits()
        self._compiled = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(AgentState)

        workflow.add_node("analyze", self._node_analyze)
        workflow.add_node("execute_tool", self._node_execute_tool)
        workflow.add_node("verify", self._node_verify)
        workflow.add_node("generate", self._node_generate)

        workflow.set_entry_point("analyze")
        workflow.add_conditional_edges(
            "analyze",
            self._route_after_plan,
            {"execute_tool": "execute_tool", "generate": "generate"},
        )
        workflow.add_edge("execute_tool", "verify")
        workflow.add_conditional_edges(
            "verify",
            self._route_after_verify,
            {"execute_tool": "execute_tool", "generate": "generate"},
        )
        workflow.add_edge("generate", END)

        return workflow.compile()

    def _node_analyze(self, state: AgentState) -> dict[str, Any]:
        task_type = classify_task(state["question"])
        plan = build_tool_plan(state["question"], task_type)
        return {
            "task_type": task_type,
            "planned_tools": plan,
            "iteration_count": 0,
            "tool_call_count": 0,
            "seen_calls": [],
            "tool_steps": [],
            "collected_evidence": [],
            "errors": [],
            "evidence_sufficient": False,
        }

    def _route_after_plan(self, state: AgentState) -> str:
        return "execute_tool" if state.get("planned_tools") else "generate"

    def _node_execute_tool(self, state: AgentState) -> dict[str, Any]:
        plan = list(state.get("planned_tools") or [])
        if not plan:
            return {"termination_reason": "sufficient_evidence"}

        elapsed = time.perf_counter() - state["started_at"]
        if elapsed >= self.limits.max_execution_seconds:
            return {"termination_reason": "timeout", "planned_tools": []}

        if state.get("tool_call_count", 0) >= self.limits.max_tool_calls:
            return {"termination_reason": "max_tool_calls", "planned_tools": []}

        item = plan.pop(0)
        tool_name = str(item.get("tool", ""))
        args = dict(item.get("args") or {})
        fp = tool_call_fingerprint(tool_name, args)

        seen = list(state.get("seen_calls") or [])
        steps = list(state.get("tool_steps") or [])
        if fp in seen:
            return {
                "planned_tools": plan,
                "termination_reason": "repeated_tool_call",
            }
        seen.append(fp)

        rec, new_cands, extra = self.tool_runner.execute(
            step_index=len(steps) + 1,
            tool_name=tool_name,
            raw_args=args,
        )
        steps.append(rec)

        evidence = list(state.get("collected_evidence") or [])
        existing_ids = {c.point_id for c in evidence}
        for c in new_cands:
            if c.point_id not in existing_ids:
                existing_ids.add(c.point_id)
                evidence.append(c)

        updates: dict[str, Any] = {
            "planned_tools": plan,
            "seen_calls": seen,
            "tool_steps": steps,
            "collected_evidence": evidence[: self.limits.max_evidence_items],
            "tool_call_count": state.get("tool_call_count", 0) + 1,
            "iteration_count": state.get("iteration_count", 0) + 1,
        }
        if extra:
            if "architecture" in extra:
                updates["architecture_summary"] = extra["architecture"]
            if "impact" in extra:
                updates["impact_summary"] = extra["impact"]
        if rec.error_message:
            updates["errors"] = [*list(state.get("errors") or []), rec.error_message]
        return updates

    def _node_verify(self, state: AgentState) -> dict[str, Any]:
        evidence = state.get("collected_evidence") or []
        has_arch = state.get("architecture_summary") is not None
        has_impact = state.get("impact_summary") is not None
        sufficient = len(evidence) >= 1 or has_arch or has_impact
        return {"evidence_sufficient": sufficient}

    def _route_after_verify(self, state: AgentState) -> str:
        if state.get("termination_reason") in ("timeout", "max_tool_calls", "repeated_tool_call"):
            return "generate"
        if state.get("iteration_count", 0) >= self.limits.max_iterations:
            return "generate"
        if state.get("planned_tools"):
            return "execute_tool"
        return "generate"

    def _node_generate(self, state: AgentState) -> dict[str, Any]:
        raw_evidence = list(state.get("collected_evidence") or [])
        arch = state.get("architecture_summary")
        impact = state.get("impact_summary")

        # Keep real source chunks prioritized and within token budget.
        final_cands = optimize_context(
            raw_evidence,
            max_chunks=8,
            token_budget=3500,
            prefer_diversity=state.get("task_type") == "architecture",
        )

        if not final_cands and not arch and not impact:
            model_name = (
                self.llm_client.config.model if self.llm_client is not None else "none"
            )
            return {
                "final_answer": INSUFFICIENT_CONTEXT_MESSAGE,
                "citations": [],
                "invalid_citation_ids": [],
                "insufficient_context": True,
                "model_name": model_name,
                "termination_reason": state.get("termination_reason") or "insufficient_evidence",
                "retrieval_metadata": RetrievalMetadata(
                    retrieval_mode="agentic",
                    final_context_count=0,
                    is_overview=state.get("task_type") == "architecture",
                ),
            }

        citation_map = build_citation_map(final_cands)
        system_prompt, user_prompt = build_rag_prompts(
            question=state["question"],
            results=final_cands,
            citation_map=citation_map,
        )

        # Attach concise verified graph summaries when present.
        extra_sections: list[str] = []
        if arch:
            extra_sections.append(
                "Verified static architecture summary: "
                f"{arch.get('module_count', 0)} modules, "
                f"{arch.get('external_dependency_count', 0)} external dependencies "
                f"({', '.join(arch.get('external_dependencies', [])[:15])}), "
                f"{len(arch.get('circular_dependencies', []))} circular dependency cycle(s)."
            )
        if impact:
            funcs = [x["name"] for x in impact.get("dependent_functions", [])[:8]]
            extra_sections.append(
                "Verified static potential impact (inferred, not runtime-guaranteed): "
                f"{impact.get('total_impacted_nodes', 0)} connected nodes; "
                f"dependent functions: {', '.join(funcs) or 'none'}."
            )
        if state.get("conversation_context"):
            extra_sections.append(
                f"Recent conversation context (not source evidence):\n{state['conversation_context']}"
            )
        if extra_sections:
            user_prompt = "\n\n".join(extra_sections) + "\n\n" + user_prompt

        llm = self.llm_client
        if llm is None:
            return {
                "final_answer": INSUFFICIENT_CONTEXT_MESSAGE,
                "citations": [],
                "invalid_citation_ids": [],
                "insufficient_context": True,
                "model_name": "none",
                "termination_reason": "service_error",
            }

        t_gen = time.perf_counter()
        try:
            answer = llm.generate(system_prompt=system_prompt, user_prompt=user_prompt)
        except Exception as exc:
            return {
                "final_answer": f"Agent generation failed safely: {type(exc).__name__}.",
                "citations": [],
                "invalid_citation_ids": [],
                "insufficient_context": True,
                "model_name": llm.config.model,
                "termination_reason": "service_error",
            }
        gen_ms = (time.perf_counter() - t_gen) * 1000.0

        is_insuff = INSUFFICIENT_CONTEXT_MESSAGE.lower() in answer.lower()
        valid_cits, invalid_ids = validate_citations(answer, citation_map)
        reason = state.get("termination_reason") or (
            "insufficient_evidence" if is_insuff else "sufficient_evidence"
        )
        return {
            "final_answer": answer,
            "citations": [] if is_insuff else valid_cits,
            "invalid_citation_ids": invalid_ids,
            "insufficient_context": is_insuff,
            "model_name": llm.config.model,
            "termination_reason": reason,
            "retrieval_metadata": RetrievalMetadata(
                retrieval_mode="agentic",
                final_context_count=len(final_cands),
                is_overview=state.get("task_type") == "architecture",
                generation_latency_ms=round(gen_ms, 2),
                graph_expansion_used=bool(arch or impact),
            ),
        }

    def run(
        self,
        *,
        question: str,
        session_id: str | None = None,
        conversation_context: str = "",
        file_path_filter: str | None = None,
        language_filter: str | None = None,
    ) -> AgentRunResult:
        run_id = f"run_{uuid.uuid4().hex[:16]}"
        t0 = time.perf_counter()
        initial: AgentState = {
            "run_id": run_id,
            "repository_id": self.tool_runner.repository_id,
            "session_id": session_id,
            "question": question.strip(),
            "conversation_context": conversation_context,
            "file_path_filter": file_path_filter,
            "language_filter": language_filter,
            "started_at": t0,
        }
        final_state = self._compiled.invoke(initial)
        elapsed = time.perf_counter() - t0
        return AgentRunResult(
            run_id=run_id,
            repository_id=self.tool_runner.repository_id,
            session_id=session_id,
            question=question.strip(),
            task_type=final_state.get("task_type", "conceptual"),
            answer=final_state.get("final_answer", INSUFFICIENT_CONTEXT_MESSAGE),
            citations=final_state.get("citations", []),
            invalid_citation_ids=final_state.get("invalid_citation_ids", []),
            retrieved_count=len(final_state.get("collected_evidence") or []),
            insufficient_context=final_state.get("insufficient_context", True),
            model_name=final_state.get("model_name", "none"),
            response_time_seconds=elapsed,
            termination_reason=final_state.get("termination_reason", "sufficient_evidence"),
            iteration_count=final_state.get("iteration_count", 0),
            tool_call_count=final_state.get("tool_call_count", 0),
            tool_steps=final_state.get("tool_steps", []),
            retrieval_metadata=final_state.get("retrieval_metadata"),
        )
