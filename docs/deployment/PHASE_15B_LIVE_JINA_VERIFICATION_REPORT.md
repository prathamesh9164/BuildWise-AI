# Phase 15B — Live Jina API & RAG Benchmark Verification Report

> **Report Date**: 2026-12-28 | **Model**: `jina-embeddings-v5-text-small` (512-dim) | **Collection**: `procurement_policies_jina`

---

## 1. Credential & Live API Verification

- **Credential Check**: `JINA_API_KEY` is configured in `.env` (`JINA_API_KEY_CONFIGURED: True`); value never logged or exposed.
- **Live Query Embedding (`task="retrieval.query"`)**:
  - Vector dimension: **`512`**, L2 norm: **`1.0`**, latency: **`665.45 ms`**.
- **Live Passage Embeddings (`task="retrieval.passage"`, 2 passages)**:
  - Vector dimensions: **`[512, 512]`**, L2 norms: **`[1.0, 1.0]`**, latency: **`554.41 ms`**.

---

## 2. Qdrant Collection & Idempotent Ingestion (`procurement_policies_jina`)

- **Existing BGE Collection (`procurement_policies`)**: **Untouched** (`BGE_POINTS_BEFORE_AFTER: 21 21`, 384-dim).
- **Jina Collection (`procurement_policies_jina`)**:
  - Vector config: **`512`** dimensions, **`Cosine`** distance.
  - Payload index: **`is_active`** (`BOOL`).
  - First ingestion: `policies_processed=10`, `chunks_upserted=21`.
  - Second ingestion (idempotency check): `chunks_upserted=21`, collection `points_count=21` (deterministic UUIDv5 point IDs, zero duplicates).

---

## 3. Live 22-Query RAG Benchmark Comparison (`data/evaluation/policy_retrieval_eval.py`)

| Metric | Local BGE (`procurement_policies`, 384-dim) | Live Jina (`procurement_policies_jina`, 512-dim) | Delta |
|---|---:|---:|---:|
| **Precision@3** | `0.6061` | **`0.9318`** | **`+0.3257`** |
| **Recall@3** | `0.9545` | **`0.9545`** | `0.0000` |
| **MRR** | `0.9318` | **`0.9545`** | **`+0.0227`** |
| **Avg Query Latency** | `385.57 ms` | `584.88 ms` | `+199.31 ms` |
| **Out-of-Domain (`Q21`, `Q22`)** | Passed (`0` false positives) | **Passed (`0` false positives)** | Equal |
| **Failed Queries** | `Q06` (`POL-006` missed) | `Q14` (`POL-004` below `0.62` score threshold) | `Q06` fixed; `Q14` missed |

### Findings
- **Q06 (`POL-006`)**: Resolved on Jina (`"Who can approve a purchase order worth 10 lakh INR?"` retrieved `POL-006`).
- **Q14 (`POL-004`)**: Returned `retrieved: []` on Jina (`"What is the penalty window for late deliveries exceeding 3 days?"`), indicating its cosine score fell below the `0.62` `policy_min_score_threshold` tuned for BGE.
- **API Reliability**: Zero HTTP errors or rate-limit failures across all 22 live queries and 2 full ingestions.

---

## 4. Production Recommendation

- **Recommended for Production (`EMBEDDING_PROVIDER=jina`)**: **YES**.
  - Jina `jina-embeddings-v5-text-small` (`512`-dim) delivers substantially higher **Precision@3 (`0.9318` vs `0.6061`)** and **MRR (`0.9545` vs `0.9318`)**, matches **Recall@3 (`0.9545`)**, preserves **100% out-of-domain rejection (`Q21`, `Q22`)**, and eliminates `torch`/`sentence-transformers` from Render Free's 512 MB RAM budget.
  - Retain local BGE (`384`-dim, `EMBEDDING_PROVIDER=local`) for offline local development.

---

## 5. Automated Test & Verification Summary (Live vs. Mocked)

- **Live Verification**: Executed directly against `https://api.jina.ai/v1/embeddings` and Qdrant (`procurement_policies_jina`) as documented in Sections 1–3.
- **Backend `pytest` Suite (`test_jina_embeddings.py` uses mocked `httpx.post`)**: **93 passed** (`.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v`).
- **Frontend Checks**: `npm run lint`, `npm run build` (`tsc -b && vite build`), and `npm test` (`vitest run`: **10 passed**) exited `0`.
- **Syntax & Repo Hygiene**: `compileall`, `pip check`, and `git diff --check` exited `0`.
