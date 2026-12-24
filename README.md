# RepoLens AI

**AI-Powered Codebase Intelligence Using Advanced RAG**

RepoLens AI is an AI-powered platform designed to ingest, parse, index, and answer deep technical questions about software repositories using an Advanced Retrieval-Augmented Generation (RAG) pipeline. It focuses on code-aware chunking, hybrid retrieval, grounded citations, and systematic evaluation—engineered to run smoothly on Windows with Python 3.12 and a 16 GB RAM laptop.

> **Project Status:** Phase 10 — Code Intelligence & Graph-Enhanced RAG complete (Python AST symbol extraction, dependency & call graphs, NetworkX traversal, MySQL persistence, interactive `@xyflow/react` graph view, architecture summary, impact analysis, and selective graph-enhanced RAG).

---

## Objectives

- **Repository Ingestion:** Safely load local or uploaded repositories while respecting ignore rules and file size limits.
- **Code-Aware Parsing & Chunking:** Parse source code structurally (e.g., functions, classes, modules, imports) rather than relying solely on naive text splitting.
- **Hybrid Retrieval:** Combine dense semantic vector search with sparse keyword retrieval (e.g., BM25) and optional reranking for accurate code recall.
- **Grounded Generation:** Produce concise, accurate answers backed by verifiable file paths, line ranges, and code references to minimize hallucinations.
- **Evaluation-Driven Quality:** Measure retrieval relevance and answer faithfulness using reproducible evaluation workflows.
- **Resource Efficiency:** Operate reliably on developer laptops (16 GB RAM, CPU-first defaults) without requiring dedicated GPUs.

---

## Planned Technology Stack

| Layer | Planned Technologies |
| :--- | :--- |
| **Runtime** | Python 3.12 (Windows-compatible) |
| **Backend API** | FastAPI, Uvicorn, Pydantic |
| **RAG & NLP** | Code-aware parsers (AST / Tree-sitter), sentence/code embeddings, BM25 + vector hybrid search, optional reranker |
| **Vector Store** | Local persistent vector database (e.g., ChromaDB / FAISS) |
| **LLM Integration** | Pluggable providers (OpenAI, Anthropic, Gemini, or local Ollama) |
| **Frontend** | Node.js / React or Next.js *(to be scaffolded in a later phase)* |
| **Testing & Quality** | pytest, linting/formatting tools |

---

## Planned Architecture

```mermaid
flowchart LR
    U["Developer / User"] --> FE["Frontend UI"]
    FE --> API["Backend API (FastAPI)"]
    API --> ING["Ingestion"]
    ING --> PARSE["Code Parsers"]
    PARSE --> CHUNK["Code-Aware Chunking"]
    CHUNK --> EMB["Embeddings"]
    EMB --> VS["Local Vector Store"]
    EMB --> KW["Keyword Index (BM25)"]
    API --> RET["Hybrid Retrieval & Reranking"]
    VS --> RET
    KW --> RET
    RET --> GEN["Grounded LLM Generation"]
    GEN --> API
    EVAL["Evaluation Pipeline"] -.-> RET
    EVAL -.-> GEN
```

---

## Repository Structure

```text
repolens-ai/
├── backend/                  # API server and application endpoints (planned)
├── docs/                     # Architecture and technical documentation (planned)
├── frontend/                 # Web user interface (planned)
├── rag_engine/               # Core Advanced RAG pipeline modules
│   ├── chunking/             # Code-aware and structural chunking strategies
│   ├── embeddings/           # Embedding generation and caching
│   ├── evaluation/           # Retrieval and generation evaluation metrics
│   ├── generation/           # Prompting, LLM adapters, and cited responses
│   ├── ingestion/            # Repository loading, filtering, and preprocessing
│   ├── parsers/              # Language-specific source code parsers
│   └── retrieval/            # Dense, sparse, hybrid retrieval, and reranking
├── tests/                    # Automated unit and integration tests (planned)
├── .env.example              # Environment variable template (no real secrets)
├── .gitignore                # Git ignore rules for Python, Node, secrets, and data
├── LICENSE                   # MIT License
└── README.md                 # Project documentation
```

---

## Setup Instructions (Windows / PowerShell)

### Prerequisites

- **OS:** Windows 10/11 (PowerShell 5.1 or newer)
- **Python:** 3.12.x (`python --version`)
- **Git:** Installed and available on `PATH`
- **Node.js:** LTS *(only required once the frontend phase begins)*
- **Hardware:** 16 GB RAM recommended for local indexing and CPU-friendly embedding models

### 1. Clone the Repository

```powershell
git clone https://github.com/rokith-dev/repolens-ai.git
cd repolens-ai
```

### 2. Create and Activate a Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Configure Environment Variables

Copy the template file and update values locally as needed:

```powershell
Copy-Item .env.example .env
```

> **Security Note:** Never commit `.env` or any real API keys. The `.gitignore` file excludes `.env`, virtual environments, uploaded repositories, and generated data by default.

### 4. Install Dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 5. Start Qdrant Vector Database (Docker)

```powershell
docker compose up -d
```

Qdrant exposes REST on `http://127.0.0.1:6333` and gRPC on `127.0.0.1:6334` (bound to localhost only) with persistent storage in the `repolens_qdrant_storage` Docker named volume.

### 6. Run Tests

Unit tests (mocked model, Qdrant client, and Groq client — fast):

```powershell
.\.venv\Scripts\python.exe -m pytest tests -m "not smoke and not integration and not e2e" -v
```

Real-model smoke test (downloads and runs `all-MiniLM-L6-v2` on CPU, ~90 MB):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_embedding_smoke.py -m smoke -v
```

Qdrant integration test (requires Docker Qdrant running on `127.0.0.1:6333`):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_qdrant_integration.py -m integration -v
```

End-to-end RAG + Groq test (requires Docker Qdrant and `GROQ_API_KEY` in `.env`):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_rag_e2e.py -m e2e -v
```

### CLI Demonstration (Phase 6 — Windows PowerShell)

1. Index a local ZIP repository:

```powershell
.\.venv\Scripts\python.exe cli.py index --repo-id demo-repo --zip .\path\to\repository.zip
```

2. Or index a public GitHub repository:

```powershell
.\.venv\Scripts\python.exe cli.py index --repo-id demo-repo --github https://github.com/owner/repo
```

3. Ask a question about the indexed repository:

```powershell
.\.venv\Scripts\python.exe cli.py ask --repo-id demo-repo --question "How does authentication work?" --top-k 5 --threshold 0.25
```

4. Optional filters (`--language`, `--file-path`, `--model`):

```powershell
.\.venv\Scripts\python.exe cli.py ask --repo-id demo-repo --question "Explain the main entry point" --language python --model openai/gpt-oss-120b
```

### 7. Run MySQL Migrations & Start FastAPI Backend (Phase 7)

Run Alembic migrations against your local `repolens_db` database:

```powershell
Push-Location backend
..\.venv\Scripts\alembic.exe upgrade head
Pop-Location
```

Start the FastAPI backend (bound to localhost):

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open interactive API documentation:
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/health`

### 8. Start the RepoLens Frontend (Phase 8 — Windows CMD)

```bat
cd frontend
copy .env.example .env
npm install
npm run dev
```

Frontend & Backend URLs:
- Frontend UI: `http://127.0.0.1:5173`
- Backend API: `http://127.0.0.1:8000`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/health`

Frontend checks & production build:

```bat
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

#### Frontend Architecture & Features
- **Stack:** React 18, TypeScript (strict), Vite, Tailwind CSS, Radix UI primitives, React Router, TanStack Query, Axios, Monaco Editor (lazy-loaded), React Resizable Panels, React Markdown, Lucide React, `cmdk`, Vitest & React Testing Library.
- **Design System:** Original Obsidian dark theme (`#09090B` / `#101012` / `#141416`, emerald `#34D399` accent, Geist + JetBrains Mono) with persisted Light theme toggle.
- **Pages:** Repositories (compact table + live polling), IDE Workspace (Explorer / Read-only Monaco Viewer / Grounded AI Assistant), Sessions (MySQL-backed chat history), Activity (`GET /jobs` real indexing jobs), and Settings.
- **Interactive Citations:** Clickable `[C1]` / `【C1】` tags open the file in Monaco, scroll to the cited line range, and highlight referenced lines.
- **Source File API:** Read-only `GET /repositories/{id}/files/content?path=...` serves validated snapshot files (`data/snapshots/<repo_id>/`) with traversal, symlink, sensitive-file, binary, and size guards. If a snapshot is unavailable (e.g., older repositories indexed before snapshot retention), the viewer displays the citation snippet and notes full source unavailability.
- **Known Limitations:** No authentication/billing/public deployment yet; no token streaming (uses real backend JSON responses); broad-question retrieval improvements belong to Phase 9.

### 9. Advanced RAG Architecture & Benchmarks (Phase 9)

RepoLens AI supports three configurable retrieval modes (`RETRIEVAL_MODE` in `.env` or per-request in the UI/API):

- **`semantic`:** Dense cosine similarity search via Qdrant (`all-MiniLM-L6-v2`, 384-dim). Fast baseline for conceptual questions.
- **`hybrid`:** Combines dense Qdrant retrieval with **code-aware BM25 keyword search** (`snake_case`, `camelCase`, `PascalCase`, dotted identifiers like `Command.invoke`, file paths, and stopword filtering) using **Reciprocal Rank Fusion (RRF)**:
  $$\text{RRF score}(d) = \sum_{r \in \{\text{dense}, \text{bm25}\}} \frac{1}{k + \text{rank}_r(d)} \quad (k = 60)$$
  Raw cosine similarity and BM25 scores are never added directly because they live on different scales.
- **`advanced`:** Adds optional Groq **query rewriting** (strict JSON validation, bypassed for exact symbol lookups), **repository overview retrieval** (prioritizes README, config, and diverse core modules), **CrossEncoder reranking** (`cross-encoder/ms-marco-MiniLM-L-6-v2`, lazy-loaded on CPU with `max_candidates=12`, `max_length=256`, graceful fallback to RRF), and **context optimization** (overlap suppression, diversity, token budget, and citation assignment *after* final selection).

#### Actual Benchmark Results (22 verified questions across `itsdangerous` & `click`, `k=5`, warm CPU)

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Insuff. Acc | Avg Latency | P95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` (baseline) | `0.7685` | **`0.5333`** | `0.6639` | `0.8333` (15/18) | `0.5000` | **`21.89 ms`** | **`32.55 ms`** |
| `hybrid` (BM25 + RRF) | `0.6574` | `0.4222` | `0.5991` | `0.7222` (13/18) | `0.5000` | `26.91 ms` | `44.31 ms` |
| `advanced` (RRF + CrossEncoder + Overview) | **`0.8426`** | `0.4333` | **`0.8167`** | **`0.9444`** (17/18) | `0.5000` | `289.59 ms` | `378.50 ms` |

*Notes:* Measured warm-request latencies exclude one-time cold-start model loading. Results are stored in `rag_engine/evaluation/results_baseline.json` and `rag_engine/evaluation/results_phase9.json`. Unreranked `hybrid` regressed slightly on Recall@5 because lexical hits in large repos can outrank semantic matches until CrossEncoder reranking promotes the most relevant chunks. `advanced` delivers a **+15.3 point MRR**, **+7.4 point Recall@5**, and **+11.1 point Hit Rate@5** gain over baseline semantic retrieval at ~290 ms warm CPU latency.

### 10. Code Intelligence & Graph-Enhanced RAG (Phase 10)

RepoLens AI statically analyzes repository snapshots (**never executing imported code**) and stores symbols and relationships in MySQL (`graph_indexes`, `code_symbols`, `code_relationships` via Alembic migration `0002_code_intelligence`):

- **Supported Languages:**
  - **Python (full AST):** modules, classes, functions, async functions, methods, constructors (`__init__`), decorators, bases/`INHERITS`, relative & aliased `IMPORTS`, `DEFINES`/`CONTAINS`, `__all__` `EXPORTS`, and direct/qualified `CALLS`.
  - **JavaScript / TypeScript (partial regex):** modules, classes, functions, and imports (tagged `resolution_status='inferred'`).
  - **Other languages:** not yet AST-analyzed (remain searchable via chunking/BM25/embeddings).
- **NetworkX Graph Traversal:** Thread-safe bounded LRU cache (`max_cached=6`) supporting degree-ranked subgraphs, circular dependency detection, repository architecture summaries, and read-only potential impact analysis.
- **Graph-Enhanced RAG:** Selectively expands 1-hop graph neighbors for architecture, dependency, call, inheritance, and impact questions, retrieves matching source chunks, reranks, enforces the token budget, and exposes graph diagnostics in the API response and UI Retrieval Details panel.
- **Interactive Graph UI:** Open any repository workspace and switch the center pane from **Code** to **Graph** (`@xyflow/react`) to zoom, pan, filter relationships, toggle external packages, inspect selected node signatures, and jump directly to source lines in Monaco.

#### Graph-Enhanced Evaluation on `click-demo-17579c85` (`k=5`, 2,168 symbols, 3,862 edges)

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Avg Latency | P95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` | `0.7222` | **`0.4000`** | `0.5500` | `0.7778` (7/9) | **`21.34 ms`** | **`27.60 ms`** |
| `hybrid` | `0.5000` | `0.3556` | `0.4667` | `0.5556` (5/9) | `25.28 ms` | `32.88 ms` |
| `advanced` | **`0.7593`** | `0.3778` | **`0.6889`** | **`0.8889`** (8/9) | `568.06 ms` | `925.10 ms` |
| `graph_enhanced` | **`0.7593`** | `0.3778` | **`0.6889`** | **`0.8889`** (8/9) | `563.85 ms` | `748.36 ms` |

*Stored in `rag_engine/evaluation/results_phase10.json`. `graph_enhanced` matched `advanced` with no latency regression; boosting graph-neighbor candidates inside the CrossEncoder pool is noted as a future tuning opportunity.*

### 11. Agentic RAG & Bounded LangGraph Workflow (Phase 11)

RepoLens AI adds a **bounded, read-only Agentic RAG mode** (`retrieval_mode: "agentic"` in `POST /chat` or **Agentic** in the Assistant panel) orchestrated with **LangGraph** (`StateGraph`):

- **How It Works (vs. Basic RAG):** Instead of a single retrieve-then-generate pass, the agent classifies the question deterministically (`exact_symbol`, `conceptual`, `architecture`, `dependency_investigation`, `call_analysis`, `impact_analysis`), builds a concise bounded tool plan, runs approved read-only tools, checks evidence sufficiency, deduplicates chunks within the token budget, generates a grounded answer, and validates every citation tag (`[C1]` / `【C1】`).
- **9 Allowlisted Read-Only Tools (`backend/app/agent/tools.py`):** `search_code`, `find_symbol`, `read_source`, `get_dependencies`, `get_callers`, `get_references`, `analyze_impact`, `get_architecture`, and `verify_evidence`. All arguments are strictly validated with Pydantic, and `repository_id` is bound from trusted application context (never overridable by the model).
- **Hard Execution Limits (`AgentLimits`):** max 5 iterations, max 8 tool calls, max 60 s execution time, max 10 results per tool, max graph depth 2, loop detection via SHA-256 call fingerprinting, and graceful fallback on tool or LLM errors.
- **Security Boundaries:** Never executes imported code, never runs shell commands, never modifies repository files, blocks path traversal and sensitive files in `read_source`, and treats all repository content as untrusted data.
- **Persistence & Inspection APIs (Alembic `0003_agent_runs`):** Operational metadata (never secrets or private reasoning) is stored in `agent_runs` and `agent_tool_executions`, exposed via `GET /agent/runs/{run_id}`, `GET /agent/runs/{run_id}/steps`, and `GET /repositories/{repository_id}/agent/runs`.
- **Frontend:** Select **Agentic** in the Workspace assistant or Settings page to inspect the collapsible **Agent activity** panel (task type, termination reason, tool names, status, duration, and evidence counts).

#### 5-Mode Benchmark Results (42 verified questions across `itsdangerous` & `click`, `k=5`, CPU)

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Insuff. Acc | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` | `0.7130` | **`0.4611`** | `0.6593` | `0.8056` | `0.3333` | `148.2 ms` |
| `hybrid` | `0.7269` | `0.4333` | `0.6676` | `0.8333` | `0.3333` | **`78.3 ms`** |
| `advanced` | **`0.7361`** | `0.4389` | **`0.7648`** | **`0.8611`** | `0.3333` | `3689.4 ms` |
| `graph_enhanced` | **`0.7361`** | `0.4389` | **`0.7648`** | **`0.8611`** | `0.3333` | `6686.7 ms` |
| `agentic` (tool-plan retrieval only) | `0.6250` | `0.3111` | `0.5287` | `0.7500` | `0.3333` | `15777.8 ms` |

*Honest findings (`rag_engine/evaluation/results_phase11.json`):* Cold-start model loading was `183.7 s` (active `.env` used `BAAI/bge-reranker-base` on CPU; switching back to `cross-encoder/ms-marco-MiniLM-L-6-v2` cuts warm CPU rerank latency by ~10x). On the 42-question set, **`advanced`** achieved the best **MRR (`0.7648`, +10.6 pts vs. semantic)** and **Hit@5 (`0.8611`)**. Unreranked `agentic` tool-plan retrieval regressed on top-5 file metrics because `find_symbol` signature entries preceded `search_code` chunks in the truncated `[:5]` slice; reranking the merged evidence pool (already done in `RepoLensAgent._node_generate` via `optimize_context`) and excluding ungrounded graph latency remain key tuning opportunities. LLM generation was excluded from the 42-question batch run to avoid Groq rate limits.

---

## Roadmap

- [x] **Phase 1:** Project Foundation (`.gitignore`, `.env.example`, `README.md`, directory placeholders)
- [x] **Phase 2:** Repository Ingestion (`rag_engine/ingestion/`)
- [x] **Phase 3:** Code Parsing & Code-Aware Chunking (`rag_engine/parsers/`, `rag_engine/chunking/`)
- [x] **Phase 4:** Embedding Generation (`rag_engine/embeddings/`, `all-MiniLM-L6-v2`, 384-dim, CPU lazy loading)
- [x] **Phase 5:** Qdrant Vector Database & Semantic Search (`rag_engine/retrieval/`, `docker-compose.yml`)
- [x] **Phase 6:** Basic RAG Pipeline, Source Citations & Groq LLM Integration (`rag_engine/generation/`, `cli.py`)
- [x] **Phase 7:** FastAPI Backend & MySQL Integration (`backend/app/`, Alembic migrations)
- [x] **Phase 8:** Professional React + TypeScript Frontend (`frontend/`)
- [x] **Phase 9:** Advanced RAG (BM25, Hybrid RRF, CrossEncoder Reranking, Query Rewriting, Overview & Evaluation)
- [x] **Phase 10:** Code Intelligence & Graph-Enhanced RAG (`backend/app/code_intelligence/`, `@xyflow/react`)
- [x] **Phase 11:** Agentic RAG & Comprehensive Evaluation (`backend/app/agent/`, LangGraph, 42-question benchmark)

---

## License

This project is licensed under the [MIT License](LICENSE).
