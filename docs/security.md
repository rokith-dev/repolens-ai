# Security Architecture & Review

RepoLens AI treats every imported repository as **untrusted data**.

## Protections Implemented

1. **ZIP Ingestion (`rag_engine/ingestion/repository_loader.py`):** Zip Slip path-traversal blocking, symlink entry rejection, null-byte filename rejection, file-count and file-size limits, ignored build/VCS directories.
2. **GitHub Cloning:** HTTPS public GitHub URL validation, shallow clone, timeout handling, destination cleanup on failure.
3. **Zero Code Execution:** Imported repositories are parsed statically using Python `ast` and regex (for JS/TS). Imported code and tests are never executed or imported.
4. **Pytest Isolation (`pytest.ini`):** `testpaths = tests` and extensive `norecursedirs` guarantee `data/snapshots/` tests are never collected.
5. **Source File API (`backend/app/services.py`):** Strict path normalization, symlink escape rejection, sensitive-file filtering, binary detection, and size limits.
6. **Prompt Injection Resistance & Citations (`rag_engine/generation/rag_pipeline.py`):** Repository context is delimited as untrusted data; generated citation tags (`[C1]` / `【C1】`) are validated against retrieved metadata.
7. **Bounded Agentic Execution (`backend/app/agent/`):** Fixed 9-tool allowlist, Pydantic argument validation, trusted `repository_id` binding (cannot be overridden by the LLM), loop detection, iteration/tool-call/time limits.
8. **Secret Hygiene:** `.env` ignored by Git and Docker build context; API keys redacted in errors; MySQL passwords safely escaped via SQLAlchemy `URL.create()`.

## Known Security Limitations

- No user authentication, RBAC, or rate limiting yet — intended for `localhost` or trusted private networks only.
- Static analysis cannot guarantee detection of every dynamic runtime call or obfuscated secret pattern.
