"""Optional Groq-powered query rewriting with strict validation and fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_EXACT_SYMBOL_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*$"
)
_OVERVIEW_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bpurpose of (?:this|the) (?:repo|repository|project)\b", re.I),
    re.compile(r"\bwhat (?:is|does) (?:this|the) (?:repo|repository|project)\b", re.I),
    re.compile(r"\bexplain (?:the )?architecture\b", re.I),
    re.compile(r"\boverview of (?:this|the) (?:repo|repository|project)\b", re.I),
    re.compile(r"\bhow does (?:this|the) project work\b", re.I),
)

_REWRITE_SYSTEM_PROMPT = """You are a code search query rewriter.
Given a user's question about a software repository, produce up to 2 short alternative search queries that preserve the user's exact intent, exact class/function names, and technical terms.

Rules:
- Respond ONLY with a valid JSON object: {"queries": ["query 1", "query 2"], "is_overview": false}
- NEVER answer the question.
- NEVER invent file paths, symbol names, or repository facts not present in the question.
- Keep queries concise (under 20 words each).
"""


def is_overview_question(question: str) -> bool:
    """Return True if the user is asking a broad repository-level question."""
    return any(pattern.search(question) for pattern in _OVERVIEW_PATTERNS)


def is_simple_exact_symbol_query(question: str) -> bool:
    """Return True for unambiguous symbol lookups where rewriting adds no value."""
    stripped = question.strip().rstrip("?")
    if _EXACT_SYMBOL_RE.match(stripped):
        return True
    # Short single-symbol questions like "What does Command.invoke do?"
    match = re.match(
        r"^(?:what does|explain|show)\s+([A-Za-z_][A-Za-z0-9_.]*)\s*(?:do)?$",
        stripped,
        re.I,
    )
    return bool(match and ("." in match.group(1) or "_" in match.group(1)))


class QueryRewriter:
    """Optionally expand user queries via Groq while always preserving the original."""

    def __init__(
        self,
        llm_client: Any | None = None,
        *,
        max_rewritten: int = 2,
    ) -> None:
        self.llm_client = llm_client
        self.max_rewritten = max_rewritten

    def rewrite(self, question: str) -> tuple[list[str], bool]:
        """Return ``(search_queries, is_overview)``.

        Always includes the original question first. Falls back safely to
        ``([question], is_overview_question(question))`` on any failure.
        """
        cleaned = question.strip()
        if not cleaned:
            return [], False

        overview = is_overview_question(cleaned)
        if self.llm_client is None or overview or is_simple_exact_symbol_query(cleaned):
            return [cleaned], overview

        try:
            raw = self.llm_client.generate(
                system_prompt=_REWRITE_SYSTEM_PROMPT,
                user_prompt=f"User question: {cleaned}",
            )
            # Extract JSON object cleanly in case model wraps in markdown fences.
            json_match = re.search(r"\{.*\}", raw, re.DOTALL)
            if not json_match:
                raise ValueError("No JSON object returned by query rewriter.")
            parsed = json.loads(json_match.group(0))
            if not isinstance(parsed, dict):
                raise ValueError("Rewriter output must be a JSON object.")

            raw_queries = parsed.get("queries", [])
            if not isinstance(raw_queries, list):
                raise ValueError("queries field must be a list.")

            queries: list[str] = [cleaned]
            seen = {cleaned.lower()}
            for item in raw_queries:
                if not isinstance(item, str):
                    continue
                q = item.strip()
                if not q or len(q) > 200 or q.lower() in seen:
                    continue
                seen.add(q.lower())
                queries.append(q)
                if len(queries) >= 1 + self.max_rewritten:
                    break

            llm_overview = bool(parsed.get("is_overview", False))
            return queries, (overview or llm_overview)
        except Exception as exc:
            logger.warning("Query rewriting failed; using original query: %s", exc)
            return [cleaned], overview
