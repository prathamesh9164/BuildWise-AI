# Phase 13D — Supabase Database Migration & Qdrant Cloud Integration Report

> **Report Date**: 2026-12-15 | **Target Database**: Supabase PostgreSQL `17.12` (Session Pooler, port `5432`, `sslmode=require`)  
> **Scope**: Controlled database schema migration, LangGraph persistence check, and Qdrant Cloud integration check. No public deployment or Git push performed.

---

## 1. Migration Revision Summary

| Stage | Alembic Revision | Details |
|---|---|---|
| Before Migration (Supabase `public` schema) | *(none / empty)* | `0` tables in `public` schema; extensions `pg_stat_statements`, `pgcrypto`, `plpgsql`, `supabase_vault`, `uuid-ossp` |
| Migration Applied | `099820c38f8b -> 2ed028c8e2c4 (head)` | `initial_schema_22_tables` + `phase_11_auth_rbac_ownership` |
| After Migration (`alembic current`) | **`2ed028c8e2c4 (head)`** | **26 tables** in `public` (`25` ORM tables + `alembic_version`), **107 indexes**, **46 foreign keys** |

---

## 2. Local Backup Verification

- **Backup Tool**: `pg_dump -Fc` (PostgreSQL `16.16` custom compressed archive) from local `buildwise_postgres` container.
- **Storage Location**: Outside Git repository (`<appDataDir>/brain/e6e237c1-2539-4d9c-8b91-7f3f31e3511c/scratch/local_buildwise_backup.dump`).
- **Verification**:
  - File exists: `True`
  - File size: `454,306` bytes
  - `pg_restore --list`: **Passed** (`300` TOC entries, `gzip` compressed, readable).

---

## 3. Supabase Schema & LangGraph Checkpointer Verification

- **Tables Created (`26`)**: `alembic_version`, `audit_logs`, `decision_vendor_evaluations`, `deliveries`, `delivery_items`, `material_categories`, `material_price_history`, `materials`, `policy_chunks`, `procurement_decisions`, `procurement_policies`, `procurement_request_items`, `procurement_requests`, `projects`, `purchase_order_items`, `purchase_orders`, `quality_inspections`, `quotation_items`, `quotations`, `refresh_tokens`, `staged_quotation_documents`, `users`, `vendor_documents`, `vendor_performance_snapshots`, `vendors`, `workflow_threads`.
- **Synthetic Data / Dev Users**: Not seeded into Supabase (user count = `0`).
- **LangGraph Checkpointer (`get_postgres_checkpointer`)**:
  - Initialized `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, and `checkpoint_migrations` against Supabase Session Pooler (`prepare_threshold=0`, `autocommit=True`).
  - Saved test checkpoint `ckpt_001` under `thread_id=phase13d_test_thread_001`, closed pool, reopened, and retrieved `phase == '13d_verified'`.
  - Cleaned up test thread rows from `checkpoint_writes`, `checkpoint_blobs`, and `checkpoints`.
  - `get_checkpointer_status()["status"]`: **`ready`**.

---

## 4. Qdrant Cloud Integration & Policy Ingestion Status

- **Configuration**: `QDRANT_URL` and `QDRANT_API_KEY` are configured in `.env`; local Docker Qdrant (`localhost:6333`) remains intact for dev/tests.
- **Collection Target**: `procurement_policies`, `384`-dim vectors, `Cosine` distance, deterministic UUIDv5 point IDs (`stable_point_id`).
- **Connectivity & Ingestion Result**: **BLOCKED from local workstation** due to two environmental prerequisites:
  1. **Local Network DNS Refusal**: Local DNS (`172.25.70.13`) returns `Query refused` for `*.cloud.qdrant.io`, causing `QdrantClient` (`ResponseHandlingException` / `getaddrinfo failed`) to fail from this machine. Direct TLS + `QDRANT_API_KEY` verification via `8.8.8.8` IP (`3.76.68.211:6333`) previously confirmed `HTTP 200` and `COLLECTIONS: []`.
  2. **Initial Admin / Policy Owner Required**: `ingest_policies()` requires at least 1 row in Supabase `users` (`procurement_policies.owner_id` FK), and Supabase `users` currently has `0` rows (`bootstrap_configured: False`).
- **RAG Retrieval Comparison**: Local Qdrant (`21` points across `10` policies) passes all RAG tests; Qdrant Cloud collection currently has `0` points until ingestion runs after bootstrapping the initial admin and resolving DNS (or running ingestion from Render/Cloud shell).

---

## 5. Component Readiness Classification

| Component | Classification | Notes |
|---|---|---|
| **Supabase PostgreSQL Schema (25 ORM tables)** | **READY** | Migrated to `2ed028c8e2c4 (head)`, 107 indexes, 46 FKs verified. |
| **LangGraph PostgreSQL Checkpointer** | **READY** | Schema initialized and cross-connection persistence verified on Supabase. |
| **Local Dev Environment (Docker PG + Qdrant)** | **READY** | Preserved intact; backup verified (`454,306` bytes). |
| **Initial Admin Bootstrap & Policy Ingestion** | **READY AFTER CONFIGURATION** | Requires setting `ALLOW_ADMIN_BOOTSTRAP=true` + `BOOTSTRAP_ADMIN_*` once, then calling `POST /api/v1/policies/ingest`. |
| **Qdrant Cloud Policy Ingestion (from this host)** | **BLOCKED** | Blocked locally by `172.25.70.13` DNS refusing `*.cloud.qdrant.io` (works on Render/cloud DNS or after switching local DNS to `8.8.8.8` / `1.1.1.1`). |

---

## 6. Automated Test Results

- **Backend Pytest**: `82 passed` (isolated test DB + local Docker Qdrant).
- **Frontend**: `eslint .`, `tsc -b && vite build`, and `vitest run` (`10 passed`).
