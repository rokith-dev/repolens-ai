"""Unit and API tests for Phase 10 code intelligence, graph builder, and graph-enhanced RAG."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.code_intelligence.analyzer import analyze_repository_directory
from backend.app.code_intelligence.graph_builder import (
    analyze_symbol_impact,
    build_architecture_summary,
    build_networkx_graph,
    detect_circular_dependencies,
    export_subgraph,
    find_related_symbols_for_rag,
)
from backend.app.code_intelligence.service import CodeIntelligenceService
from backend.app.config import BackendSettings
from backend.app.database import Base, get_db
from backend.app.dependencies import get_code_intelligence_service, get_settings
from backend.app.main import create_app
from backend.app.models import Repository
from rag_engine.generation.rag_pipeline import should_expand_graph


def _write_sample_repo(root: Path) -> None:
    pkg = root / "src" / "demo"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(
        "from .auth import login_user\n__all__ = ['login_user']\n",
        encoding="utf-8",
    )
    (pkg / "db.py").write_text(
        "def get_user(username: str):\n    return {'user': username}\n",
        encoding="utf-8",
    )
    (pkg / "auth.py").write_text(
        "import hashlib\n"
        "from .db import get_user\n"
        "class BaseAuth:\n"
        "    pass\n"
        "class TokenAuth(BaseAuth):\n"
        "    def __init__(self, secret: str):\n"
        "        self.secret = secret\n"
        "def verify_password(username: str, pw: str) -> bool:\n"
        "    return get_user(username) is not None and bool(pw)\n"
        "def login_user(username: str, pw: str) -> bool:\n"
        "    return verify_password(username, pw)\n",
        encoding="utf-8",
    )
    (pkg / "cycle_a.py").write_text(
        "from .cycle_b import helper_b\ndef helper_a():\n    return helper_b()\n",
        encoding="utf-8",
    )
    (pkg / "cycle_b.py").write_text(
        "from .cycle_a import helper_a\ndef helper_b():\n    return helper_a()\n",
        encoding="utf-8",
    )
    (pkg / "broken.py").write_text("def syntax_err(:\n    pass\n", encoding="utf-8")


class TestStaticAnalyzerAndGraphBuilder(unittest.TestCase):
    def test_extracts_symbols_imports_calls_inheritance_and_cycles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_sample_repo(root)

            analysis = analyze_repository_directory("repo-test", root)
            self.assertEqual(analysis.files_analyzed, 6)
            qnames = {s.qualified_name for s in analysis.symbols}
            self.assertIn("login_user", qnames)
            self.assertIn("verify_password", qnames)
            self.assertIn("get_user", qnames)
            self.assertIn("TokenAuth", qnames)
            self.assertIn("TokenAuth.__init__", qnames)

            types = {s.qualified_name: s.symbol_type for s in analysis.symbols}
            self.assertEqual(types["TokenAuth.__init__"], "constructor")
            self.assertEqual(types["TokenAuth"], "class")

            rel_types = {r.relationship_type for r in analysis.relationships}
            self.assertIn("IMPORTS", rel_types)
            self.assertIn("DEFINES", rel_types)
            self.assertIn("CONTAINS", rel_types)
            self.assertIn("CALLS", rel_types)
            self.assertIn("INHERITS", rel_types)

            external_imports = {
                r.target_name for r in analysis.relationships if r.is_external and r.relationship_type == "IMPORTS"
            }
            self.assertIn("hashlib", external_imports)

            graph = build_networkx_graph(analysis.symbols, analysis.relationships)
            cycles = detect_circular_dependencies(graph, max_cycles=5)
            self.assertGreaterEqual(len(cycles), 1)

            arch = build_architecture_summary(graph)
            self.assertEqual(arch["module_count"], 6)
            self.assertIn("hashlib", arch["external_dependencies"])

            # Bounded subgraph export
            sub = export_subgraph(graph, max_nodes=4, max_edges=5)
            self.assertLessEqual(len(sub["nodes"]), 4)
            self.assertLessEqual(len(sub["edges"]), 5)
            self.assertTrue(sub["truncated"])

            # Impact analysis for get_user -> should include verify_password & login_user!
            get_user_id = next(s.id for s in analysis.symbols if s.qualified_name == "get_user")
            impact = analyze_symbol_impact(graph, get_user_id, depth=2)
            impacted_names = {x["name"] for x in impact["dependent_functions"]}
            self.assertIn("verify_password", impacted_names)
            self.assertIn("login_user", impacted_names)

            # Graph RAG expansion helper
            related = find_related_symbols_for_rag(graph, ["src/demo/auth.py"], ["login_user"])
            self.assertIn("verify_password", {r["symbol_name"] for r in related})

    def test_selective_graph_expansion_heuristic(self) -> None:
        self.assertTrue(should_expand_graph("Explain the architecture of this repo", True))
        self.assertTrue(should_expand_graph("What might be affected if I modify Command.invoke?", False))
        self.assertTrue(should_expand_graph("Which modules depend on core.py?", False))
        self.assertFalse(should_expand_graph("What does base64_encode return?", False))


class TestGraphPersistenceAndAPIs(unittest.TestCase):
    def test_persist_rebuild_isolation_and_all_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshots_dir = Path(tmp) / "snapshots"
            _write_sample_repo(snapshots_dir / "repo-ci")

            engine = create_engine(
                "sqlite://",
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
                future=True,
            )
            Base.metadata.create_all(engine)
            SessionLocal = sessionmaker(
                bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
            )

            db = SessionLocal()
            db.add(
                Repository(
                    id="repo-ci",
                    name="demo-ci",
                    source_type="zip",
                    source_url="upload://demo.zip",
                    status="completed",
                )
            )
            db.commit()

            ci_service = CodeIntelligenceService()
            rec = ci_service.build_and_persist_graph(
                db, repository_id="repo-ci", snapshots_dir=snapshots_dir
            )
            self.assertEqual(rec.status, "completed")
            self.assertGreater(rec.symbols_count, 5)
            # Idempotent rebuild yields identical symbol count.
            rec2 = ci_service.build_and_persist_graph(
                db, repository_id="repo-ci", snapshots_dir=snapshots_dir
            )
            self.assertEqual(rec2.symbols_count, rec.symbols_count)
            db.close()

            settings = BackendSettings(snapshots_dir=snapshots_dir)
            app = create_app()

            def override_db():
                s = SessionLocal()
                try:
                    yield s
                finally:
                    s.close()

            app.dependency_overrides[get_db] = override_db
            app.dependency_overrides[get_settings] = lambda: settings
            app.dependency_overrides[get_code_intelligence_service] = lambda: ci_service

            with TestClient(app) as client:
                st = client.get("/repositories/repo-ci/graph/status")
                self.assertEqual(st.status_code, 200)
                self.assertEqual(st.json()["status"], "completed")

                g = client.get("/repositories/repo-ci/graph?max_nodes=50")
                self.assertEqual(g.status_code, 200)
                self.assertGreater(len(g.json()["nodes"]), 0)

                syms = client.get("/repositories/repo-ci/symbols?q=get_user")
                self.assertEqual(syms.status_code, 200)
                self.assertGreaterEqual(syms.json()["total"], 1)
                sym_id = syms.json()["items"][0]["id"]

                detail = client.get(f"/repositories/repo-ci/symbols/{sym_id}")
                self.assertEqual(detail.status_code, 200)

                refs = client.get(f"/repositories/repo-ci/symbols/{sym_id}/references")
                self.assertEqual(refs.status_code, 200)
                self.assertIn("incoming", refs.json())

                deps = client.get("/repositories/repo-ci/dependencies")
                self.assertEqual(deps.status_code, 200)
                self.assertIn("hashlib", deps.json()["external_dependencies"])

                arch = client.get("/repositories/repo-ci/architecture")
                self.assertEqual(arch.status_code, 200)
                self.assertEqual(arch.json()["module_count"], 6)

                imp = client.get(f"/repositories/repo-ci/impact/{sym_id}")
                self.assertEqual(imp.status_code, 200)
                self.assertGreaterEqual(imp.json()["total_impacted_nodes"], 1)

                # Unknown repo returns 404 (isolation).
                self.assertEqual(
                    client.get("/repositories/missing/graph").status_code, 404
                )


if __name__ == "__main__":
    unittest.main()
