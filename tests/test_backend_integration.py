"""Integration test verifying FastAPI backend with real MySQL (repolens_db) and Qdrant.

Uses an isolated temporary repository ID and cleans up both MySQL and Qdrant
records in a ``finally`` block.
"""

from __future__ import annotations

import io
import uuid
import zipfile
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.database import get_session_factory
from backend.app.dependencies import get_rag_pipeline, get_vector_store
from backend.app.main import create_app
from backend.app.models import Repository
from rag_engine.generation import RAGPipeline


@pytest.mark.integration
def test_mysql_and_qdrant_backend_integration() -> None:
    """Verify /health, ZIP upload indexing, chat persistence, history, and deletion."""
    store = get_vector_store()
    mock_llm = MagicMock()
    mock_llm.config.model = "mock-groq-model"
    mock_llm.generate.return_value = "The `multiply` function multiplies x and y [C1]."

    pipeline = RAGPipeline(vector_store=store, llm_client=mock_llm)
    app = create_app()
    app.dependency_overrides[get_rag_pipeline] = lambda: pipeline

    unique_name = f"repolens-it-{uuid.uuid4().hex[:8]}"
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr(
            "demo/math_ops.py",
            "def multiply(x: int, y: int) -> int:\n    return x * y\n",
        )
    zip_bytes = zip_buf.getvalue()

    repo_id: str | None = None
    try:
        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"
            assert health.json()["database_connected"] is True
            assert health.json()["qdrant_connected"] is True

            upload = client.post(
                "/repositories/upload",
                files={"file": (f"{unique_name}.zip", zip_bytes, "application/zip")},
                data={"name": unique_name},
            )
            assert upload.status_code == 202
            repo_id = upload.json()["id"]

            status_res = client.get(f"/repositories/{repo_id}/status")
            assert status_res.status_code == 200
            assert status_res.json()["status"] == "completed"
            assert status_res.json()["latest_job"]["chunks_indexed"] == 1

            files_res = client.get(f"/repositories/{repo_id}/files")
            assert files_res.status_code == 200
            assert files_res.json()["files"] == ["demo/math_ops.py"]

            chat_res = client.post(
                "/chat",
                json={
                    "repository_id": repo_id,
                    "question": "What does multiply do?",
                    "top_k": 3,
                    "similarity_threshold": 0.1,
                },
            )
            assert chat_res.status_code == 200
            chat_data = chat_res.json()
            assert "multiply" in chat_data["answer"]
            assert len(chat_data["citations"]) == 1
            assert chat_data["citations"][0]["file_path"] == "demo/math_ops.py"

            hist = client.get(f"/chat/history?repository_id={repo_id}")
            assert hist.status_code == 200
            assert hist.json()["total"] == 1
            assert len(hist.json()["items"][0]["citations"]) == 1

            deleted = client.delete(f"/repositories/{repo_id}")
            assert deleted.status_code == 200
            assert deleted.json()["deleted_from_mysql"] is True
            assert deleted.json()["deleted_from_qdrant"] is True
            assert store.count_repository_chunks(repo_id) == 0
            repo_id = None
    finally:
        if repo_id is not None:
            try:
                store.delete_repository(repo_id)
            except Exception:
                pass
            db = get_session_factory()()
            try:
                rec = db.get(Repository, repo_id)
                if rec is not None:
                    db.delete(rec)
                    db.commit()
            finally:
                db.close()
