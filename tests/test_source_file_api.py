"""Security and functional tests for read-only source file retrieval and activity API."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import BackendSettings
from backend.app.database import Base, get_db
from backend.app.dependencies import get_settings
from backend.app.main import create_app
from backend.app.models import IndexingJob, Repository


def _make_app(snapshots_dir: Path, max_file_size_bytes: int = 1024):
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
            id="repo-snap",
            name="snap-demo",
            source_type="zip",
            source_url="upload://snap.zip",
            status="completed",
            files_loaded=1,
            chunks_created=1,
            chunks_indexed=1,
        )
    )
    db.add(
        IndexingJob(
            repository_id="repo-snap",
            status="completed",
            files_loaded=1,
            chunks_created=1,
            chunks_indexed=1,
            elapsed_seconds=0.42,
        )
    )
    db.commit()
    db.close()

    settings = BackendSettings(
        snapshots_dir=snapshots_dir,
        max_source_file_size_bytes=max_file_size_bytes,
    )
    app = create_app()

    def override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    return app


class TestSourceFileSecurityAndActivity(unittest.TestCase):
    """Verify strict path validation, secret/binary/size guards, and GET /jobs."""

    def test_source_file_retrieval_and_security_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshots_dir = Path(tmp) / "snapshots"
            repo_dir = snapshots_dir / "repo-snap"
            (repo_dir / "src").mkdir(parents=True, exist_ok=True)
            (repo_dir / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
            (repo_dir / ".env").write_text("SECRET=1\n", encoding="utf-8")
            (repo_dir / "bin.dat").write_bytes(b"abc\x00def")
            (repo_dir / "huge.py").write_text("x" * 2048, encoding="utf-8")

            app = _make_app(snapshots_dir=snapshots_dir, max_file_size_bytes=512)
            with TestClient(app) as client:
                ok = client.get("/repositories/repo-snap/files/content?path=src/main.py")
                self.assertEqual(ok.status_code, 200)
                body = ok.json()
                self.assertEqual(body["language"], "python")
                self.assertEqual(body["file_path"], "src/main.py")
                self.assertEqual(body["line_count"], 1)
                self.assertEqual(body["content"], "print('hi')\n")

                for bad_path in (
                    "../secret.txt",
                    "src/../../evil.py",
                    "/etc/passwd",
                    "C:/Windows/System32/cmd.exe",
                    ".env",
                    "src/.env.local",
                ):
                    with self.subTest(bad_path=bad_path):
                        resp = client.get(
                            "/repositories/repo-snap/files/content",
                            params={"path": bad_path},
                        )
                        self.assertEqual(resp.status_code, 403)

                binary = client.get("/repositories/repo-snap/files/content?path=bin.dat")
                self.assertEqual(binary.status_code, 400)

                huge = client.get("/repositories/repo-snap/files/content?path=huge.py")
                self.assertEqual(huge.status_code, 400)

                missing = client.get("/repositories/repo-snap/files/content?path=src/nope.py")
                self.assertEqual(missing.status_code, 404)

                # Activity endpoint returns real indexing jobs.
                jobs = client.get("/jobs")
                self.assertEqual(jobs.status_code, 200)
                jobs_body = jobs.json()
                self.assertEqual(jobs_body["total"], 1)
                self.assertEqual(jobs_body["items"][0]["repository_name"], "snap-demo")
                self.assertEqual(jobs_body["items"][0]["status"], "completed")

    def test_missing_snapshot_returns_404_with_clear_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(snapshots_dir=Path(tmp) / "empty_snapshots")
            with TestClient(app) as client:
                resp = client.get("/repositories/repo-snap/files/content?path=src/main.py")
                self.assertEqual(resp.status_code, 404)
                self.assertIn("snapshot", resp.json()["detail"].lower())

    def test_symlink_escape_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snapshots_dir = Path(tmp) / "snapshots"
            repo_dir = snapshots_dir / "repo-snap"
            repo_dir.mkdir(parents=True, exist_ok=True)
            app = _make_app(snapshots_dir=snapshots_dir)
            with (
                patch.object(Path, "is_symlink", return_value=True),
                TestClient(app) as client,
            ):
                resp = client.get("/repositories/repo-snap/files/content?path=src/link.py")
                self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
