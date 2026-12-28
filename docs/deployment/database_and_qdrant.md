# Database, LangGraph Checkpointer & Qdrant Operations

## PostgreSQL 16 Readiness

- **Connection Pooling**: `backend/app/database/session.py` configures SQLAlchemy `create_engine` with `pool_pre_ping=True`. For 2 Uvicorn workers, keep `max_connections >= 50` in PostgreSQL (`2 workers * (pool_size + max_overflow) + checkpointer pool`).
- **Migrations**: Run Alembic before starting new backend containers:
  ```bash
  docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
  ```
- **Shared Rate Limiting**: `PostgresLoginRateLimiter` queries `audit_logs` (`login_failed` / `rate_limit_reset`) across all Uvicorn workers without requiring Redis.

### Backup & Restore

```bash
# Logical backup (compressed custom format)
docker exec buildwise_postgres_prod pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > buildwise_$(date +%F).dump

# Restore into a fresh database
docker exec -i buildwise_postgres_prod pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists < buildwise_2026-12-14.dump
```

## LangGraph PostgreSQL Checkpointing

- `backend/app/agents/checkpointer.py` uses `langgraph-checkpoint-postgres` (`PostgresSaver`) backed by `psycopg_pool.ConnectionPool` (`autocommit=True`, `prepare_threshold=0`).
- **Thread Isolation**: Every workflow thread is recorded in `workflow_threads` with `owner_user_id` and checked before resume/inspection.
- **Retention & Cleanup**: Never delete active or incomplete (`NEEDS_MANUAL_REVIEW`, `NEEDS_CLARIFICATION`) checkpoints automatically. Archive/prune only `COMPLETED` or `FAILED` threads older than 90 days during scheduled maintenance windows.

## Qdrant & Embedding Model Deployment

- **Vector Collection**: `procurement_policies` uses cosine similarity with `384`-dimensional vectors from `BAAI/bge-small-en-v1.5`. Do not change the embedding model without re-creating and re-ingesting the collection.
- **Persistence & Snapshots**: Qdrant data lives in `buildwise_qdrant_data_prod`. Create point-in-time snapshots via Qdrant HTTP API:
  ```bash
  curl -X POST http://127.0.0.1:6333/collections/procurement_policies/snapshots
  ```
- **Model Caching & RAM**:
  - `BAAI/bge-small-en-v1.5` is ~130 MB on disk and ~350–500 MB RAM when loaded in Python (`sentence-transformers` + `torch` CPU).
  - Persist `/app/.cache` via `buildwise_hf_cache_prod` so container restarts do not re-download weights from HuggingFace.
  - Expected cold-start model load time on 2 vCPU: ~3–8 seconds.
