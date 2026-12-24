"""Unit tests for Phase 9 advanced RAG components (BM25, RRF, reranker, rewriter, optimizer)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from rag_engine.generation import (
    INSUFFICIENT_CONTEXT_MESSAGE,
    GroqConfig,
    RAGConfig,
    RAGPipeline,
)
from rag_engine.retrieval import (
    BM25Retriever,
    BM25SearchResult,
    CrossEncoderReranker,
    HybridRetriever,
    QueryRewriter,
    RerankerConfig,
    RetrievalCandidate,
    SearchResult,
    is_overview_question,
    is_simple_exact_symbol_query,
    optimize_context,
    reciprocal_rank_fusion,
    select_overview_candidates,
    tokenize_code,
)


def _doc(
    pid: str,
    repo: str = "repo-a",
    file_path: str = "src/core.py",
    symbol: str | None = "Command.invoke",
    content: str = "def invoke(self, ctx): pass",
    language: str = "python",
    chunk_type: str = "method",
    start: int = 1,
    end: int = 10,
    score: float = 0.5,
) -> SearchResult:
    return SearchResult(
        point_id=pid,
        score=score,
        repository_id=repo,
        file_path=file_path,
        language=language,
        symbol_name=symbol,
        chunk_type=chunk_type,
        content=content,
        start_line=start,
        end_line=end,
        model_name="all-MiniLM-L6-v2",
    )


class TestTokenizationAndBM25(unittest.TestCase):
    def test_code_aware_tokenization_preserves_and_splits(self) -> None:
        toks = tokenize_code("Command.invoke getUserById src/click/core.py snake_case_fn")
        self.assertIn("command.invoke", toks)
        self.assertIn("command", toks)
        self.assertIn("invoke", toks)
        self.assertIn("getuserbyid", toks)
        self.assertIn("user", toks)
        self.assertIn("src/click/core.py", toks)
        self.assertIn("snake_case_fn", toks)
        self.assertIn("snake", toks)

    def test_bm25_ranking_filters_isolation_and_invalidation(self) -> None:
        retriever = BM25Retriever()
        retriever.index_documents(
            "repo-a",
            [
                _doc("1", "repo-a", "src/click/core.py", "Command.invoke", "def invoke(self, ctx): return ctx.forward()"),
                _doc("2", "repo-a", "src/click/types.py", "IntParamType", "class IntParamType: pass"),
                _doc("3", "repo-a", "docs/guide.md", None, "Command invoke guide", language="markdown", chunk_type="line_window"),
                _doc("4", "repo-b", "src/click/core.py", "Command.invoke", "def invoke(self, ctx): pass"),  # wrong repo
            ],
        )

        hits = retriever.search("repo-a", "Command.invoke", top_k=5)
        self.assertTrue(len(hits) >= 1)
        self.assertEqual(hits[0].point_id, "1")
        self.assertTrue(all(h.repository_id == "repo-a" for h in hits))

        py_only = retriever.search("repo-a", "Command.invoke", language="python")
        self.assertTrue(all(h.language == "python" for h in py_only))

        file_only = retriever.search("repo-a", "Command", file_path="docs/guide.md")
        self.assertEqual([h.point_id for h in file_only], ["3"])

        retriever.invalidate("repo-a")
        self.assertEqual(retriever.search("repo-a", "Command.invoke"), [])


class TestRRFAndHybrid(unittest.TestCase):
    def test_rrf_combines_ranks_without_summing_raw_scores_and_dedups(self) -> None:
        dense = [
            _doc("a", score=0.90),
            _doc("b", score=0.70),
        ]
        bm25 = [
            BM25SearchResult("b", 12.5, "repo-a", "src/core.py", "python", "Command.invoke", "method", "x", 1, 10),
            BM25SearchResult("c", 9.0, "repo-a", "src/other.py", "python", "other", "function", "y", 1, 5),
        ]
        fused = reciprocal_rank_fusion(dense, bm25, rrf_k=60, limit=10)
        # "b" appears in both lists (rank 2 dense + rank 1 bm25) -> highest RRF score!
        self.assertEqual(fused[0].point_id, "b")
        self.assertAlmostEqual(fused[0].rrf_score or 0.0, (1 / 62) + (1 / 61), places=5)
        self.assertEqual(fused[0].dense_score, 0.70)
        self.assertEqual(fused[0].bm25_score, 12.5)
        self.assertEqual(len(fused), 3)


class TestReranker(unittest.TestCase):
    def test_reranker_orders_deterministically_and_falls_back_on_error(self) -> None:
        cands = [
            RetrievalCandidate("p1", "repo-a", "a.py", "python", "a", "function", "alpha", 1, 5, rrf_score=0.03),
            RetrievalCandidate("p2", "repo-a", "b.py", "python", "b", "function", "beta", 1, 5, rrf_score=0.02),
        ]
        mock_model = MagicMock()
        mock_model.predict.return_value = [-1.5, 4.2]
        reranker = CrossEncoderReranker(
            config=RerankerConfig(max_candidates=2, batch_size=2),
            model_loader=lambda m, d, l: mock_model,
        )
        self.assertFalse(reranker.is_loaded)
        out, used = reranker.rerank("query", cands)
        self.assertTrue(used)
        self.assertTrue(reranker.is_loaded)
        self.assertEqual([c.point_id for c in out], ["p2", "p1"])
        self.assertEqual(out[0].rerank_score, 4.2)

        def fail_loader(m, d, l):
            raise RuntimeError("offline")

        fallback = CrossEncoderReranker(model_loader=fail_loader)
        fb_out, fb_used = fallback.rerank("query", cands)
        self.assertFalse(fb_used)
        self.assertEqual([c.point_id for c in fb_out], ["p1", "p2"])


class TestQueryRewriterAndOptimizer(unittest.TestCase):
    def test_overview_and_exact_symbol_detection(self) -> None:
        self.assertTrue(is_overview_question("What is the purpose of this repository?"))
        self.assertTrue(is_overview_question("Explain the architecture"))
        self.assertFalse(is_overview_question("What does Command.invoke do?"))
        self.assertTrue(is_simple_exact_symbol_query("Command.invoke"))
        self.assertTrue(is_simple_exact_symbol_query("What does Command.invoke do?"))

    def test_rewriter_validates_json_and_falls_back(self) -> None:
        llm = MagicMock()
        llm.generate.return_value = '{"queries": ["signer hmac verify", "unsign token"], "is_overview": false}'
        rewriter = QueryRewriter(llm_client=llm)
        queries, overview = rewriter.rewrite("How does signing work?")
        self.assertEqual(queries[0], "How does signing work?")
        self.assertIn("signer hmac verify", queries)
        self.assertFalse(overview)

        # Invalid JSON falls back safely to original query.
        llm.generate.return_value = "not valid json"
        fb_queries, _ = rewriter.rewrite("How does signing work?")
        self.assertEqual(fb_queries, ["How does signing work?"])

        # Exact symbol skips Groq call completely.
        llm.reset_mock()
        sym_queries, _ = rewriter.rewrite("What does Command.invoke do?")
        self.assertEqual(sym_queries, ["What does Command.invoke do?"])
        llm.generate.assert_not_called()

    def test_overview_selection_and_context_optimizer(self) -> None:
        docs = [
            _doc("1", file_path="src/a.py", start=1, end=10),
            _doc("2", file_path="src/a.py", start=12, end=20),
            _doc("3", file_path="src/a.py", start=22, end=30),
            _doc("4", file_path="README.md", language="markdown", chunk_type="line_window", start=1, end=20),
            _doc("5", file_path="pyproject.toml", language="toml", chunk_type="line_window", start=1, end=20),
        ]
        overview = select_overview_candidates(docs, limit=4)
        self.assertEqual(overview[0].file_path, "README.md")
        self.assertEqual(overview[1].file_path, "pyproject.toml")
        # Never more than 2 chunks from same file.
        self.assertLessEqual(sum(1 for c in overview if c.file_path == "src/a.py"), 2)

        # Overlap suppression and token budget.
        cands = [
            RetrievalCandidate("1", "repo-a", "a.py", "python", "f", "function", "x" * 200, 1, 10, rrf_score=0.03),
            RetrievalCandidate("2", "repo-a", "a.py", "python", "f", "function", "x" * 200, 2, 10, rrf_score=0.02),  # >70% overlap
            RetrievalCandidate("3", "repo-a", "b.py", "python", "g", "function", "y" * 2000, 1, 80, rrf_score=0.01),  # exceeds budget
        ]
        opt = optimize_context(cands, max_chunks=5, token_budget=200)
        self.assertEqual([c.point_id for c in opt], ["1"])


class TestRAGPipelineModes(unittest.TestCase):
    def test_hybrid_and_advanced_modes_with_metadata_and_insufficient_context(self) -> None:
        store = MagicMock()
        store.search.return_value = [
            _doc("1", "repo-a", "src/click/core.py", "Command.invoke", "def invoke(self, ctx): pass", score=0.82),
        ]
        bm25 = BM25Retriever()
        bm25.index_documents(
            "repo-a",
            [
                _doc("1", "repo-a", "src/click/core.py", "Command.invoke", "def invoke(self, ctx): pass"),
                _doc("2", "repo-a", "src/click/core.py", "Command", "class Command: pass"),
            ],
        )
        llm = MagicMock()
        llm.config = GroqConfig(api_key="dummy", model="openai/gpt-oss-120b")
        llm.generate.return_value = "Command.invoke runs the command callback [C1]."

        mock_rerank_model = MagicMock()
        mock_rerank_model.predict.side_effect = lambda pairs, **_kw: [
            5.0 - i for i in range(len(pairs))
        ]
        reranker = CrossEncoderReranker(model_loader=lambda m, d, l: mock_rerank_model)

        pipeline = RAGPipeline(
            vector_store=store,
            bm25_retriever=bm25,
            reranker=reranker,
            llm_client=llm,
            config=RAGConfig(retrieval_mode="advanced", default_top_k=5),
        )
        resp = pipeline.ask("repo-a", "What does Command.invoke do?")
        self.assertFalse(resp.insufficient_context)
        self.assertIsNotNone(resp.retrieval)
        self.assertEqual(resp.retrieval.retrieval_mode, "advanced")
        self.assertTrue(resp.retrieval.used_reranker)
        self.assertEqual(len(resp.citations), 1)
        self.assertEqual(resp.citations[0].citation_id, "C1")
        self.assertEqual(resp.citations[0].rerank_score, 5.0)

        # Insufficient evidence -> skips LLM.
        store.search.return_value = [_doc("z", "repo-a", "z.py", "z", "unrelated", score=0.05)]
        bm25.invalidate("repo-a")
        llm.reset_mock()
        insuff = pipeline.ask("repo-a", "How does Kubernetes autoscaling work?")
        self.assertTrue(insuff.insufficient_context)
        self.assertEqual(insuff.answer, INSUFFICIENT_CONTEXT_MESSAGE)
        llm.generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
