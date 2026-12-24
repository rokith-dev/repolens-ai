"""Unit tests for rag_engine.ingestion.repository_loader."""

from __future__ import annotations

import stat
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from rag_engine.ingestion import (
    IngestionConfig,
    InvalidRepositoryError,
    LimitExceededError,
    RepositoryLoader,
    UnsafePathError,
    is_allowed_file,
    is_ignored_path,
    validate_github_url,
)


def _create_zip(zip_path: Path, entries: dict[str, bytes]) -> None:
    """Create a ZIP archive from a mapping of archive member names to bytes."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


class TestGitHubUrlValidation(unittest.TestCase):
    """Tests for validate_github_url."""

    def test_valid_github_urls(self) -> None:
        self.assertEqual(
            validate_github_url("https://github.com/rokith-dev/repolens-ai"),
            "https://github.com/rokith-dev/repolens-ai.git",
        )
        self.assertEqual(
            validate_github_url("https://github.com/rokith-dev/repolens-ai.git"),
            "https://github.com/rokith-dev/repolens-ai.git",
        )
        self.assertEqual(
            validate_github_url("https://www.github.com/openai/openai-python/"),
            "https://github.com/openai/openai-python.git",
        )

    def test_invalid_github_urls(self) -> None:
        invalid_urls = [
            "",
            "http://github.com/owner/repo",
            "git@github.com:owner/repo.git",
            "file:///C:/Windows/System32",
            "https://gitlab.com/owner/repo",
            "https://user:pass@github.com/owner/repo",
            "https://github.com/owner",
            "https://github.com/owner/repo/tree/main",
            "https://github.com/owner/repo?tab=readme",
            "https://github.com/owner/repo#section",
            "https://github.com/owner/..",
            "https://github.com/-badowner/repo",
            "https://github.com/owner/repo with spaces",
        ]
        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(InvalidRepositoryError):
                    validate_github_url(url)


class TestFilteringHelpers(unittest.TestCase):
    """Tests for ignored directory and file-type validation helpers."""

    def test_ignored_directories(self) -> None:
        self.assertTrue(is_ignored_path(".git/config"))
        self.assertTrue(is_ignored_path("frontend/node_modules/pkg/index.js"))
        self.assertTrue(is_ignored_path(".venv/Lib/site-packages/mod.py"))
        self.assertTrue(is_ignored_path("venv/Scripts/activate"))
        self.assertTrue(is_ignored_path("src/__pycache__/app.cpython-312.pyc"))
        self.assertFalse(is_ignored_path("src/app.py"))
        self.assertFalse(is_ignored_path("README.md"))

    def test_allowed_and_rejected_files(self) -> None:
        self.assertTrue(is_allowed_file("src/main.py"))
        self.assertTrue(is_allowed_file("web/App.tsx"))
        self.assertTrue(is_allowed_file(".env.example"))
        self.assertTrue(is_allowed_file("Dockerfile"))
        self.assertTrue(is_allowed_file("README.md"))

        self.assertFalse(is_allowed_file(".env"))
        self.assertFalse(is_allowed_file(".env.local"))
        self.assertFalse(is_allowed_file("bin/tool.exe"))
        self.assertFalse(is_allowed_file("assets/logo.png"))
        self.assertFalse(is_allowed_file("secrets/private.pem"))
        self.assertFalse(is_allowed_file("data/archive.zip"))


class TestZipIngestion(unittest.TestCase):
    """Tests for RepositoryLoader.load_from_zip."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.loader = RepositoryLoader()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_valid_zip_extracts_and_filters(self) -> None:
        zip_path = self.base / "valid_repo.zip"
        dest_dir = self.base / "extracted"
        _create_zip(
            zip_path,
            {
                "repo/README.md": b"# Demo Repo\n",
                "repo/src/app.py": b"print('hello')\n",
                "repo/.env.example": b"API_KEY=placeholder\n",
                "repo/.env": b"API_KEY=real_secret\n",
                "repo/.git/HEAD": b"ref: refs/heads/main\n",
                "repo/node_modules/lib/index.js": b"module.exports = {};\n",
                "repo/.venv/Scripts/python.exe": b"binary",
                "repo/venv/lib/site.py": b"pass\n",
                "repo/__pycache__/app.cpython-312.pyc": b"\x00\x01",
                "repo/assets/logo.png": b"\x89PNG",
            },
        )

        result = self.loader.load_from_zip(zip_path, destination_dir=dest_dir)
        rel_paths = sorted(f.relative_path for f in result.files)

        self.assertEqual(result.source_type, "zip")
        self.assertEqual(
            rel_paths,
            [
                "repo/.env.example",
                "repo/README.md",
                "repo/src/app.py",
            ],
        )
        self.assertIn("repo/.git/HEAD", result.skipped_files)
        self.assertIn("repo/node_modules/lib/index.js", result.skipped_files)
        self.assertIn("repo/.env", result.skipped_files)
        self.assertIn("repo/assets/logo.png", result.skipped_files)
        self.assertGreater(result.total_size_bytes, 0)
        self.assertFalse((dest_dir / "repo" / ".env").exists())

    def test_missing_and_invalid_zip_raise_error(self) -> None:
        with self.assertRaises(InvalidRepositoryError):
            self.loader.load_from_zip(self.base / "does_not_exist.zip")

        bad_zip = self.base / "not_a_zip.zip"
        bad_zip.write_text("definitely not a zip file", encoding="utf-8")
        with self.assertRaises(InvalidRepositoryError):
            self.loader.load_from_zip(bad_zip)

    def test_zip_slip_paths_rejected(self) -> None:
        unsafe_entries = [
            "../evil.py",
            "repo/../../evil.py",
            "..\\evil.py",
            "repo\\..\\..\\evil.py",
            "/etc/passwd",
            "C:/Windows/System32/evil.py",
            "C:\\evil.py",
        ]
        for idx, unsafe_name in enumerate(unsafe_entries):
            with self.subTest(entry=unsafe_name):
                zip_path = self.base / f"unsafe_{idx}.zip"
                dest_dir = self.base / f"unsafe_out_{idx}"
                _create_zip(zip_path, {unsafe_name: b"malicious"})
                with self.assertRaises(UnsafePathError):
                    self.loader.load_from_zip(zip_path, destination_dir=dest_dir)
                self.assertFalse(dest_dir.exists())

    def test_zip_null_byte_entry_rejected(self) -> None:
        zip_path = self.base / "null_byte.zip"
        dest_dir = self.base / "null_byte_out"
        _create_zip(zip_path, {"repo/safe.py": b"print('hi')"})

        bad_info = zipfile.ZipInfo("repo/safe.py")
        bad_info.filename = "repo/null\x00byte.py"

        with patch.object(zipfile.ZipFile, "infolist", return_value=[bad_info]):
            with self.assertRaises(UnsafePathError):
                self.loader.load_from_zip(zip_path, destination_dir=dest_dir)
        self.assertFalse(dest_dir.exists())

    def test_zip_symlink_entry_rejected(self) -> None:
        zip_path = self.base / "symlink.zip"
        dest_dir = self.base / "symlink_out"
        with zipfile.ZipFile(zip_path, "w") as zf:
            info = zipfile.ZipInfo("repo/link.py")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")

        with self.assertRaises(UnsafePathError):
            self.loader.load_from_zip(zip_path, destination_dir=dest_dir)
        self.assertFalse(dest_dir.exists())

    def test_file_size_and_count_limits(self) -> None:
        small_config = IngestionConfig(max_file_size_bytes=20)
        loader = RepositoryLoader(small_config)
        zip_path = self.base / "big_file.zip"
        _create_zip(zip_path, {"repo/large.py": b"x" * 100})
        with self.assertRaises(LimitExceededError):
            loader.load_from_zip(zip_path, destination_dir=self.base / "out_big")

        count_config = IngestionConfig(max_file_count=2)
        count_loader = RepositoryLoader(count_config)
        many_zip = self.base / "many.zip"
        _create_zip(
            many_zip,
            {
                "repo/a.py": b"a",
                "repo/b.py": b"b",
                "repo/c.py": b"c",
            },
        )
        with self.assertRaises(LimitExceededError):
            count_loader.load_from_zip(many_zip, destination_dir=self.base / "out_many")

        total_config = IngestionConfig(max_extracted_size_bytes=15, max_file_size_bytes=10)
        total_loader = RepositoryLoader(total_config)
        total_zip = self.base / "total.zip"
        _create_zip(
            total_zip,
            {
                "repo/a.py": b"1234567890",
                "repo/b.py": b"1234567890",
            },
        )
        with self.assertRaises(LimitExceededError):
            total_loader.load_from_zip(total_zip, destination_dir=self.base / "out_total")

        zip_size_config = IngestionConfig(max_zip_size_bytes=10)
        zip_size_loader = RepositoryLoader(zip_size_config)
        with self.assertRaises(LimitExceededError):
            zip_size_loader.load_from_zip(total_zip, destination_dir=self.base / "out_zsize")


class TestGitHubCloning(unittest.TestCase):
    """Tests for RepositoryLoader.load_from_github using mocked subprocess calls."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.loader = RepositoryLoader()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_clone_valid_github_repo_and_filter_files(self) -> None:
        dest_dir = self.base / "cloned_repo"

        def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
            target = Path(cmd[-1])
            (target / "src").mkdir(parents=True, exist_ok=True)
            (target / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
            (target / ".git").mkdir(exist_ok=True)
            (target / ".git" / "config").write_text("[core]\n", encoding="utf-8")
            (target / "node_modules" / "pkg").mkdir(parents=True, exist_ok=True)
            (target / "node_modules" / "pkg" / "index.js").write_text("", encoding="utf-8")
            (target / ".env").write_text("SECRET=1\n", encoding="utf-8")
            mock = MagicMock()
            mock.returncode = 0
            mock.stderr = ""
            mock.stdout = ""
            return mock

        with patch("rag_engine.ingestion.repository_loader.subprocess.run", side_effect=fake_run) as mock_run:
            result = self.loader.load_from_github(
                "https://github.com/rokith-dev/repolens-ai",
                destination_dir=dest_dir,
            )

        self.assertEqual(result.source_type, "github")
        self.assertEqual(result.source, "https://github.com/rokith-dev/repolens-ai.git")
        self.assertEqual([f.relative_path for f in result.files], ["src/main.py"])
        self.assertIn(".env", result.skipped_files)

        called_kwargs = mock_run.call_args.kwargs
        self.assertFalse(called_kwargs.get("shell"))

    def test_clone_failure_cleans_up_destination(self) -> None:
        dest_dir = self.base / "failed_clone"
        mock_result = MagicMock(returncode=128, stderr="repository not found", stdout="")

        with patch(
            "rag_engine.ingestion.repository_loader.subprocess.run",
            return_value=mock_result,
        ):
            with self.assertRaises(InvalidRepositoryError):
                self.loader.load_from_github(
                    "https://github.com/rokith-dev/missing-repo",
                    destination_dir=dest_dir,
                )

        self.assertFalse(dest_dir.exists())

    def test_clone_timeout_raises_error(self) -> None:
        dest_dir = self.base / "timeout_clone"
        with patch(
            "rag_engine.ingestion.repository_loader.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="git", timeout=1),
        ):
            with self.assertRaises(InvalidRepositoryError):
                self.loader.load_from_github(
                    "https://github.com/rokith-dev/slow-repo",
                    destination_dir=dest_dir,
                )

        self.assertFalse(dest_dir.exists())


if __name__ == "__main__":
    unittest.main()
