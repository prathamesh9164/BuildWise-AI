# Docker Production Setup

Development uses `docker-compose.yml` (PostgreSQL 16 + Qdrant on localhost). Production uses `docker-compose.prod.yml` alongside non-root containers.

## Container Hardening

- **Backend (`backend/Dockerfile`)**:
  - Multi-stage build on `python:3.11-slim`.
  - Runs as non-root user `buildwise` (`uid=10001`).
  - Pre-configures HuggingFace / SentenceTransformers cache directories under `/app/.cache`.
  - Healthcheck probes `GET /health/live`.
  - Runs `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2`.
- **Frontend (`frontend/Dockerfile`, `frontend/nginx.conf`)**:
  - Multi-stage Node 20 build -> `nginxinc/nginx-unprivileged:1.27-alpine` on port `8080`.
  - Adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy`.
  - Proxies `/api/` and `/health` to `backend:8000` with `client_max_body_size 15m`.
- **Compose (`docker-compose.prod.yml`)**:
  - Binds backend and frontend ports to `127.0.0.1` by default so only the host TLS reverse proxy can reach them.
  - Enforces `depends_on: condition: service_healthy`.
  - Sets explicit memory/CPU limits (`512M` Postgres, `512M` Qdrant, `1536M` Backend, `128M` Frontend = `~2.7 GB` total ceiling).
  - Never embeds secrets; requires `.env` injection via `${VAR:?...}`.

## Health & Observability Endpoints

- `GET /health/live`: Liveness probe (`200 {"status": "alive"}`).
- `GET /health/ready`: Readiness probe reporting `database`, `qdrant`, `llm_provider`, `checkpointer`, `mcp`, and `storage` without exposing credentials or internal paths.
- `GET /health`: Backward-compatible DB connectivity check.

## Running Locally in Production-Like Mode

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod build
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d
```
