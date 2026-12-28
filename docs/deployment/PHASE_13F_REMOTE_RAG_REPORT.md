# Phase 13F — Qdrant Cloud DNS Resolution & Remote RAG Verification Report

> **Report Date**: 2026-12-15 | **Qdrant Cloud Endpoint**: `https://24ad289f-d3ab-4b1e-b1e6-55a082a425fc.eu-central-1-0.aws.cloud.qdrant.io`  
> **Database**: Supabase PostgreSQL `17.12` (Session Pooler, `sslmode=require`)  
> **Scope**: Process-scoped DNS verification, Qdrant Cloud collection & payload index setup, 10-policy ingestion + idempotency, 22-query RAG evaluation, and integration verification. No public deployment or Git push performed.

---

## 1. Temporary DNS Diagnosis

- **System DNS Behavior**: Local network DNS (`172.25.70.13`) returns `Query refused` for `*.cloud.qdrant.io` (`socket.gaierror: [Errno 11001] getaddrinfo failed`).
- **Process-Scoped Resolution**: Inside an isolated verification script (`phase13f_verify.py`), `socket.getaddrinfo` resolved `*.cloud.qdrant.io` via UDP query to `8.8.8.8` (`3` A-record IPs returned).
- **Safety Preserved**: Windows network settings were **not** modified, no IP addresses were hardcoded in application code/config, and full TLS certificate + hostname verification remained enabled.

---

## 2. TLS, Authentication & Collection Configuration

- **TLS & API-Key Auth**: `QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)` connected over HTTPS (`port 6333`) with full TLS verification and returned `HTTP 200 OK`.
- **Collection Configuration (`procurement_policies`)**:
  - Vector dimension: **`384`**
  - Distance metric: **`Cosine`**
  - **Production Strict-Mode Fix Applied**: Qdrant Cloud requires explicit payload indexes on filtered fields (`400 Bad Request: Index required but not found for "is_active"`). Updated `ensure_policy_collection()` in `backend/app/services/policy_rag/qdrant_store.py` to idempotently create a `BOOL` payload index on `is_active`.

---

## 3. Remote Policy Ingestion & Idempotency

- **Pass 1 (`ingest_policies`)**:
  - `policies_processed`: **`10`**
  - `chunks_upserted`: **`21`**
  - `embedding_model`: `BAAI/bge-small-en-v1.5` (`384`-dim)
  - Qdrant Cloud point count after Pass 1: **`21`**
- **Pass 2 (`ingest_policies` repeated)**:
  - `policies_processed`: **`10`**
  - `chunks_upserted`: **`21`** (deterministic UUIDv5 `stable_point_id`)
  - Qdrant Cloud point count after Pass 2: **`21`** (**100% idempotent, zero duplicate points**)
- **Verified Payload Keys**: `['category', 'chunk_index', 'chunk_text', 'effective_from', 'effective_to', 'is_active', 'policy_code', 'policy_title', 'section_heading', 'source_reference', 'version']`.
- **Local Qdrant**: Untouched (`21` points).

---

## 4. RAG Evaluation: Local Qdrant vs. Qdrant Cloud (`top_k = 3`, 22 Queries)

| Metric | Local Docker Qdrant + Local PG | Qdrant Cloud + Supabase PG | Delta |
|---|---:|---:|---:|
| Total Queries | 22 | 22 | 0 |
| **Precision@3** | **0.6061** | **0.6061** | **0.0000** |
| **Recall@3** | **0.9545** | **0.9545** | **0.0000** |
| **MRR** | **0.9318** | **0.9318** | **0.0000** |
| Out-of-Domain (`Q21`, `Q22`) | Rejected (`has_relevant_evidence=False`) | Rejected (`has_relevant_evidence=False`) | Identical |
| Failed Cases | `Q06` (`POL-006` missed; returned `POL-005`, `POL-007`) | `Q06` (`POL-006` missed; returned `POL-005`, `POL-007`) | Identical |

---

## 5. Integration Verification & Component Classification

- **Supabase PostgreSQL**: `check_database_connection() == True`.
- **Readiness Endpoint (`/health/ready`)**: `200 OK` (`database: connected`, `qdrant: connected`, `llm_provider: configured`, `mcp: available`, `storage: ready`).
- **Policy Search API (`POST /api/v1/policies/search`)**: Enforces authentication (`401 Unauthorized` when unauthenticated).
- **LangGraph Workflow + Checkpointer**: `run_procurement_workflow()` queried Qdrant Cloud (`200 OK`), persisted state to Supabase `PostgresSaver` (`thread_id=phase13f_wf_smoke_01`), and returned `NO_SUITABLE_VENDOR` (expected with 0 synthetic vendors in production DB); test checkpoint cleaned up.

| Component | Classification | Notes |
|---|---|---|
| **Supabase PostgreSQL + Checkpointer** | **READY** | Migrated, admin bootstrapped, policy metadata & checkpoints verified. |
| **Qdrant Cloud (`procurement_policies`)** | **READY** | 21 points ingested idempotently, `is_active` index created, RAG metrics match local baseline. |
| **Cloudflare Workers AI Embeddings** | **READY AFTER CONFIGURATION** | Code adapter implemented (`EMBEDDING_PROVIDER=cloudflare`, 384-dim); requires `CLOUDFLARE_ACCOUNT_ID` & `CLOUDFLARE_API_TOKEN` in Render env. |
| **Frontend (Cloudflare Pages) & Backend (Render)** | **READY AFTER CONFIGURATION** | Requires Git commit + setting production env vars on Render and Cloudflare Pages. |

---

## 6. Remaining Blockers

1. **Local Workstation DNS**: `172.25.70.13` refuses `*.cloud.qdrant.io` (does not affect Render/cloud hosts).
2. **Cloudflare Workers AI Credentials**: `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are not yet set in `.env` (required on Render 512 MB free tier to avoid loading `torch` locally).
3. **Git Checkpoint**: Uncommitted Phase 11–13F changes on `main` should be committed before deploying.
