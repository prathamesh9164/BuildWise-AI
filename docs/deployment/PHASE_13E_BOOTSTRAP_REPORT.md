# Phase 13E — Production Bootstrap & Remote RAG Initialization Report

> **Report Date**: 2026-12-15 | **Target Database**: Supabase PostgreSQL `17.12` (Session Pooler, port `5432`)  
> **Scope**: One-time initial administrator bootstrap, auth/RBAC verification, Qdrant DNS diagnosis, and full regression verification. No public deployment or Git push performed.

---

## 1. Admin Bootstrap Implementation Inspection

- **Module**: `backend/app/auth/bootstrap_admin.py` (`bootstrap_initial_admin(session)`).
- **Required Environment Variables**:
  - `ALLOW_ADMIN_BOOTSTRAP=true` (must be `false` after one-time setup)
  - `BOOTSTRAP_ADMIN_EMAIL` (normalized lowercase)
  - `BOOTSTRAP_ADMIN_PASSWORD` (`>= 12` characters)
  - `BOOTSTRAP_ADMIN_NAME` (optional, defaults to `"System Administrator"`)
- **Security Controls**:
  - Argon2id password hashing (`hash_password()`).
  - Hardcoded `role="admin"`, `is_active=True`.
  - Duplicate protection: raises `RuntimeError` if any `User.role == "admin"` or matching email already exists.
  - Audit logged via `record_audit_event(..., action="admin_bootstrapped")`.

---

## 2. Initial Administrator Creation & Auth/RBAC Verification

- **Created in Supabase `users`**:
  - `id=1`, `role="admin"`, `is_active=True`, `password_hash` prefix `$argon2id$` (password never printed or stored in `.env`/Git).
- **Duplicate Bootstrap Protection**: Verified — second invocation with `ALLOW_ADMIN_BOOTSTRAP=true` raised `RuntimeError: An administrator account already exists. Bootstrap is a one-time setup.`
- **Authentication & RBAC Verification (against Supabase)**:
  - `POST /api/v1/auth/login`: **`200 OK`** (issued short-lived JWT + HttpOnly refresh cookie + CSRF cookie).
  - `GET /api/v1/auth/me`: **`200 OK`** (`role: "admin"`).
  - `GET /api/v1/auth/users`: **`200 OK`** (admin RBAC permission verified).
  - `POST /api/v1/auth/logout` without `X-CSRF-Token`: **`403 Forbidden`** (CSRF protection verified).
- **Bootstrap Disablement Verification**:
  - Unset `BOOTSTRAP_ADMIN_PASSWORD` and set `ALLOW_ADMIN_BOOTSTRAP=false`.
  - Verified `bootstrap_initial_admin()` raises `RuntimeError: Admin bootstrap is disabled. Set ALLOW_ADMIN_BOOTSTRAP=true temporarily to run.`
  - `.env` retains `ALLOW_ADMIN_BOOTSTRAP=false`.

---

## 3. Qdrant Cloud DNS Diagnosis & Remote Policy Ingestion

- **Qdrant Client Config**: `backend/app/services/policy_rag/qdrant_store.py` (`get_qdrant_client()`) configures `QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)` when `QDRANT_URL` is set, preserving TLS hostname verification and API-key auth.
- **DNS Diagnosis**:
  - Single check of `socket.getaddrinfo(host, 6333)` returned `dns_resolved: False, errno: 11001` because the local network DNS server (`172.25.70.13`) returns `Query refused` for `*.cloud.qdrant.io` (whereas `8.8.8.8` resolves the cluster to `3.76.68.211` / `63.181.195.172` / `35.157.156.132`, and prior SNI-verified TLS check returned `HTTP 200`, `COLLECTIONS: []`).
- **Phase 4 Action**: Stopped safely without retrying failed connections, without modifying Windows network settings, and without bypassing TLS hostname verification.
- **Ingestion Readiness**: With Supabase `users` (`id=1`, `role=admin`) now present, `POST /api/v1/policies/ingest` (or `ingest_policies()`) is ready to create `procurement_policies` (384-dim cosine) and ingest all 10 policies (21 chunks) as soon as executed from a host/network with standard DNS (e.g., Render or after switching local DNS to `8.8.8.8`/`1.1.1.1`).
- **Local RAG Baseline**: Local Docker Qdrant remains untouched (`21` points across `10` policies) and passes all RAG retrieval tests.

---

## 4. Full Regression Test Results

- **Backend Pytest**: `82 passed` (isolated test DB + local Docker Qdrant).
- **Frontend**: `eslint .`, `tsc -b && vite build`, and `vitest run` (`10 passed`).

---

## 5. Remaining Blockers

1. **Remote Qdrant Cloud Policy Ingestion**: Pending execution from a network/host whose DNS resolves `*.cloud.qdrant.io` (e.g., Render post-deploy `POST /api/v1/policies/ingest` or workstation with `8.8.8.8`/`1.1.1.1` DNS).
2. **Git Checkpoint**: Uncommitted Phase 11–13E changes on `main` should be committed before deploying to Render / Cloudflare Pages.
