# Environment Variables, Secrets, HTTPS & CORS

## Environment Separation

BuildWise AI separates runtime behavior via `APP_ENV`:
- `development`: local dev defaults allowed (`DEBUG=true`, `AUTH_COOKIE_SECURE=false`, local text logs).
- `test`: isolated test database (`TEST_DATABASE_URL`), isolated Qdrant test collection (`QDRANT_TEST_COLLECTION`).
- `production`: enforced by `validate_production_settings()` in `backend/app/core/config.py` at startup.

### Startup Fail-Safe Rules (`APP_ENV=production`)
The FastAPI process refuses to start if any of the following fail:
- `DEBUG` or `SQL_ECHO` is `true`
- `POSTGRES_PASSWORD` is empty or contains placeholder markers (`change_me`, `placeholder`, etc.)
- `AUTH_JWT_SECRET` is shorter than 32 characters or contains placeholder markers
- `POLICY_INGEST_API_KEY` is shorter than 16 characters or contains placeholder markers
- `AUTH_COOKIE_SECURE` is `false`
- `CORS_ORIGINS` is empty or contains `*`
- `TRUSTED_HOSTS` is empty or contains `*`
- `STORAGE_BACKEND=s3` without `S3_BUCKET`
- `ALLOW_PUBLIC_REGISTRATION` is `true`

## Key Environment Variables

| Variable | Required in Prod | Description |
|---|---|---|
| `APP_ENV` | Yes (`production`) | Runtime environment mode |
| `POSTGRES_HOST` / `PORT` / `DB` / `USER` / `PASSWORD` | Yes | PostgreSQL 16 connection settings |
| `AUTH_JWT_SECRET` | Yes (32+ chars) | HS256 JWT signing secret |
| `AUTH_COOKIE_SECURE` | Yes (`true`) | Ensures refresh/CSRF cookies require HTTPS |
| `AUTH_COOKIE_SAMESITE` | Yes (`lax` or `strict`) | CSRF protection for cookie transport |
| `POLICY_INGEST_API_KEY` | Yes (16+ chars) | Protects `POST /api/v1/policies/ingest` |
| `CORS_ORIGINS` | Yes | Explicit JSON list of allowed HTTPS frontend origins |
| `TRUSTED_HOSTS` | Yes | Explicit JSON list of allowed `Host` headers |
| `STORAGE_BACKEND` | Yes (`s3` or `local`) | Quotation upload storage backend |
| `S3_BUCKET` / `S3_REGION` / `S3_PREFIX` | When `s3` | S3 bucket for quotation documents |
| `LLM_PROVIDER` / `GROQ_API_KEY` / `OPENAI_API_KEY` | Yes (for workflows) | LLM provider credentials (never exposed to frontend) |
| `LOG_LEVEL` / `LOG_FORMAT` | Recommended (`INFO`, `json`) | Structured JSON logging with secret redaction |
| `ALLOW_ADMIN_BOOTSTRAP` | `false` after setup | One-time initial admin creation; disable immediately after bootstrap |

## HTTPS & CORS Requirements

1. **TLS Termination**: Terminate HTTPS at a reverse proxy (Caddy with automatic Let's Encrypt or Nginx + Certbot) in front of the Nginx frontend container (`127.0.0.1:8080`) and FastAPI backend (`127.0.0.1:8000`).
2. **Same-Origin Proxy**: In `docker-compose.prod.yml`, Nginx proxies `/api/` and `/health` to `backend:8000`, avoiding cross-origin cookie issues while preserving `SameSite=Lax` and `Secure` flags.
3. **Log Redaction**: `backend/app/core/logging.py` strips Bearer tokens, PostgreSQL password URIs, and `gsk_`/`sk-` API keys from all logs.
