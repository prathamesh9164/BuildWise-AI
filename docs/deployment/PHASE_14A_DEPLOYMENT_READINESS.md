# Phase 14A — Production Deployment Readiness Report

> **Report Date**: 2026-12-15 | **Target Architecture**: Cloudflare Pages + Render Free (512 MB) + Supabase Free + Qdrant Cloud Free + Groq + Cloudflare Workers AI  
> **Scope**: Final deployment readiness audit. **No public deployment, paid resources, or Git push performed.**

---

## 1. Deployment Audit & Verification Findings

1. **Render 512 MB Memory & Startup**:
   - `backend/requirements-render.txt` excludes `sentence-transformers` and `torch`.
   - Verified directly with `EMBEDDING_PROVIDER=cloudflare`: importing `app.main` resulted in `torch_loaded: False`, `st_loaded: False`.
   - Start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` avoids multi-worker memory multiplication.
   - `ALLOW_EPHEMERAL_UPLOADS=false` disables `/api/v1/quotation-documents/upload` with `503 Service Unavailable` instead of silently losing files on Render's ephemeral disk, while `/health/ready` reports `storage: "disabled_ephemeral"` (`200 ready`).
2. **Database & Vector Store**:
   - Supabase PostgreSQL `17.12` (Session Pooler, port `5432`, `sslmode=require`) is migrated to `2ed028c8e2c4 (head)` (`25` ORM tables, `107` indexes, `46` FKs), with initial admin (`id=1`) bootstrapped and LangGraph `PostgresSaver` verified.
   - Qdrant Cloud `procurement_policies` (`384`-dim, `Cosine`, `is_active` `BOOL` index) holds `21` points across `10` policies, matching local RAG metrics (`Precision@3: 0.6061`, `Recall@3: 0.9545`, `MRR: 0.9318`).
3. **Cloudflare Pages & Bundle Hygiene**:
   - `frontend/dist/_redirects` exists (`/* /index.html 200`).
   - Secret scan of `frontend/dist/assets/*.js` found `0` secret matches (`gsk_`, `sk-proj`, `AUTH_JWT_SECRET`, `QDRANT_API_KEY`, `CLOUDFLARE_API_TOKEN`, `POSTGRES_PASSWORD`).
4. **Configuration & Cross-Origin Findings Discovered**:
   - **Env Var Naming**: `config.py` reads **`AUTH_JWT_SECRET`** (not `AUTH_SECRET_KEY`) and **`CORS_ORIGINS`** / **`TRUSTED_HOSTS`** (not `FRONTEND_URL`). Documented in `PRODUCTION_ENVIRONMENT_CHECKLIST.md`.
   - **Cross-Origin Page-Reload Session Behavior**: Between `*.pages.dev` and `*.onrender.com`, `AUTH_COOKIE_SAMESITE=none` + `AUTH_COOKIE_SECURE=true` enables in-tab `401` token refresh and `logout` (using `inMemoryCsrfToken`). However, on a full browser reload (`F5`), `inMemoryCsrfToken` resets and `document.cookie` on `*.pages.dev` cannot read the `*.onrender.com` CSRF cookie, so `refreshSession()` fails closed (`403`) and prompts re-login (unless both share a custom domain).
   - **Missing `.dockerignore` files**: Root, `backend/`, and `frontend/` lack `.dockerignore` (does not block Render/Cloudflare native builds, only Docker image builds).
5. **Security Controls Verified**:
   - `validate_production_settings()` enforces `DEBUG=false`, `SQL_ECHO=false`, `AUTH_COOKIE_SECURE=true`, explicit `CORS_ORIGINS` & `TRUSTED_HOSTS` (no `*`), non-placeholder `AUTH_JWT_SECRET` (>=32 chars) & `POLICY_INGEST_API_KEY` (>=16 chars), `ALLOW_PUBLIC_REGISTRATION=false`, and `ALLOW_ADMIN_BOOTSTRAP=false` in `.env`.
   - `RedactingJsonFormatter` strips Bearer tokens, DB passwords, and `gsk_`/`sk-` keys from logs; RBAC, PostgreSQL shared rate limiting, and non-auto-PO safeguards remain intact.
6. **Git Readiness**:
   - Branch `main` has uncommitted Phase 11–14A changes; `.env`, `.env.*`, `backend/storage/`, `.venv/`, and `node_modules/` are excluded by `.gitignore`.

---

## 2. Component Classification

| Component | Classification | Notes |
|---|---|---|
| **Supabase PostgreSQL + Checkpointer** | **READY** | Migrated, admin bootstrapped, pooler + SSL verified |
| **Qdrant Cloud (`procurement_policies`)** | **READY** | 21 points ingested idempotently, `is_active` index active |
| **Cloudflare Pages Frontend** | **READY AFTER CONFIGURATION** | `_redirects` + build verified; set `VITE_API_BASE_URL` on Cloudflare Pages |
| **Render Free Backend + Workers AI** | **READY AFTER CONFIGURATION** | Set Render env vars per checklist (`AUTH_JWT_SECRET`, `CLOUDFLARE_*`, `GROQ_API_KEY`, `CORS_ORIGINS`, `TRUSTED_HOSTS`, `ALLOW_EPHEMERAL_UPLOADS=false`) |
- **Quotation Document Uploads (Supabase Storage)**: **READY AFTER CONFIGURATION** (Phase 14C implemented `STORAGE_PROVIDER=supabase` for private bucket `buildwise-ai-quotations`, 10 MB limit, authorized download/delete; set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET` on Render)
| **Remote MCP Streamable HTTP** | **NOT SUITABLE FOR FREE TIER** | Single web port on Render Free; local STDIO MCP unaffected |

---

## 3. Verification Results

- **Backend Pytest**: `82 passed`
- **Frontend**: `eslint .`, `tsc -b && vite build`, and `vitest run` (`10 passed`) passed
- **Python Compile & Dependencies**: `compileall` exited `0`; `pip check` reported `No broken requirements found.`
- **Git Diff Check**: `git diff --check` exited `0`
