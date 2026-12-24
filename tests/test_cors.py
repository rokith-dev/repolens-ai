"""Regression tests for FastAPI CORS configuration and preflight handling."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import BackendSettings
from backend.app.database import Base, get_db
from backend.app.dependencies import get_settings, get_vector_store
from backend.app.main import create_app


def _make_cors_client() -> TestClient:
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
    mock_store = MagicMock()
    mock_store.ensure_collection.return_value = None

    app = create_app()

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_vector_store] = lambda: mock_store
    return TestClient(app)


class TestCorsConfiguration(unittest.TestCase):
    """Ensure local Vite origins are allowed without wildcards or bypassing env config."""

    def test_from_env_preserves_custom_origin_and_adds_vite_origins_in_dev(self) -> None:
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "development",
                "CORS_ORIGINS": "http://localhost:3000",
            },
            clear=False,
        ):
            settings = BackendSettings.from_env(env_path="nonexistent.env")
            self.assertIn("http://localhost:3000", settings.cors_origins)
            self.assertIn("http://localhost:5173", settings.cors_origins)
            self.assertIn("http://127.0.0.1:5173", settings.cors_origins)
            self.assertNotIn("*", settings.cors_origins)

    def test_from_env_strips_wildcard_origin(self) -> None:
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "CORS_ORIGINS": "*,https://app.repolens.dev",
            },
            clear=False,
        ):
            settings = BackendSettings.from_env(env_path="nonexistent.env")
            self.assertNotIn("*", settings.cors_origins)
            self.assertEqual(settings.cors_origins, ("https://app.repolens.dev",))

    def test_cors_headers_and_preflight_for_both_vite_origins(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "development",
                "CORS_ORIGINS": "http://localhost:3000",
            },
            clear=False,
        ):
            client = _make_cors_client()
            for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
                with self.subTest(origin=origin):
                    for endpoint in ("/health", "/repositories"):
                        resp = client.get(endpoint, headers={"Origin": origin})
                        self.assertEqual(resp.status_code, 200)
                        self.assertEqual(
                            resp.headers.get("access-control-allow-origin"), origin
                        )

                    preflight = client.options(
                        "/repositories/github",
                        headers={
                            "Origin": origin,
                            "Access-Control-Request-Method": "POST",
                            "Access-Control-Request-Headers": "Content-Type",
                        },
                    )
                    self.assertEqual(preflight.status_code, 200)
                    self.assertEqual(
                        preflight.headers.get("access-control-allow-origin"), origin
                    )
                    allow_methods = preflight.headers.get(
                        "access-control-allow-methods", ""
                    )
                    self.assertIn("POST", allow_methods)

            # Untrusted origin must not receive Access-Control-Allow-Origin.
            evil = client.get(
                "/health", headers={"Origin": "https://untrusted.example.com"}
            )
            self.assertIsNone(evil.headers.get("access-control-allow-origin"))
        get_settings.cache_clear()


if __name__ == "__main__":
    unittest.main()
