"""Safe repository ingestion utilities for RepoLens AI.

Supports:
- Extracting uploaded ZIP repositories with Zip Slip and zip-bomb protection.
- Shallow-cloning validated public GitHub repository URLs.
- Filtering ignored directories, binary/secret files, and oversized files.

This module never executes code from ingested repositories and is compatible
with Python 3.12 on Windows.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable
from urllib.parse import urlparse

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
        "dist",
        "build",
        ".next",
        ".nuxt",
        "out",
        "target",
        "bin",
        "obj",
        ".idea",
        ".vscode",
        ".gradle",
        "coverage",
        "htmlcov",
        "vendor",
    }
)

DEFAULT_ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".pyi",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".java",
        ".kt",
        ".kts",
        ".go",
        ".rs",
        ".c",
        ".h",
        ".cpp",
        ".hpp",
        ".cc",
        ".cxx",
        ".cs",
        ".rb",
        ".php",
        ".swift",
        ".scala",
        ".r",
        ".sql",
        ".sh",
        ".bash",
        ".zsh",
        ".ps1",
        ".bat",
        ".cmd",
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".sass",
        ".less",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".conf",
        ".xml",
        ".md",
        ".mdx",
        ".rst",
        ".txt",
        ".csv",
        ".graphql",
        ".gql",
        ".proto",
        ".dockerfile",
    }
)

DEFAULT_ALLOWED_FILENAMES: frozenset[str] = frozenset(
    {
        "dockerfile",
        "makefile",
        "readme",
        "license",
        "procfile",
        "pipfile",
        "gemfile",
        "rakefile",
        "cmakelists.txt",
        ".gitignore",
        ".gitattributes",
        ".dockerignore",
        ".editorconfig",
        ".env.example",
    }
)

DEFAULT_IGNORED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".o",
        ".obj",
        ".a",
        ".lib",
        ".pyc",
        ".pyo",
        ".pyd",
        ".class",
        ".jar",
        ".war",
        ".ear",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".ico",
        ".svg",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
        ".mkv",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".faiss",
        ".pkl",
        ".pickle",
        ".parquet",
        ".npy",
        ".npz",
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".crt",
    }
)

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_CHUNK_SIZE = 65_536


class RepositoryIngestionError(Exception):
    """Base exception for repository ingestion failures."""


class InvalidRepositoryError(RepositoryIngestionError):
    """Raised when a repository archive, path, or GitHub URL is invalid."""


class UnsafePathError(RepositoryIngestionError):
    """Raised when a path traversal, symlink, or unsafe archive entry is detected."""


class LimitExceededError(RepositoryIngestionError):
    """Raised when configured file-size, count, or extraction limits are exceeded."""


@dataclass(frozen=True)
class IngestionConfig:
    """Configurable limits and filtering rules for repository ingestion."""

    max_zip_size_bytes: int = 200 * 1024 * 1024
    max_extracted_size_bytes: int = 500 * 1024 * 1024
    max_file_size_bytes: int = 512 * 1024
    max_file_count: int = 10_000
    max_compression_ratio: float = 100.0
    min_size_for_ratio_check: int = 1024 * 1024
    clone_timeout_seconds: int = 120
    ignored_dirs: frozenset[str] = field(default_factory=lambda: DEFAULT_IGNORED_DIRS)
    allowed_extensions: frozenset[str] = field(
        default_factory=lambda: DEFAULT_ALLOWED_EXTENSIONS
    )
    allowed_filenames: frozenset[str] = field(
        default_factory=lambda: DEFAULT_ALLOWED_FILENAMES
    )
    ignored_extensions: frozenset[str] = field(
        default_factory=lambda: DEFAULT_IGNORED_EXTENSIONS
    )


@dataclass(frozen=True)
class LoadedFile:
    """Metadata for a single validated file inside an ingested repository."""

    relative_path: str
    absolute_path: Path
    extension: str
    size_bytes: int


@dataclass
class LoadedRepository:
    """Result returned after safely loading a repository."""

    source: str
    source_type: str
    root_path: Path
    files: list[LoadedFile]
    skipped_files: list[str]
    total_size_bytes: int


def _remove_readonly_on_exc(
    func: Callable[..., Any], path: str, exc: BaseException
) -> None:
    """Clear read-only attributes on Windows before retrying deletion."""
    if isinstance(exc, PermissionError):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    else:
        raise exc


def _safe_rmtree(path: Path) -> None:
    """Remove a directory tree cleanly, including read-only files on Windows."""
    if path.exists():
        shutil.rmtree(path, onexc=_remove_readonly_on_exc)


def _normalize_entry_parts(raw_path: str) -> tuple[str, ...]:
    """Validate and split a raw archive path into safe relative components."""
    if not raw_path or "\x00" in raw_path:
        raise UnsafePathError(f"Unsafe archive entry path: {raw_path!r}")

    normalized = raw_path.replace("\\", "/")

    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        raise UnsafePathError(f"Absolute or drive-letter path rejected: {raw_path!r}")

    pure = PurePosixPath(normalized)
    if pure.is_absolute():
        raise UnsafePathError(f"Absolute path rejected: {raw_path!r}")

    parts: list[str] = []
    for part in pure.parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise UnsafePathError(f"Path traversal entry rejected: {raw_path!r}")
        if _WINDOWS_DRIVE_RE.match(part):
            raise UnsafePathError(f"Drive-letter segment rejected: {raw_path!r}")
        parts.append(part)

    return tuple(parts)


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """Return True if a ZIP entry represents a symbolic link."""
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def is_ignored_path(
    relative_path: str | PurePosixPath,
    ignored_dirs: frozenset[str] = DEFAULT_IGNORED_DIRS,
) -> bool:
    """Return True if any directory segment of a relative path should be ignored."""
    normalized = str(relative_path).replace("\\", "/")
    parts = [p for p in PurePosixPath(normalized).parts if p not in ("", ".")]
    lowered_ignored = {d.lower() for d in ignored_dirs}
    return any(part.lower() in lowered_ignored for part in parts[:-1])


def is_allowed_file(
    relative_path: str | PurePosixPath,
    config: IngestionConfig | None = None,
) -> bool:
    """Validate whether a file should be ingested based on name and extension."""
    cfg = config or IngestionConfig()
    name = PurePosixPath(str(relative_path).replace("\\", "/")).name
    lower_name = name.lower()

    if not lower_name:
        return False

    # Allow explicitly safe filenames first (e.g., ".env.example", "Dockerfile").
    if lower_name in {f.lower() for f in cfg.allowed_filenames}:
        return True

    # Explicitly reject secret env files such as ".env" and ".env.local".
    if lower_name == ".env" or lower_name.startswith(".env."):
        return False

    suffix = PurePosixPath(lower_name).suffix
    if suffix in {ext.lower() for ext in cfg.ignored_extensions}:
        return False

    return suffix in {ext.lower() for ext in cfg.allowed_extensions}


def validate_github_url(url: str) -> str:
    """Validate a public GitHub HTTPS URL and return its normalized clone URL.

    Raises:
        InvalidRepositoryError: If the URL is not a valid public GitHub repo URL.
    """
    if not isinstance(url, str):
        raise InvalidRepositoryError("GitHub URL must be a string.")

    cleaned = url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise InvalidRepositoryError(f"Invalid GitHub URL: {url!r}")

    parsed = urlparse(cleaned)

    if parsed.scheme.lower() != "https":
        raise InvalidRepositoryError(
            "Only HTTPS GitHub repository URLs are allowed."
        )

    if parsed.username or parsed.password:
        raise InvalidRepositoryError(
            "GitHub URLs with embedded credentials are not allowed."
        )

    if parsed.query or parsed.fragment:
        raise InvalidRepositoryError(
            "GitHub URLs must not contain query parameters or fragments."
        )

    hostname = (parsed.hostname or "").lower()
    if hostname not in {"github.com", "www.github.com"}:
        raise InvalidRepositoryError(
            f"Unsupported host {hostname!r}; expected github.com."
        )

    segments = [seg for seg in parsed.path.split("/") if seg]
    if len(segments) != 2:
        raise InvalidRepositoryError(
            f"GitHub URL must point to a repository (<owner>/<repo>): {url!r}"
        )

    owner, repo = segments
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not owner or not _GITHUB_OWNER_RE.match(owner):
        raise InvalidRepositoryError(f"Invalid GitHub owner name: {owner!r}")

    if not repo or repo in {".", ".."} or not _GITHUB_REPO_RE.match(repo):
        raise InvalidRepositoryError(f"Invalid GitHub repository name: {repo!r}")

    return f"https://github.com/{owner}/{repo}.git"


class RepositoryLoader:
    """Safely ingest repositories from local ZIP archives or public GitHub URLs."""

    def __init__(self, config: IngestionConfig | None = None) -> None:
        self.config = config or IngestionConfig()

    def load_from_zip(
        self,
        zip_path: str | Path,
        destination_dir: str | Path | None = None,
    ) -> LoadedRepository:
        """Safely extract a ZIP repository and return validated file metadata."""
        archive_path = Path(zip_path)
        if not archive_path.exists() or not archive_path.is_file():
            raise InvalidRepositoryError(
                f"ZIP file does not exist or is not a file: {archive_path}"
            )

        zip_size = archive_path.stat().st_size
        if zip_size > self.config.max_zip_size_bytes:
            raise LimitExceededError(
                f"ZIP size ({zip_size} bytes) exceeds limit "
                f"({self.config.max_zip_size_bytes} bytes)."
            )

        if not zipfile.is_zipfile(archive_path):
            raise InvalidRepositoryError(f"File is not a valid ZIP archive: {archive_path}")

        owns_dest = destination_dir is None
        dest_root = (
            Path(tempfile.mkdtemp(prefix="repolens_zip_"))
            if owns_dest
            else Path(destination_dir)
        )
        dest_root.mkdir(parents=True, exist_ok=True)
        resolved_root = dest_root.resolve()

        loaded_files: list[LoadedFile] = []
        skipped_files: list[str] = []
        total_extracted = 0
        entry_count = 0

        try:
            with zipfile.ZipFile(archive_path, "r") as zf:
                for info in zf.infolist():
                    entry_count += 1
                    if entry_count > self.config.max_file_count:
                        raise LimitExceededError(
                            f"Archive entry count exceeds limit "
                            f"({self.config.max_file_count})."
                        )

                    if _is_zip_symlink(info):
                        raise UnsafePathError(
                            f"Symbolic link entry rejected in archive: {info.filename!r}"
                        )

                    parts = _normalize_entry_parts(info.filename)
                    if not parts:
                        continue

                    if info.is_dir():
                        continue

                    rel_posix = "/".join(parts)

                    if is_ignored_path(rel_posix, self.config.ignored_dirs):
                        skipped_files.append(rel_posix)
                        continue

                    if not is_allowed_file(rel_posix, self.config):
                        skipped_files.append(rel_posix)
                        continue

                    if info.file_size > self.config.max_file_size_bytes:
                        raise LimitExceededError(
                            f"File {rel_posix!r} ({info.file_size} bytes) exceeds "
                            f"per-file limit ({self.config.max_file_size_bytes} bytes)."
                        )

                    if info.file_size >= self.config.min_size_for_ratio_check:
                        if info.compress_size == 0:
                            raise LimitExceededError(
                                f"Suspicious compression ratio for {rel_posix!r}."
                            )
                        ratio = info.file_size / info.compress_size
                        if ratio > self.config.max_compression_ratio:
                            raise LimitExceededError(
                                f"Compression ratio ({ratio:.1f}x) for {rel_posix!r} "
                                f"exceeds limit ({self.config.max_compression_ratio}x)."
                            )

                    target_path = (resolved_root.joinpath(*parts)).resolve()
                    if not target_path.is_relative_to(resolved_root):
                        raise UnsafePathError(
                            f"Archive entry escapes destination root: {info.filename!r}"
                        )

                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    file_bytes = self._extract_member_safely(
                        zf=zf,
                        info=info,
                        target_path=target_path,
                        already_extracted=total_extracted,
                    )
                    total_extracted += file_bytes

                    loaded_files.append(
                        LoadedFile(
                            relative_path=rel_posix,
                            absolute_path=target_path,
                            extension=target_path.suffix.lower(),
                            size_bytes=file_bytes,
                        )
                    )
        except zipfile.BadZipFile as exc:
            _safe_rmtree(resolved_root)
            raise InvalidRepositoryError(f"Corrupted ZIP archive: {exc}") from exc
        except Exception:
            _safe_rmtree(resolved_root)
            raise

        return LoadedRepository(
            source=str(archive_path),
            source_type="zip",
            root_path=resolved_root,
            files=loaded_files,
            skipped_files=skipped_files,
            total_size_bytes=total_extracted,
        )

    def _extract_member_safely(
        self,
        zf: zipfile.ZipFile,
        info: zipfile.ZipInfo,
        target_path: Path,
        already_extracted: int,
    ) -> int:
        """Stream a single ZIP member to disk while enforcing actual byte limits."""
        written = 0
        with zf.open(info, "r") as src, target_path.open("wb") as dst:
            while True:
                chunk = src.read(_CHUNK_SIZE)
                if not chunk:
                    break
                written += len(chunk)
                if written > self.config.max_file_size_bytes:
                    raise LimitExceededError(
                        f"Extracted size of {info.filename!r} exceeds per-file limit "
                        f"({self.config.max_file_size_bytes} bytes)."
                    )
                if already_extracted + written > self.config.max_extracted_size_bytes:
                    raise LimitExceededError(
                        f"Total extracted size exceeds limit "
                        f"({self.config.max_extracted_size_bytes} bytes)."
                    )
                dst.write(chunk)
        return written

    def load_from_github(
        self,
        repo_url: str,
        destination_dir: str | Path | None = None,
    ) -> LoadedRepository:
        """Shallow-clone a public GitHub repository and collect validated files."""
        normalized_url = validate_github_url(repo_url)

        dest_root = (
            Path(tempfile.mkdtemp(prefix="repolens_gh_"))
            if destination_dir is None
            else Path(destination_dir)
        )
        dest_root.mkdir(parents=True, exist_ok=True)
        resolved_root = dest_root.resolve()

        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"

        cmd = [
            "git",
            "-c",
            "core.symlinks=false",
            "clone",
            "--depth",
            "1",
            "--single-branch",
            "--no-recurse-submodules",
            "--",
            normalized_url,
            str(resolved_root),
        ]

        try:
            result = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                env=env,
                timeout=self.config.clone_timeout_seconds,
                shell=False,
            )
        except FileNotFoundError as exc:
            _safe_rmtree(resolved_root)
            raise InvalidRepositoryError("Git executable was not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            _safe_rmtree(resolved_root)
            raise InvalidRepositoryError(
                f"Cloning repository timed out after {self.config.clone_timeout_seconds}s."
            ) from exc

        if result.returncode != 0:
            _safe_rmtree(resolved_root)
            stderr = (result.stderr or result.stdout or "").strip()
            raise InvalidRepositoryError(
                f"Failed to clone GitHub repository {normalized_url}: {stderr}"
            )

        try:
            files, skipped, total_size = self._collect_directory_files(resolved_root)
        except Exception:
            _safe_rmtree(resolved_root)
            raise

        return LoadedRepository(
            source=normalized_url,
            source_type="github",
            root_path=resolved_root,
            files=files,
            skipped_files=skipped,
            total_size_bytes=total_size,
        )

    def _collect_directory_files(
        self, root: Path
    ) -> tuple[list[LoadedFile], list[str], int]:
        """Walk a local repository root and return validated files."""
        loaded_files: list[LoadedFile] = []
        skipped_files: list[str] = []
        total_size = 0
        seen_count = 0

        for current_root, dir_names, file_names in os.walk(root, followlinks=False):
            current_path = Path(current_root)
            # Prune ignored directories in place so os.walk skips their subtrees.
            dir_names[:] = [
                d
                for d in dir_names
                if d.lower() not in {ign.lower() for ign in self.config.ignored_dirs}
                and not (current_path / d).is_symlink()
            ]

            for file_name in file_names:
                file_path = current_path / file_name
                if file_path.is_symlink():
                    continue

                seen_count += 1
                if seen_count > self.config.max_file_count:
                    raise LimitExceededError(
                        f"Repository file count exceeds limit "
                        f"({self.config.max_file_count})."
                    )

                resolved_file = file_path.resolve()
                if not resolved_file.is_relative_to(root):
                    raise UnsafePathError(
                        f"File escapes repository root: {file_path}"
                    )

                rel_posix = resolved_file.relative_to(root).as_posix()

                if not is_allowed_file(rel_posix, self.config):
                    skipped_files.append(rel_posix)
                    continue

                file_size = resolved_file.stat().st_size
                if file_size > self.config.max_file_size_bytes:
                    skipped_files.append(rel_posix)
                    continue

                if total_size + file_size > self.config.max_extracted_size_bytes:
                    raise LimitExceededError(
                        f"Total repository size exceeds limit "
                        f"({self.config.max_extracted_size_bytes} bytes)."
                    )

                total_size += file_size
                loaded_files.append(
                    LoadedFile(
                        relative_path=rel_posix,
                        absolute_path=resolved_file,
                        extension=resolved_file.suffix.lower(),
                        size_bytes=file_size,
                    )
                )

        return loaded_files, skipped_files, total_size
