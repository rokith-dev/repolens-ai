"""Unit tests for the FastAPI backend using TestClient, SQLite, and mocks."""

from __future__ import annotations

import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import BackendSettings
from backend.app.database import Base, get_db
from backend.app.dependencies import (
    get_embedding_service,
    get_rag_pipeline,
    get_vector_store,
)
from backend.app.main import create_app
from backend.app.models import Repository
from rag_engine.generation import INSUFFICIENT_CONTEXT_MESSAGE, Citation, RAGResponse


def _make_test_env():
    """Create an isolated in-memory SQLite DB, mocked pipeline/store, and TestClient."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    mock_store = MagicMock()
    mock_store.ensure_collection.return_value = None
    mock_store.delete_repository.return_value = None

    mock_pipeline = MagicMock()
    mock_pipeline.vector_store = mock_store
    mock_pipeline.repository_loader.load_from_github.return_value = SimpleNamespace(
        source="https://github.com/owner/demo.git",
        source_type="github",
        files=[SimpleNamespace(relative_path="src/main.py")],
    )
    mock_pipeline.repository_loader.load_from_zip.return_value = SimpleNamespace(
        source="demo.zip",
        source_type="zip",
        files=[SimpleNamespace(relative_path="src/app.py")],
    )
    mock_pipeline.index_loaded_repository.return_value = SimpleNamespace(
        files_loaded=1,
        files_skipped_sensitive=0,
        chunks_created=2,
        chunks_skipped_sensitive=0,
        chunks_indexed=2,
        elapsed_seconds=0.12,
    )
    mock_pipeline.ask.return_value = RAGResponse(
        repository_id="repo-1",
        question="What does main do?",
        answer="It starts the app [C1].",
        citations=[
            Citation(
                citation_id="C1",
                file_path="src/main.py",
                start_line=1,
                end_line=5,
                symbol_name="main",
                language="python",
                score=0.89,
                snippet="def main(): pass",
            )
        ],
        invalid_citation_ids=[],
        retrieved_count=1,
        insufficient_context=False,
        model_name="openai/gpt-oss-120b",
        response_time_seconds=0.55,
    )

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_vector_store] = lambda: mock_store
    app.dependency_overrides[get_rag_pipeline] = lambda: mock_pipeline

    return app, TestingSessionLocal, mock_store, mock_pipeline


class TestBackendConfigAndSingletons(unittest.TestCase):
    """Tests for safe MySQL password encoding and shared embedding singleton."""

    def test_mysql_url_escapes_special_characters_in_password(self) -> None:
        settings = BackendSettings(
            mysql_user="root",
            mysql_password="p@ss:/word#1?%20!",
            mysql_host="127.0.0.1",
            mysql_port=3306,
            mysql_database="repolens_db",
        )
        url = settings.build_mysql_url()
        self.assertEqual(url.password, "p@ss:/word#1?%20!")
        self.assertNotIn("p@ss:/word#1?%20!", repr(settings))
        rendered = url.render_as_string(hide_password=False)
        self.assertIn("p%40ss%3A%2Fword%231%3F%2520%21", rendered)

    def test_embedding_service_is_singleton(self) -> None:
        get_embedding_service.cache_clear()
        s1 = get_embedding_service()
        s2 = get_embedding_service()
        self.assertIs(s1, s2)


class TestFastAPIEndpoints(unittest.TestCase):
    """Unit tests covering all Phase 7 REST API endpoints."""

    def test_health_and_swagger_ui(self) -> None:
        app, _, mock_store, _ = _make_test_env()
        with TestClient(app) as client:
            res = client.get("/health")
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertEqual(body["status"], "ok")
            self.assertTrue(body["database_connected"])
            self.assertTrue(body["qdrant_connected"])

            mock_store.ensure_collection.side_effect = RuntimeError("down")
            res_deg = client.get("/health")
            self.assertEqual(res_deg.status_code, 200)
            self.assertEqual(res_deg.json()["status"], "degraded")
            self.assertFalse(res_deg.json()["qdrant_connected"])

            docs = client.get("/docs")
            self.assertEqual(docs.status_code, 200)
            openapi = client.get("/openapi.json")
            self.assertEqual(openapi.status_code, 200)
            paths = openapi.json()["paths"]
            for expected in (
                "/health",
                "/repositories/github",
                "/repositories/upload",
                "/repositories",
                "/repositories/{repository_id}",
                "/repositories/{repository_id}/status",
                "/repositories/{repository_id}/files",
                "/chat",
                "/chat/history",
            ):
                self.assertIn(expected, paths)

    def test_github_indexing_duplicate_validation_and_queries(self) -> None:
        app, session_factory, _, _ = _make_test_env()
        with (
            patch("backend.app.routes.repositories.get_session_factory", return_value=session_factory),
            TestClient(app) as client,
        ):
            bad = client.post("/repositories/github", json={"url": "http://gitlab.com/a/b"})
            self.assertEqual(bad.status_code, 400)

            created = client.post(
                "/repositories/github",
                json={"url": "https://github.com/rokith-dev/demo-repo"},
            )
            self.assertEqual(created.status_code, 202)
            repo_id = created.json()["id"]

            dup = client.post(
                "/repositories/github",
                json={"url": "https://github.com/rokith-dev/demo-repo.git"},
            )
            self.assertEqual(dup.status_code, 409)

            status_res = client.get(f"/repositories/{repo_id}/status")
            self.assertEqual(status_res.status_code, 200)
            self.assertEqual(status_res.json()["status"], "completed")
            self.assertEqual(status_res.json()["latest_job"]["chunks_indexed"], 2)

            files_res = client.get(f"/repositories/{repo_id}/files?limit=10&offset=0")
            self.assertEqual(files_res.status_code, 200)
            self.assertEqual(files_res.json()["files"], ["src/main.py"])

            list_res = client.get("/repositories?limit=10&offset=0")
            self.assertEqual(list_res.status_code, 200)
            self.assertEqual(list_res.json()["total"], 1)

            not_found = client.get("/repositories/missing-id")
            self.assertEqual(not_found.status_code, 404)

    def test_upload_validation_and_delete_partial_failure(self) -> None:
        app, session_factory, mock_store, _ = _make_test_env()
        with (
            patch("backend.app.routes.repositories.get_session_factory", return_value=session_factory),
            TestClient(app) as client,
        ):
            bad_ext = client.post(
                "/repositories/upload",
                files={"file": ("notes.txt", b"hello", "text/plain")},
            )
            self.assertEqual(bad_ext.status_code, 400)

            empty = client.post(
                "/repositories/upload",
                files={"file": ("empty.zip", b"", "application/zip")},
            )
            self.assertEqual(empty.status_code, 400)

            valid = client.post(
                "/repositories/upload",
                files={"file": ("sample.zip", io.BytesIO(b"PK\x05\x06" + b"\x00" * 18), "application/zip")},
                data={"name": "uploaded-sample"},
            )
            self.assertEqual(valid.status_code, 202)
            repo_id = valid.json()["id"]

            # Simulate Qdrant cleanup failure -> MySQL delete still succeeds with warning.
            mock_store.delete_repository.side_effect = RuntimeError("qdrant unavailable")
            deleted = client.delete(f"/repositories/{repo_id}")
            self.assertEqual(deleted.status_code, 200)
            body = deleted.json()
            self.assertTrue(body["deleted_from_mysql"])
            self.assertFalse(body["deleted_from_qdrant"])
            self.assertIsNotNone(body["warning"])

            after = client.get(f"/repositories/{repo_id}")
            self.assertEqual(after.status_code, 404)

    def test_chat_persistence_history_and_insufficient_context(self) -> None:
        app, session_factory, _, mock_pipeline = _make_test_env()
        db = session_factory()
        db.add(
            Repository(
                id="repo-ready",
                name="ready",
                source_type="github",
                source_url="https://github.com/owner/ready.git",
                status="completed",
                file_paths_json=json.dumps(["src/main.py"]),
            )
        )
        db.add(
            Repository(
                id="repo-pending",
                name="pending",
                source_type="github",
                source_url="https://github.com/owner/pending.git",
                status="pending",
            )
        )
        db.commit()
        db.close()

        with TestClient(app) as client:
            self.assertEqual(
                client.post(
                    "/chat",
                    json={"repository_id": "missing", "question": "hi"},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.post(
                    "/chat",
                    json={"repository_id": "repo-pending", "question": "hi"},
                ).status_code,
                409,
            )

            chat_res = client.post(
                "/chat",
                json={"repository_id": "repo-ready", "question": "What does main do?"},
            )
            self.assertEqual(chat_res.status_code, 200)
            data = chat_res.json()
            self.assertEqual(data["answer"], "It starts the app [C1].")
            self.assertEqual(len(data["citations"]), 1)
            session_id = data["session_id"]

            # Insufficient context exchange.
            mock_pipeline.ask.return_value = RAGResponse(
                repository_id="repo-ready",
                question="Unknown?",
                answer=INSUFFICIENT_CONTEXT_MESSAGE,
                citations=[],
                invalid_citation_ids=[],
                retrieved_count=0,
                insufficient_context=True,
                model_name="openai/gpt-oss-120b",
                response_time_seconds=0.1,
            )
            insuff = client.post(
                "/chat",
                json={
                    "repository_id": "repo-ready",
                    "session_id": session_id,
                    "question": "Unknown?",
                },
            )
            self.assertEqual(insuff.status_code, 200)
            self.assertTrue(insuff.json()["insufficient_context"])

            history = client.get(
                f"/chat/history?repository_id=repo-ready&session_id={session_id}&limit=10"
            )
            self.assertEqual(history.status_code, 200)
            hist_body = history.json()
            self.assertEqual(hist_body["total"], 2)
            self.assertEqual(len(hist_body["items"]), 2)


if __name__ == "__main__":
    unittest.main()
