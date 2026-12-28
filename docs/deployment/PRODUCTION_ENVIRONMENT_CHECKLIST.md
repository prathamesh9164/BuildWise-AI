# BuildWise AI — Production Environment Variable Checklist (Render & Cloudflare Pages)

> **Security Rule**: Never commit real secrets to Git or print them in logs. Generate fresh, unique secrets for production.

---

## 1. Render Free Web Service (Backend)

- **Root Directory**: `backend`
- **Build Command**: `pip install -r requirements-render.txt`
- **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- **Health Check Path**: `/health/live` (use `/health/ready` for full dependency checks)

| Environment Variable | Classification | Required Value / Format | Notes |
|---|---|---|---|
| `APP_ENV` | **Required** | `production` | Enables `validate_production_settings()` and JSON secret-redacting logs |
| `DEBUG` | **Required** | `false` | Startup fails if `true` in production |
| `SQL_ECHO` | **Required** | `false` | Startup fails if `true` in production |
| `DATABASE_URL` | **Required** | `postgresql+psycopg://postgres.<ref>:<url-encoded-pw>@aws-1-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=require` | Supabase Session Pooler (port `5432`, IPv4 + SSL); encode `@` as `%40` |
| `DB_SSL_MODE` | **Optional / Env-Specific** | `require` | Enforces SSL even if omitted from `DATABASE_URL` |
| `DB_POOL_SIZE` | **Optional / Env-Specific** | `3` | Conservative pool size for Supabase Free |
| `DB_MAX_OVERFLOW` | **Optional / Env-Specific** | `5` | Conservative overflow for Render single-worker |
| `QDRANT_URL` | **Required** | `https://<cluster-id>.<region>.aws.cloud.qdrant.io:6333` | Qdrant Cloud Free HTTPS endpoint |
| `QDRANT_API_KEY` | **Required** | `<qdrant-cloud-api-key>` | Stored as Render secret |
| `QDRANT_COLLECTION` | **Optional** | `procurement_policies_jina` | Automatically defaults to `JINA_QDRANT_COLLECTION` when `EMBEDDING_PROVIDER=jina` |
| `EMBEDDING_PROVIDER` | **Required (Render 512MB)** | `jina` | Uses Jina AI Embeddings API (`512` dims), avoiding `torch` / `sentence-transformers` in 512 MB RAM |
| `JINA_API_KEY` | **Required (when `jina`)** | `<jina-api-key>` | Stored as Render secret; sent via `Authorization: Bearer` |
| `JINA_EMBEDDING_MODEL` | **Optional** | `jina-embeddings-v5-text-small` | Task-aware retrieval model (`retrieval.passage` / `retrieval.query`) |
| `JINA_EMBEDDING_DIMENSIONS` | **Optional** | `512` | Matches `procurement_policies_jina` Qdrant collection dimension |
| `LLM_PROVIDER` | **Required** | `groq` | Primary free-tier LLM provider |
| `GROQ_API_KEY` | **Required** | `<groq-api-key>` | Stored as Render secret |
| `GROQ_MODEL` | **Optional** | `llama-3.3-70b-versatile` | Validated against Groq supported models |
| `AUTH_JWT_SECRET` | **Required** | `<32+ char random secret>` | **Exact variable name in `config.py`** (not `AUTH_SECRET_KEY`) |
| `POLICY_INGEST_API_KEY` | **Required** | `<16+ char random secret>` | Protects `POST /api/v1/policies/ingest` |
| `AUTH_COOKIE_SECURE` | **Required** | `true` | Mandatory in production |
| `AUTH_COOKIE_SAMESITE` | **Required (Cross-Origin)** | `none` | Required when frontend is `*.pages.dev` and backend is `*.onrender.com` |
| `CORS_ORIGINS` | **Required** | `["https://<your-site>.pages.dev"]` | JSON array; no `*` wildcard allowed (`FRONTEND_URL` is not used) |
| `TRUSTED_HOSTS` | **Required** | `["<your-service>.onrender.com"]` | JSON array; must match Render public hostname |
| `ALLOW_PUBLIC_REGISTRATION` | **Required** | `false` | Startup fails if `true` in production |
| `ALLOW_ADMIN_BOOTSTRAP` | **Required** | `false` | Keep `false` (initial admin already bootstrapped in Supabase) |
| `STORAGE_PROVIDER` | **Required** | `supabase` | Uses Supabase Storage native REST API (also accepts `STORAGE_BACKEND`) |
| `SUPABASE_URL` | **Required (when `supabase`)** | `https://<project-ref>.supabase.co` | Supabase project HTTPS URL |
| `SUPABASE_SECRET_KEY` | **Required (when `supabase`)** | `sb_secret_...` | Preferred backend-only secret key (sent via `apikey` header only; legacy `SUPABASE_SERVICE_ROLE_KEY` also supported) |
| `SUPABASE_STORAGE_BUCKET` | **Required (when `supabase`)** | `buildwise-ai-quotations` | Private Supabase Storage bucket |
| `ALLOW_EPHEMERAL_UPLOADS` | **Required (Render Free)** | `false` | Safety guard if `STORAGE_PROVIDER=local` |
| `LOG_LEVEL` / `LOG_FORMAT` | **Optional** | `INFO` / `json` | `json` enforced automatically in production |

---

## 2. Cloudflare Pages (Frontend)

- **Root Directory**: `frontend`
- **Build Command**: `npm run build`
- **Build Output Directory**: `dist`
- **SPA Routing**: Handled automatically by `frontend/public/_redirects` (`/* /index.html 200`)

| Environment Variable | Classification | Required Value / Format | Notes |
|---|---|---|---|
| `VITE_API_BASE_URL` | **Required** | `https://<your-service>.onrender.com` | Public Render HTTPS URL (no trailing slash); never embed backend secrets |
