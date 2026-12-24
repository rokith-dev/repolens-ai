"""Command-line entry point for RepoLens AI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .core import RepositoryIndex
from .server import serve


def main() -> None:
    parser = argparse.ArgumentParser(description="Index and ask questions about a code repository.")
    parser.add_argument("--repository", type=Path, default=Path.cwd(), help="Repository directory (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("index", help="Index repository source files")
    search = commands.add_parser("search", help="Search indexed code")
    search.add_argument("query")
    ask = commands.add_parser("ask", help="Ask a question about indexed code")
    ask.add_argument("question")
    server = commands.add_parser("serve", help="Start the local web interface")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    index = RepositoryIndex(args.repository)

    if args.command == "index":
        print(f"Indexed {index.index()} code chunks.")
    elif args.command == "search":
        print(json.dumps([chunk.__dict__ | {"citation": chunk.citation} for chunk in index.search(args.query)], indent=2))
    elif args.command == "ask":
        print(json.dumps(index.answer(args.question), indent=2))
    elif args.command == "serve":
        serve(index, args.host, args.port)


if __name__ == "__main__":
    main()
