# Phase 15A — Jina AI Embeddings Migration Report

> **Report Date**: 2026-12-28 | **Model**: `jina-embeddings-v5-text-small` (512-dim) | **Target Collection**: `procurement_policies_jina`

---

## 1. Implementation Summary

- **Provider (`backend/app/services/policy_rag/embeddings.py`)**:
  - Implemented `_embed_via_jina(texts, task)` targeting `https://api.jina.ai/v1/embeddings` with `Authorization: Bearer <JINA_API_KEY>`, `model=jina-embeddings-v5-text-small`, `dimensions=512`, `normalized=True`, and L2-normalization.
  - Task-specific modes: `embed_texts(..., task="retrieval.passage")` for policy chunks and `embed_query(...)` (`task="retrieval.query"`) for user queries.
  - Error handling: explicit non-retried failures for missing `JINA_API_KEY`, empty queries, HTTP `401`/`403`, and dimension mismatches; bounded retry/backoff on HTTP `429` (respecting `Retry-After`), HTTP `5xx`, and `httpx.TimeoutException`/`RequestError`. Never falls back silently to an incompatible model and never logs `JINA_API_KEY`.
- **Configuration (`backend/app/core/config.py`, `.env.example`, `docs/deployment/PRODUCTION_ENVIRONMENT_CHECKLIST.md`)**:
  - Added `EMBEDDING_PROVIDER=jina`, `JINA_API_KEY`, `JINA_EMBEDDING_MODEL=jina-embeddings-v5-text-small`, `JINA_EMBEDDING_DIMENSIONS=512`, `JINA_QDRANT_COLLECTION=procurement_policies_jina`.
  - Added `resolved_embedding_dimension()`, `resolved_embedding_model_name()`, and `resolved_qdrant_collection()` helpers so `procurement_policies` (384-dim BGE) remains untouched for local development.
  - Updated `validate_production_settings()` to validate `JINA_API_KEY` when `EMBEDDING_PROVIDER=jina` and removed Cloudflare Workers AI as a required production configuration.
- **Qdrant Compatibility (`qdrant_store.py`, `ingestion.py`, `retrieval.py`, `api/policies.py`)**:
  - `ensure_policy_collection()` creates `procurement_policies_jina` with 512-dim `COSINE` vectors and `is_active` `BOOL` payload index, and raises `RuntimeError` if an existing collection has a mismatched vector dimension.
  - Verified lazy `SentenceTransformer` import: importing `app.main` and `app.services.policy_rag.embeddings` yields `TORCH_LOADED: False`, `ST_LOADED: False`.

---

## 2. 22-Query RAG Evaluation Benchmark (`data/evaluation/policy_retrieval_eval.py`)

| Collection / Provider | Status | Precision@3 | Recall@3 | MRR | Avg Latency (ms) | Failed Queries |
|---|---|---:|---:|---:|---:|---|
| `procurement_policies` (Local BGE, 384-dim) | **EXECUTED (Live Local)** | `0.6061` | `0.9545` | `0.9318` | `385.57` | `Q06` (expected `POL-006`, retrieved `POL-005`, `POL-007`; OOD `Q21` & `Q22` passed) |
| `procurement_policies_jina` (Jina v5-small, 512-dim) | **PENDING `JINA_API_KEY`** | — | — | — | — | Live Jina API benchmarking not executed because `JINA_API_KEY` is not set in `.env` |

> **Promotion Gate**: Do **not** switch production `EMBEDDING_PROVIDER=jina` until `JINA_API_KEY` is configured, the 10 policies (21 chunks) are ingested into `procurement_policies_jina` (local + Qdrant Cloud), and the 22-query benchmark confirms no material retrieval regression vs. the local BGE baseline above.

---

## 3. Automated Test & Verification Results (Mocked vs. Live)

- **Mocked Jina & Qdrant 512-dim Tests (`backend/tests/test_jina_embeddings.py`)**: **7 passed** (uses mocked `httpx.post` against real local Qdrant):
  - `retrieval.query` / `retrieval.passage` task modes, Bearer auth header, `512`-dim L2 normalization, empty input handling.
  - Missing `JINA_API_KEY` validation, HTTP `401`/`403` non-retry & secret non-leakage, HTTP `429` bounded retry & exhaustion, HTTP `5xx`, `ReadTimeout`, and dimension mismatch errors.
  - `512`-dim Cosine collection creation with `is_active` payload index, idempotent 10-policy / 21-chunk ingestion without `torch`, and semantic retrieval.
- **Full Backend `pytest` Suite**: **93 passed** in `57.28s` (`.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v`).
- **Frontend Checks**: `npm run lint` (`eslint .`), `npm run build` (`tsc -b && vite build`), and `npm test` (`vitest run`: **10 passed**) all exited `0`.
- **Syntax & Hygiene**: `compileall`, `pip check`, and `git diff --check` exited `0`.
