# BuildWise AI — Phase 13B Preflight Report (Zero-Cost Deployment)

> **Scope**: Adaptation & preflight only. **No cloud resources were created, no deployments were triggered, and no changes were pushed to GitHub.**  
> **Report Date**: 2026-12-15 | **Target Budget**: ₹0 / month

---

## 1. Component Readiness Classification

| Component | Classification | Notes & Free-Tier Fit |
|---|---|---|
| **Frontend (React + Vite SPA -> Cloudflare Pages)** | **READY** | `frontend/public/_redirects` (`/* /index.html 200`) and `frontend/.env.example` added; `npm run build` produces static `dist/` cleanly. |
| **Core Backend API (FastAPI -> Render Free 512 MB)** | **READY AFTER CONFIGURATION** | `requirements-render.txt` removes `torch`/`sentence-transformers`; `--workers 1` fits ~130–200 MB RSS inside 512 MB. Expect 30–50s cold starts after 15m idle. |
| **PostgreSQL + LangGraph Checkpointer (Supabase Free)** | **READY AFTER CONFIGURATION** | `DATABASE_URL` normalization, configurable `DB_POOL_SIZE`/`DB_MAX_OVERFLOW`, and `sslmode=require` validation implemented. Use **Session Pooler** (port 5432, IPv4) and run `alembic upgrade head` once. |
| **Policy RAG Vector Store (Qdrant Cloud Free)** | **READY AFTER CONFIGURATION** | `QDRANT_URL` + `QDRANT_API_KEY` support added to `get_qdrant_client()` and `/health/ready`. Requires one-time policy ingestion into Qdrant Cloud. |
| **Embeddings (`EMBEDDING_PROVIDER=cloudflare`)** | **READY AFTER CONFIGURATION** | Implemented Cloudflare Workers AI (`@cf/baai/bge-small-en-v1.5`, 384-dim) over HTTPS; local `SentenceTransformer` preserved for dev. Requires `CLOUDFLARE_ACCOUNT_ID` & `CLOUDFLARE_API_TOKEN`. |
| **LLM Workflow (Groq API)** | **READY AFTER CONFIGURATION** | Works cleanly via HTTPS (`GROQ_API_KEY` required); subject to Groq free-tier RPM/TPM limits. |
| **Auth, RBAC, Refresh Rotation & CSRF** | **READY AFTER CONFIGURATION** | Works cross-origin (`*.pages.dev` -> `*.onrender.com`) when `AUTH_COOKIE_SAMESITE=none`, `AUTH_COOKIE_SECURE=true`, and `CORS_ORIGINS` are configured. |
| **Quotation Document Upload/Storage** | **NOT SUITABLE FOR FREE TIER** (unless external S3/R2 added) | Render Free has an ephemeral disk. Disabled safely via `ALLOW_EPHEMERAL_UPLOADS=false` (`503` instead of silent data loss). Deterministic cost/comparison/RAG/workflow features remain 100% functional. |
| **MCP Remote Streamable HTTP** | **NOT SUITABLE FOR FREE TIER** (as separate service) | Render Free only allows 1 web port per free web service; local STDIO MCP remains fully functional for desktop clients. |

---

## 2. Memory & Resource Constraints Assessment

- **Render Free Web Service**: 512 MB RAM, 0.1 shared vCPU, ephemeral disk, 15-minute idle spin-down, 750 free instance-hours/month.
- **Why `requirements-render.txt` is required**: Installing `sentence-transformers` pulls `torch` (~700+ MB wheel, ~450–600 MB runtime RSS), which fails Render's 512 MB build/runtime ceiling. Using `requirements-render.txt` + `EMBEDDING_PROVIDER=cloudflare` avoids `torch` completely.
- **Supabase Free**: 500 MB database limit (BuildWise synthetic dataset + 22 tables + checkpoints is ~15–30 MB), pauses after 7 days of zero traffic.
- **Qdrant Cloud Free**: 1 GB RAM/disk cluster (21 policy chunks @ 384-dim is <1 MB).

---

## 3. Exact Manual Actions Required Before Deployment

1. **Git Checkpoint**: Review and commit the pending Phase 11–13B changes on `main` (never commit `.env`).
2. **Supabase**: Create a free project, copy the **Session Pooler** URI (`aws-0-<region>.pooler.supabase.com:5432`, `?sslmode=require`), run `alembic upgrade head`, and seed/bootstrap the initial admin (`ALLOW_ADMIN_BOOTSTRAP=true` once, then `false`).
3. **Qdrant Cloud**: Create a free 1 GB cluster, copy `QDRANT_URL` and `QDRANT_API_KEY`, and run policy ingestion (`POST /api/v1/policies/ingest`).
4. **Cloudflare Workers AI**: Create a scoped API token (`Workers AI:Read`) and note `CLOUDFLARE_ACCOUNT_ID`.
5. **Render**: Create a Free Web Service pointing to `backend/` using `pip install -r requirements-render.txt` and `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`, and set all production env vars (`APP_ENV=production`, `ALLOW_EPHEMERAL_UPLOADS=false`, `EMBEDDING_PROVIDER=cloudflare`, `AUTH_COOKIE_SECURE=true`, `AUTH_COOKIE_SAMESITE=none`, `CORS_ORIGINS`, `TRUSTED_HOSTS`, `GROQ_API_KEY`).
6. **Cloudflare Pages**: Connect `frontend/`, build command `npm run build`, output directory `dist`, and set `VITE_API_BASE_URL` to the Render HTTPS URL.

---

## 4. Verification Summary & Unresolved Risks

- **Local Dev Preserved**: Local Docker PostgreSQL + Qdrant + `EMBEDDING_PROVIDER=local` (`SentenceTransformer`) remain default and unmodified in behavior.
- **Remote Connectivity**:
  - **Qdrant Cloud**: `QDRANT_URL` and `QDRANT_API_KEY` are present in local `.env`; a safe read-only health check returned `qdrant_health=(False, False, None)` (`ResponseHandlingException` / DNS `getaddrinfo failed`), so the configured cluster URL is currently unreachable or inactive.
  - **Supabase**: `DATABASE_URL` / `DATABASE_URL_OVERRIDE` is not configured in `.env`, so live Supabase connectivity was not tested (validated via unit tests and SSL/URL validators).
- **Unresolved Risks**:
  - Render Free 30–50s cold start after 15m idle may cause the first frontend request to hit the 45s client timeout (retry resolves it).
  - Supabase Free pauses after 7 days of inactivity.
  - Quotation PDF/XLSX upload is intentionally disabled (`503`) until persistent object storage (e.g., S3 or Cloudflare R2) is connected.
