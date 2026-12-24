# RepoLens AI

**Your codebase, understood.**

An AI-powered codebase intelligence platform that combines advanced Retrieval-Augmented Generation (RAG), static code analysis, dependency graphs, and bounded tool-using AI agents to help developers explore, understand, and ask questions about software repositories with source-grounded citations.

<p align="left">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white" />
  <img alt="React 18" src="https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=09090B" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-Strict-3178C6?logo=typescript&logoColor=white" />
  <img alt="Qdrant" src="https://img.shields.io/badge/Qdrant-1.13.4-DC244C" />
  <img alt="MySQL 8.0" src="https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white" />
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-Agentic_RAG-1C3C3C" />
  <img alt="Docker" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" />
  <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-34D399" />
</p>

---

## Project Overview

Large software repositories are slow to onboard into and hard to reason about using manual grep searches or ungrounded chat tools. **RepoLens AI** ingests public GitHub repositories or ZIP archives safely, parses code statically without executing it, indexes both semantic vectors and keyword tokens, maps symbol dependencies into a navigable graph, and answers developer questions strictly from retrieved repository evidence with clickable line-level citations.

## Problem Statement

- General-purpose LLM chats hallucinate file names, APIs, and line numbers when given incomplete code context.
- Pure vector similarity search often misses exact identifiers (`Command.invoke`, `TimestampSigner.unsign`) or broad architecture questions.
- Developers need a unified workspace where source browsing, dependency exploration, and grounded AI answers live side by side.

## Project Objectives

1. Ingest repositories safely without ever executing untrusted source code or tests.
2. Provide multiple measurable retrieval modes (`semantic`, `hybrid`, `advanced`, `graph_enhanced`, and `agentic`) with reproducible benchmarks.
3. Ground every answer in verified source snippets with interactive file and line citations.
4. Persist repository metadata, indexing jobs, dependency graphs, chat sessions, and agent traces in MySQL.
5. Deliver a focused, developer-first Obsidian dark UI inspired by Linear, Cursor, and GitHub.

## Key Features

- **Safe Repository Ingestion:** Public GitHub HTTPS shallow clones and validated ZIP uploads with Zip Slip traversal, symlink, null-byte, size, and sensitive-file protections.
- **AST-Aware Parsing & Chunking:** Python AST extraction for modules, classes, functions, methods, and exact line ranges, plus configurable line-based fallback chunking for other languages.
- **Hybrid & Advanced Retrieval:** Qdrant dense embeddings (`all-MiniLM-L6-v2`, 384-dim) combined with code-aware BM25 (`snake_case`, `camelCase`, `PascalCase`, dotted symbols), Reciprocal Rank Fusion (`k=60`), optional Groq query rewriting, repository overview retrieval, CrossEncoder reranking, and token-budgeted context optimization.
- **Code Intelligence & Dependency Graph:** Static Python AST (+ partial JS/TS regex) symbol extraction, import/call/inheritance resolution, circular dependency detection, NetworkX traversal, read-only potential impact analysis, and interactive React Flow graph visualization.
- **Bounded Agentic RAG (LangGraph):** Read-only `StateGraph` agent with 9 allowlisted Pydantic-validated tools, trusted `repository_id` binding, loop detection, hard execution limits, and MySQL trace persistence.
- **IDE-Style Workspace:** Resizable file explorer, lazy-loaded read-only Monaco Editor with line highlighting, clickable `[C1]` / `【C1】` citation navigation, MySQL-persisted chat sessions, indexing activity log, command palette (`Ctrl+K`), and dark/light theme toggle.

---

## Application Screenshots

### 1. Repositories Management Dashboard

<p align="center">
  <img src="./Screenshots/img1.png" alt="RepoLens AI Repositories Management Dashboard showing indexed click-demo and itsdangerous-demo repositories" width="100%" />
</p>

Compact repository management view with live backend status, total indexed file and chunk counts, search and status filters, one-click workspace launch, and GitHub/ZIP repository import.

### 2. Interactive Dependency & Symbol Graph

<p align="center">
  <img src="./Screenshots/img2.png" alt="RepoLens AI Workspace Graph view displaying interactive React Flow dependency graph for click-demo" width="100%" />
</p>

IDE workspace switched to the **Graph** view for `click-demo` (2,168 symbols and 3,862 edges rendered via `@xyflow/react`), with node search, relationship filtering, subgraph limit controls, and the AI assistant configured with `Semantic`, `Hybrid`, `Advanced`, and `Agentic` retrieval modes plus a `Graph` toggle.

### 3. Code Intelligence Workspace & Source-Grounded Citations

<p align="center">
  <img src="./Screenshots/img3.png" alt="RepoLens AI Workspace Code view with Monaco Editor highlighting cited lines and Assistant displaying source chips" width="100%" />
</p>

Three-panel code intelligence workspace pairing the file explorer, read-only Monaco Editor with active citation `[C3]` highlighting `docs/commands.md` lines 196–275, and the grounded AI Assistant displaying clickable source chips (`C1`, `C2`, `C3`), retrieval similarity scores, model name, response latency, and collapsible retrieval details.

### 4. Persisted Chat Sessions

<p align="center">
  <img src="./Screenshots/img4.png" alt="RepoLens AI Sessions page showing persisted MySQL conversation history across repositories" width="100%" />
</p>

MySQL-backed conversation history across repositories with search and repository filtering, message counts, citation counts, average response latency, relative timestamps, and direct navigation back into any saved thread.

---

## System Architecture

### Overall System Architecture

```mermaid
flowchart LR
    User["Developer Browser"] --> UI["React + TypeScript UI\n(Vite / Monaco / React Flow)"]
    UI -->|"REST JSON / Same-Origin Proxy"| API["FastAPI Backend\n(Uvicorn)"]
    API --> MySQL[("MySQL 8.0\nRepos, Jobs, Graph,\nSessions, Agent Runs")]
    API --> Snapshots[("Local Source Snapshots\ndata/snapshots/")]
    API --> RAG["RAG & Agent Engine\n(LangGraph + BM25 + RRF + Reranker)"]
    RAG --> Qdrant[("Qdrant Vector DB\n384-dim Cosine")]
    RAG --> CI["Code Intelligence\n(Python AST + NetworkX)"]
    RAG --> Groq["Groq LLM API\n(openai/gpt-oss-120b)"]
```

### Repository Indexing Pipeline

```mermaid
flowchart LR
    Input["GitHub URL or ZIP"] --> Load["Safe Ingestion\n& Sensitive File Filter"]
    Load --> Snap["Store Snapshot\n(data/snapshots/)"]
    Load --> Parse["Code Parsing\n(Python AST / Fallback)"]
    Parse --> Chunk["Code-Aware Chunking\n& Metadata"]
    Chunk --> Embed["Embeddings\n(all-MiniLM-L6-v2, 384d)"]
    Embed --> Qdrant[("Qdrant Indexing\nDeterministic IDs")]
    Snap --> CI["Symbol Extraction &\nDependency Resolution"]
    CI --> MySQL[("MySQL Graph Tables")]
```

### Advanced RAG Pipeline

```mermaid
flowchart LR
    Q["User Question"] --> Rewrite["Optional Query Rewriting\n& Overview Detection"]
    Rewrite --> Dense["Dense Search\n(Qdrant)"]
    Rewrite --> BM25["Code-Aware BM25\nKeyword Search"]
    Dense --> RRF["Reciprocal Rank Fusion\n(k = 60)"]
    BM25 --> RRF
    RRF --> Rerank["CrossEncoder Reranking\n(CPU, Fallback to RRF)"]
    Rerank --> Opt["Context Optimization\n& Token Budget"]
    Opt --> LLM["Groq LLM\n(Untrusted Context Rules)"]
    LLM --> Cite["Citation Validation\n([C1] / 【C1】)"]
```

### Agentic RAG Workflow (LangGraph)

```mermaid
flowchart TD
    Q["User Question"] --> Classify["Analyze & Classify Task\n(Deterministic Router)"]
    Classify --> Plan["Build Bounded Tool Plan\n(9 Allowlisted Read-Only Tools)"]
    Plan --> Exec["Execute Tool\n(Trusted repository_id)"]
    Exec --> Check{"Evidence Sufficient\nor Limit Reached?"}
    Check -->|"More tools & within limits"| Exec
    Check -->|"Sufficient / Max Iter /\nMax Calls / Timeout / Loop"| Gen["Optimize Context &\nGenerate Grounded Answer"]
    Gen --> Val["Validate Citations &\nPersist Run Metadata"]
```

---

## RAG Retrieval Modes

| Mode | Pipeline | Best For |
| :--- | :--- | :--- |
| `semantic` | Dense cosine similarity in Qdrant (`all-MiniLM-L6-v2`) | Fast conceptual baseline |
| `hybrid` | Dense + code-aware BM25 fused via RRF (`k=60`) | Exact symbols + low latency |
| `advanced` | Hybrid + optional rewriting + overview retrieval + CrossEncoder reranking + context optimization | Highest retrieval accuracy |
| `graph_enhanced` | `advanced` + selective 1-hop graph neighbor expansion | Cross-file, call, and dependency questions |
| `agentic` | Bounded LangGraph `StateGraph` executing allowlisted read-only tools + context optimization | Multi-step, architecture, and impact questions |

---

## Code Intelligence & Dependency Analysis

- **Python (full AST):** modules, classes, functions, async functions, methods, constructors, decorators, inheritance (`INHERITS`), relative and aliased imports (`IMPORTS`), `DEFINES`/`CONTAINS`, `__all__` exports (`EXPORTS`), and direct/qualified calls (`CALLS`).
- **JavaScript / TypeScript (partial regex):** modules, classes, functions, and imports tagged as `inferred`.
- **NetworkX Traversal:** bounded LRU-cached graphs (`max_cached=6`), cycle detection, architecture summaries, and read-only potential impact analysis.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python 3.12, FastAPI, Uvicorn, Pydantic |
| **Database & Migrations** | MySQL 8.0, SQLAlchemy 2.0, PyMySQL, Alembic |
| **Vector Search & Embeddings** | Qdrant (`v1.13.4` / `qdrant-client==1.13.3`), Sentence Transformers (`all-MiniLM-L6-v2`), PyTorch (CPU) |
| **Hybrid Retrieval & Reranking** | `rank-bm25`, Reciprocal Rank Fusion (RRF), CrossEncoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`) |
| **LLM & Agent Orchestration** | Groq Python SDK (`openai/gpt-oss-120b`), LangGraph (`StateGraph`) |
| **Code Intelligence** | Python `ast`, regex JS/TS extractor, NetworkX |
| **Frontend** | React 18, TypeScript (strict), Vite, Tailwind CSS, Radix UI, React Router, TanStack Query, Axios |
| **Code & Graph Visualization** | Monaco Editor (lazy-loaded, read-only), `@xyflow/react` (React Flow), `cmdk`, Lucide React, React Markdown |
| **Testing & DevOps** | Pytest, Vitest, React Testing Library, ESLint, Docker, Docker Compose, Nginx, GitHub Actions |

---

## Project Directory Structure

```text
repolens-ai/
├── backend/
│   ├── alembic/                  # Database migrations (0001..0003)
│   ├── app/
│   │   ├── agent/                # LangGraph state, 9 read-only tools, graph, persistence
│   │   ├── code_intelligence/    # Static analyzer, NetworkX builder, service
│   │   ├── routes/               # Health, repos, jobs, chat, graph, agent APIs
│   │   ├── config.py             # Environment-backed settings
│   │   ├── main.py               # FastAPI app & CORS configuration
│   │   ├── models.py             # SQLAlchemy ORM models
│   │   └── schemas.py            # Pydantic request/response schemas
│   └── Dockerfile                # Multi-stage CPU-only backend image
├── rag_engine/
│   ├── ingestion/                # Safe ZIP & GitHub repository loader
│   ├── parsers/                  # Language detector & Python AST parser
│   ├── chunking/                 # Code-aware & fallback line chunker
│   ├── embeddings/               # Lazy CPU Sentence Transformers service
│   ├── retrieval/                # Qdrant store, BM25, hybrid RRF, reranker, optimizer
│   ├── generation/               # Groq client, query rewriter, RAG pipeline
│   └── evaluation/               # 42-question dataset, benchmark harness, saved JSON results
├── frontend/
│   ├── src/
│   │   ├── components/           # Shell, explorer, Monaco viewer, graph, assistant
│   │   ├── hooks/                # TanStack Query API hooks & preferences
│   │   ├── lib/                  # Axios client, citation parser, utils
│   │   ├── pages/                # Repositories, Workspace, Sessions, Activity, Settings
│   │   └── types/                # Strict TypeScript API schemas
│   ├── Dockerfile                # Multi-stage Node -> Nginx SPA image
│   └── nginx.conf                # SPA fallback & /api/ reverse proxy
├── docs/                         # Deployment, evaluation, and security guides
├── Screenshots/                  # Verified application screenshots (img1..img4.png)
├── tests/                        # Trusted unit, integration, and security tests
├── docker-compose.yml            # Local dev Qdrant service
├── docker-compose.full.yml       # Full 4-service self-hosted Docker Compose stack
├── pytest.ini                    # Restricts discovery to trusted tests/ only
├── requirements.txt
└── .env.example
```

---

## Installation & Setup (Local Windows CMD)

### 1. Clone and configure environment

```bat
git clone https://github.com/rokith-dev/repolens-ai.git
cd repolens-ai
copy .env.example .env
```

Edit `.env` with your local `MYSQL_*` credentials and `GROQ_API_KEY`. Never commit `.env`.

### 2. Create Python virtual environment and install dependencies

```bat
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Start Qdrant and apply MySQL migrations

```bat
docker compose up -d
cd backend
..\.venv\Scripts\alembic.exe upgrade head
cd ..
```

### 4. Start the FastAPI backend

```bat
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 5. Start the React frontend (new terminal)

```bat
cd frontend
copy .env.example .env
npm install
npm run dev
```

- Frontend: `http://127.0.0.1:5173`
- Backend API: `http://127.0.0.1:8000`
- Swagger UI: `http://127.0.0.1:8000/docs`

---

## Docker Compose Setup (Full Stack)

To run MySQL, Qdrant, FastAPI backend, and Nginx-proxied React frontend together in isolated containers without conflicting with local MySQL or Qdrant:

```bat
docker compose -f docker-compose.full.yml up --build -d
```

- Frontend (Nginx SPA + `/api/` reverse proxy): `http://127.0.0.1:8080`
- Detailed backup, recovery, and self-hosting notes: [docs/deployment.md](./docs/deployment.md).

---

## API Documentation

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service, MySQL, and Qdrant connectivity |
| `POST` | `/repositories/github` | Clone and index a public GitHub HTTPS repo |
| `POST` | `/repositories/upload` | Safely extract and index a ZIP repository |
| `GET` | `/repositories` | List indexed repositories |
| `GET` | `/repositories/{id}/files` | List repository file paths |
| `GET` | `/repositories/{id}/files/content` | Read validated snapshot file content |
| `DELETE` | `/repositories/{id}` | Delete repository from MySQL and Qdrant |
| `POST` | `/chat` | Run grounded Q&A (`semantic`, `hybrid`, `advanced`, `agentic`) |
| `GET` | `/chat/history` | Retrieve persisted chat messages and citations |
| `GET` | `/repositories/{id}/graph` | Fetch dependency/symbol subgraph |
| `GET` | `/repositories/{id}/symbols` | Search extracted code symbols |
| `GET` | `/repositories/{id}/impact/{symbol_id}` | Static potential impact analysis |
| `GET` | `/agent/runs/{run_id}` | Inspect persisted agent run metadata |
| `GET` | `/agent/runs/{run_id}/steps` | Inspect persisted agent tool steps |
| `GET` | `/repositories/{id}/agent/runs` | List agent runs for a repository |

---

## Evaluation & Benchmark Results

All metrics below are measured directly against live local Qdrant and MySQL using `pallets/itsdangerous` and `pallets/click`. Full phase-by-phase breakdown: [docs/evaluation.md](./docs/evaluation.md).

### 42-Question 5-Mode Benchmark (`k=5`, CPU)

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Insuff. Acc | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` | `0.7130` | **`0.4611`** | `0.6593` | `0.8056` | `0.3333` | `148.2 ms` |
| `hybrid` | `0.7269` | `0.4333` | `0.6676` | `0.8333` | `0.3333` | **`78.3 ms`** |
| `advanced` | **`0.7361`** | `0.4389` | **`0.7648`** | **`0.8611`** | `0.3333` | `3689.4 ms` |
| `graph_enhanced` | **`0.7361`** | `0.4389` | **`0.7648`** | **`0.8611`** | `0.3333` | `6686.7 ms` |
| `agentic` (tool-plan retrieval only) | `0.6250` | `0.3111` | `0.5287` | `0.7500` | `0.3333` | `15777.8 ms` |

*Notes:* Phase 9's 22-question run with `cross-encoder/ms-marco-MiniLM-L-6-v2` achieved **`0.8426` Recall@5, `0.8167` MRR, and `0.9444` Hit@5** at `289.59 ms` warm CPU latency. The Phase 11 run used `BAAI/bge-reranker-base` from `.env`, explaining higher CPU latency (`183.7 s` cold start). Unreranked `agentic` tool-plan retrieval placed `find_symbol` signature entries ahead of `search_code` chunks inside `[:5]`. LLM faithfulness and RAGAS scores were **not evaluated** in batch runs.

---

## Testing

```bat
REM Backend (strictly restricted to trusted tests/)
.\.venv\Scripts\python.exe -m pytest -v

REM Frontend
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

Latest verified results: **102 backend tests + 43 subtests passed** (`40.42s`, zero snapshot tests collected), **7/7 frontend Vitest tests passed**, `tsc --noEmit` passed, ESLint passed, and production `vite build` succeeded.

---

## Security Considerations

See [docs/security.md](./docs/security.md) for the full review. Key guarantees:

- Imported repositories are treated strictly as **untrusted data** and are never executed or imported.
- ZIP extraction blocks Zip Slip traversal, symlinks, null bytes, and oversized archives.
- `pytest.ini` restricts discovery to `tests/` so imported snapshot tests are never collected.
- Agent execution enforces a fixed 9-tool allowlist, Pydantic argument validation, trusted `repository_id` binding, and hard iteration/tool-call/time limits.

## Known Limitations

- **No authentication / multi-user RBAC:** Intended for local or trusted private-network use only.
- **No token streaming:** Chat uses real request-response JSON.
- **Partial JS/TS static analysis:** Python uses full AST; JS/TS uses regex; other languages use fallback line chunking.
- **CPU reranking latency:** Large CrossEncoder models (`BAAI/bge-reranker-base`) are significantly slower on CPU than `ms-marco-MiniLM-L-6-v2`.

## Future Enhancements

- User authentication and multi-tenant repository access control.
- Reranking merged `agentic` evidence pools and tuning insufficient-context thresholds.
- Tree-sitter AST support for TypeScript, JavaScript, Go, and Java.
- Optional SSE streaming for live agent step progress and answer generation.

---

## Author

**Rokith**  
GitHub: [https://github.com/rokith-dev](https://github.com/rokith-dev)

## License

This project is licensed under the [MIT License](./LICENSE).
