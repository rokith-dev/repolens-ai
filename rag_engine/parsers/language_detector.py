"""Programming language detection based on file extensions and filenames."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".scala": "scala",
    ".r": "r",
    ".sql": "sql",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".less": "less",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".conf": "config",
    ".xml": "xml",
    ".md": "markdown",
    ".mdx": "markdown",
    ".rst": "restructuredtext",
    ".txt": "text",
    ".csv": "csv",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".proto": "protobuf",
    ".dockerfile": "dockerfile",
}

FILENAME_LANGUAGE_MAP: dict[str, str] = {
    "dockerfile": "dockerfile",
    "makefile": "makefile",
    "cmakelists.txt": "cmake",
    "gemfile": "ruby",
    "rakefile": "ruby",
    "pipfile": "toml",
    "procfile": "text",
}


def detect_language(file_path: str | Path) -> str:
    """Detect the programming language for a file path from its extension or name.

    Returns a lowercase canonical language identifier, or ``"unknown"`` when
    the extension/filename is not recognized.
    """
    normalized = str(file_path).replace("\\", "/")
    pure = PurePosixPath(normalized)
    lower_name = pure.name.lower()

    if lower_name in FILENAME_LANGUAGE_MAP:
        return FILENAME_LANGUAGE_MAP[lower_name]

    suffix = pure.suffix.lower()
    return EXTENSION_LANGUAGE_MAP.get(suffix, "unknown")
