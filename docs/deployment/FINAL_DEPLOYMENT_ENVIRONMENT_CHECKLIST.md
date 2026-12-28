# BuildWise AI — Final Deployment Environment Checklist (Vercel + Render Free)

> **Verified against**: `backend/app/core/config.py` and `frontend/src/services/apiClient.ts`  
> **Security Rule**: Never commit real secrets to Git, never embed backend secrets in Vercel `VITE_*` variables, and never log credentials.

---

## 1. Render Free Web Service (Backend)

- **Root Directory**: `backend`
- **Build Command**: `pip install -r requirements-render.txt`
- **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- **Liveness Path**: `/health/live`
- **Readiness Path**: `/health/ready`

| Exact Variable Name (`config.py`) | Classification | Required Value / Format | Notes |
|---|---|---|---|
| `APP_ENV` | **Required** | `production` | Enables `validate_production_settings()` and JSON secret-redacting logs |
| `DEBUG` | **Required** | `false` | Startup fails if `true` in production |
| `SQL_ECHO` | **Required** | `false` | Startup fails if `true` in production |
| `DATABASE_URL` | **Required** | `postgresql+psycopg://postgres.<ref>:<url-encoded-pw>@aws-1-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=require` | Supabase Session Pooler (port `5432`, IPv4 + SSL) |
| `DB_SSL_MODE` | **Optional / Env-Specific** | `require` | Enforces SSL even if omitted from `DATABASE_URL` |
| `DB_POOL_SIZE` | **Optional** | `3` | Conservative pool size for Supabase Free |
| `DB_MAX_OVERFLOW` | **Optional** | `5` | Conservative overflow for single-worker Render |
| `SUPABASE_URL` | **Required** | `https://<project-ref>.supabase.co` | Supabase project HTTPS URL |
| `SUPABASE_SECRET_KEY` | **Required** | `sb_secret_...` | Backend-only Supabase key sent via `apikey` header (`SUPABASE_SERVICE_ROLE_KEY` legacy fallback also supported) |
| `SUPABASE_STORAGE_BUCKET` | **Required** | `buildwise-ai-quotations` | Private Supabase Storage bucket |
| `STORAGE_PROVIDER` | **Required** | `supabase` | Also accepts `STORAGE_BACKEND=supabase` |
| `ALLOW_EPHEMERAL_UPLOADS` | **Required** | `false` | Prevents silent ephemeral local storage fallback |
| `QDRANT_URL` | **Required** | `https://<cluster-id>.<region>.aws.cloud.qdrant.io:6333` | Qdrant Cloud Free HTTPS endpoint |
| `QDRANT_API_KEY` | **Required** | `<qdrant-cloud-api-key>` | Stored as Render secret |
| `EMBEDDING_PROVIDER` | **Required** | `jina` | Avoids `torch` / `sentence-transformers` in 512 MB RAM |
| `JINA_API_KEY` | **Required** | `<jina-api-key>` | Sent via `Authorization: Bearer` |
| `JINA_EMBEDDING_MODEL` | **Optional (Default)** | `jina-embeddings-v5-text-small` | Task-aware (`retrieval.passage` / `retrieval.query`) |
| `JINA_EMBEDDING_DIMENSIONS` | **Optional (Default)** | `512` | Matches Qdrant `procurement_policies_jina` |
| `JINA_QDRANT_COLLECTION` | **Optional (Default)** | `procurement_policies_jina` | Auto-selected when `EMBEDDING_PROVIDER=jina` and `QDRANT_COLLECTION` is default |
| `LLM_PROVIDER` | **Required** | `groq` | Primary free-tier LLM provider |
| `GROQ_API_KEY` | **Required** | `<groq-api-key>` | Stored as Render secret |
| `GROQ_MODEL` | **Optional** | `llama-3.3-70b-versatile` | Validated against Groq supported models |
| `AUTH_JWT_SECRET` | **Required** | `<32+ char random secret>` | HS256 JWT signing secret |
| `POLICY_INGEST_API_KEY` | **Required** | `<16+ char random secret>` | Protects `POST /api/v1/policies/ingest` (`X-Ingest-Key`) |
| `AUTH_COOKIE_SECURE` | **Required** | `true` | Mandatory HTTPS cookie flag |
| `AUTH_COOKIE_SAMESITE` | **Required (Cross-Origin)** | `none` | Required between `*.vercel.app` and `*.onrender.com` |
| `CORS_ORIGINS` | **Required** | `["https://<your-project>.vercel.app"]` | JSON array; no `*` wildcard allowed |
| `TRUSTED_HOSTS` | **Required** | `["<your-service>.onrender.com"]` | JSON array; no `*` wildcard allowed |
| `ALLOW_PUBLIC_REGISTRATION` | **Required** | `false` | Startup fails if `true` in production |
| `ALLOW_ADMIN_BOOTSTRAP` | **Required** | `false` | Keep `false` (initial admin already bootstrapped in Supabase) |

---

## 2. Vercel (Frontend)

- **Root Directory**: `frontend`
- **Framework Preset**: `Vite`
- **Build Command**: `npm run build`
- **Output Directory**: `dist`
- **SPA Routing**: Configured in `frontend/vercel.json` (`/(.*) -> /index.html`)

| Exact Variable Name | Classification | Required Value / Format | Notes |
|---|---|---|---|
| `VITE_API_BASE_URL` | **Required** | `https://<your-service>.onrender.com` | Public Render HTTPS URL (no trailing slash) |
