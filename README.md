# RepoLens AI

**AI-Powered Codebase Intelligence Using Advanced RAG**

RepoLens AI is an AI-powered platform designed to ingest, parse, index, and answer deep technical questions about software repositories using an Advanced Retrieval-Augmented Generation (RAG) pipeline. It focuses on code-aware chunking, hybrid retrieval, grounded citations, and systematic evaluation—engineered to run smoothly on Windows with Python 3.12 and a 16 GB RAM laptop.

> **Project Status:** Phase 4 — Embedding Generation complete (`ingestion`, `parsers`, `chunking`, and `embeddings` implemented). Vector database, LLM generation, backend API, and frontend UI are planned for subsequent phases.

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

### 5. Run Tests

Unit tests (mocked model inference, fast):

```powershell
.\.venv\Scripts\python.exe -m pytest tests -m "not smoke" -v
```

Real-model smoke test (downloads and runs `all-MiniLM-L6-v2` on CPU, ~90 MB):

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_embedding_smoke.py -m smoke -v
```

### Embedding Generation Usage (Phase 4)

```python
from rag_engine.chunking import CodeChunker
from rag_engine.embeddings import EmbeddingConfig, EmbeddingService, cosine_similarity

chunker = CodeChunker()
chunks = chunker.chunk_source("def add(a, b):\n    return a + b\n", file_path="math_utils.py")

service = EmbeddingService(
    EmbeddingConfig(model_name="all-MiniLM-L6-v2", batch_size=32, device="cpu")
)
embedded_chunks = service.embed_chunks(chunks)  # lazy-loads model on CPU
query_vec = service.embed_text("function that adds two numbers")
score = cosine_similarity(query_vec, embedded_chunks[0].embedding)
```

---

## Roadmap

- [x] **Phase 1:** Project Foundation (`.gitignore`, `.env.example`, `README.md`, directory placeholders)
- [x] **Phase 2:** Repository Ingestion (`rag_engine/ingestion/`)
- [x] **Phase 3:** Code Parsing & Code-Aware Chunking (`rag_engine/parsers/`, `rag_engine/chunking/`)
- [x] **Phase 4:** Embedding Generation (`rag_engine/embeddings/`, `all-MiniLM-L6-v2`, 384-dim, CPU lazy loading)
- [ ] **Phase 5:** Vector Database & Hybrid Retrieval
- [ ] **Phase 6:** Grounded LLM Generation, Backend API & Frontend UI

---

## License

This project is licensed under the [MIT License](LICENSE).
