# Evaluation Report — RepoLens AI

All numbers below come directly from saved, reproducible benchmark runs against live local Qdrant (`v1.13.4`) and MySQL (`repolens_db`) using public repositories `pallets/itsdangerous` (`itsdangerous-demo-1b499d9f`) and `pallets/click` (`click-demo-17579c85`). No scores are fabricated.

## Phase 9 — 22-Question Warm CPU Benchmark (`k=5`)

Source files: `rag_engine/evaluation/results_baseline.json`, `rag_engine/evaluation/results_phase9.json`

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Insuff. Acc | Avg Latency | P95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` (baseline) | `0.7685` | **`0.5333`** | `0.6639` | `0.8333` (15/18) | `0.5000` | **`21.89 ms`** | **`32.55 ms`** |
| `hybrid` (BM25 + RRF) | `0.6574` | `0.4222` | `0.5991` | `0.7222` (13/18) | `0.5000` | `26.91 ms` | `44.31 ms` |
| `advanced` (RRF + CrossEncoder + Overview) | **`0.8426`** | `0.4333` | **`0.8167`** | **`0.9444`** (17/18) | `0.5000` | `289.59 ms` | `378.50 ms` |

Reranker model: `cross-encoder/ms-marco-MiniLM-L-6-v2` (`max_candidates=12`, `max_length=256`).

## Phase 10 — Graph-Enhanced Benchmark on `click-demo-17579c85` (`k=5`)

Source file: `rag_engine/evaluation/results_phase10.json` (2,168 symbols, 3,862 edges)

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Avg Latency | P95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` | `0.7222` | **`0.4000`** | `0.5500` | `0.7778` (7/9) | **`21.34 ms`** | **`27.60 ms`** |
| `hybrid` | `0.5000` | `0.3556` | `0.4667` | `0.5556` (5/9) | `25.28 ms` | `32.88 ms` |
| `advanced` | **`0.7593`** | `0.3778` | **`0.6889`** | **`0.8889`** (8/9) | `568.06 ms` | `925.10 ms` |
| `graph_enhanced` | **`0.7593`** | `0.3778` | **`0.6889`** | **`0.8889`** (8/9) | `563.85 ms` | `748.36 ms` |

## Phase 11 — 42-Question 5-Mode Benchmark (`k=5`, CPU)

Source file: `rag_engine/evaluation/results_phase11.json`

| Mode | Recall@5 | Precision@5 | MRR | Hit Rate@5 | Insuff. Acc | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `semantic` | `0.7130` | **`0.4611`** | `0.6593` | `0.8056` | `0.3333` | `148.2 ms` |
| `hybrid` | `0.7269` | `0.4333` | `0.6676` | `0.8333` | `0.3333` | **`78.3 ms`** |
| `advanced` | **`0.7361`** | `0.4389` | **`0.7648`** | **`0.8611`** | `0.3333` | `3689.4 ms` |
| `graph_enhanced` | **`0.7361`** | `0.4389` | **`0.7648`** | **`0.8611`** | `0.3333` | `6686.7 ms` |
| `agentic` (tool-plan retrieval only) | `0.6250` | `0.3111` | `0.5287` | `0.7500` | `0.3333` | `15777.8 ms` |

### Key Observations & Not-Evaluated Metrics

- Cold-start model load in Phase 11 was `183.7 s` because `.env` used `BAAI/bge-reranker-base` on CPU. Using `cross-encoder/ms-marco-MiniLM-L-6-v2` yields ~10x faster warm CPU reranking (~290 ms in Phase 9).
- `advanced` consistently achieved the highest **Recall@5** and **MRR**.
- Unreranked `agentic` tool-plan retrieval regressed on top-5 file metrics because `find_symbol` signature entries preceded `search_code` chunks inside the truncated `[:5]` slice.
- **Not evaluated in automated batch runs:** LLM faithfulness, answer relevancy, and RAGAS scores (excluded to avoid Groq rate limits and heavy extra dependencies).
