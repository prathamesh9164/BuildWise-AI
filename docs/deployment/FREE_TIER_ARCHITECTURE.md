# BuildWise AI — Zero-Cost (₹0/month) Portfolio Architecture

This document describes the adapted **₹0/month** public portfolio architecture for BuildWise AI, preserving 100% of local development workflows (`docker-compose.yml` + local `SentenceTransformer` + local PostgreSQL/Qdrant).

## Stack Mapping

| Layer | Local Development | Zero-Cost Production | Cost |
|---|---|---|---|
| Frontend SPA | Vite (`localhost:5173`) | **Cloudflare Pages** (`dist/`, `public/_redirects`) | ₹0/mo (Unlimited bandwidth) |
| Backend API | Uvicorn (`localhost:8000`) | **Render Free Web Service** (512 MB RAM, 0.1 CPU) | ₹0/mo (Sleeps after 15m idle) |
| Database | Docker PostgreSQL 16 | **Supabase Free PostgreSQL** (500 MB storage) | ₹0/mo (Pauses after 7d inactivity) |
| Vector DB | Docker Qdrant | **Qdrant Cloud Free** (1 GB cluster, HTTPS + API key) | ₹0/mo |
| Embeddings | Local `BAAI/bge-small-en-v1.5` | **Cloudflare Workers AI** (`@cf/baai/bge-small-en-v1.5`, 384-dim) | ₹0/mo (10,000 Neurons/day free) |
| LLM | Groq API | **Groq API** (Free tier rate-limited) | ₹0/mo |
| Quotation Storage | Local filesystem | **Disabled on ephemeral Render** (`ALLOW_EPHEMERAL_UPLOADS=false`) | ₹0/mo |

---

## 1. Render Free 512 MB RAM Adaptation

Loading `sentence-transformers` + `torch` CPU + `BAAI/bge-small-en-v1.5` locally consumes ~450–600 MB RAM, exceeding Render Free's hard **512 MB** memory limit and triggering `OOMKilled`.

To run safely within 512 MB:
1. **`backend/requirements-render.txt`**: Omits `sentence-transformers` (and `torch`).
2. **Lazy Import in `embeddings.py`**: `SentenceTransformer` is only imported when `EMBEDDING_PROVIDER=local`.
3. **Cloudflare Workers AI (`EMBEDDING_PROVIDER=cloudflare`)**: Calls `@cf/baai/bge-small-en-v1.5` over HTTPS (`httpx`), producing **identical 384-dimensional** L2-normalized vectors compatible with the existing Qdrant collection at ~0 MB extra RAM.
4. **Single Worker**: Run Uvicorn with `--workers 1` (`uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`), keeping steady-state RSS ~130–200 MB.

---

## 2. Supabase Free PostgreSQL Compatibility

- **URL Normalization**: `Settings.database_url` accepts `DATABASE_URL` (or `DATABASE_URL_OVERRIDE`) and normalizes `postgres://` / `postgresql://` to `postgresql+psycopg://`.
- **SSL Enforcement**: `validate_production_settings()` requires `sslmode=require` (in `DATABASE_URL` or `DB_SSL_MODE=require`) for Supabase connections.
- **IPv4 Session Pooler**: Render Free outbound networking is IPv4-only, while Supabase direct `db.<ref>.supabase.co:5432` can resolve to IPv6. Use the **Supabase Session Pooler** (`aws-0-<region>.pooler.supabase.com:5432`) which supports IPv4, SSL, and `LangGraph` `PostgresSaver` (`prepare_threshold=0`).
- **Conservative Pool**: Set `DB_POOL_SIZE=3` and `DB_MAX_OVERFLOW=5` on Render Free.

---

## 3. Qdrant Cloud Free

- Configure `QDRANT_URL=https://<cluster-id>.<region>.aws.cloud.qdrant.io:6333` and `QDRANT_API_KEY=<key>`.
- `get_qdrant_client()` and `/health/ready` automatically switch from `qdrant_host:qdrant_port` to `url` + `api_key` when `QDRANT_URL` is set.

---

## 4. Cloudflare Pages Frontend & Cross-Site Cookies

- `frontend/public/_redirects` (`/* /index.html 200`) enables client-side React Router navigation on Cloudflare Pages.
- Set `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` in Cloudflare Pages build environment variables.
- **Cross-Site Refresh Cookies**: Because `*.pages.dev` and `*.onrender.com` are different sites, set `AUTH_COOKIE_SAMESITE=none` and `AUTH_COOKIE_SECURE=true` on Render, and set `CORS_ORIGINS=["https://<your-site>.pages.dev"]`.

---

## 5. Ephemeral Filesystem Guard (Quotation Uploads)

Render Free wipes local disk on every deploy, restart, or idle sleep. Setting `ALLOW_EPHEMERAL_UPLOADS=false` with `STORAGE_BACKEND=local` causes `/api/v1/quotation-documents/upload` to return `503 Service Unavailable` instead of silently accepting and losing uploaded PDFs/XLSX files. `/health/ready` reports `storage: "disabled_ephemeral"` while keeping core readiness `200 ready`.
