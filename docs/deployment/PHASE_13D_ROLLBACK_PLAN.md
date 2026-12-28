# Phase 13D — Supabase & Qdrant Cloud Rollback Plan

## 1. Local Development Rollback
- Local Docker PostgreSQL (`buildwise_pgdata`) and Qdrant (`buildwise_qdrant_data`) were **not modified** during Phase 13D.
- If local data ever needs restoration, use the verified pre-migration backup (`454,306` bytes, 300 TOC entries):
  ```bash
  docker cp local_buildwise_backup.dump buildwise_postgres:/tmp/restore.dump
  docker exec buildwise_postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists /tmp/restore.dump'
  ```

## 2. Supabase Schema Rollback
- No production user data was seeded. To revert the Phase 11 migration or reset to empty schema:
  ```bash
  cd backend
  .\.venv\Scripts\alembic.exe downgrade 099820c38f8b   # revert Phase 11 tables only
  .\.venv\Scripts\alembic.exe downgrade base           # revert all 25 ORM tables
  ```
- To remove LangGraph checkpointer tables if resetting completely:
  `DROP TABLE IF EXISTS checkpoint_writes, checkpoint_blobs, checkpoints, checkpoint_migrations;`

## 3. Qdrant Cloud Rollback
- No collection or points were created in Qdrant Cloud during Phase 13D (`COLLECTIONS: []`).
- If `procurement_policies` is populated later and needs rollback, delete only that collection via Qdrant Cloud Console or authenticated `DELETE /collections/procurement_policies`.
