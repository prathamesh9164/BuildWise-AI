# Deployment Checklist, Rollback Plan & Troubleshooting

## Pre-Deployment Checklist

- [ ] `.env.prod` populated with strong `POSTGRES_PASSWORD`, 32+ char `AUTH_JWT_SECRET`, 16+ char `POLICY_INGEST_API_KEY`.
- [ ] `APP_ENV=production`, `DEBUG=false`, `SQL_ECHO=false`, `AUTH_COOKIE_SECURE=true`, `ALLOW_PUBLIC_REGISTRATION=false`.
- [ ] `CORS_ORIGINS` and `TRUSTED_HOSTS` set to explicit production domain(s), no `*`.
- [ ] `ALLOW_ADMIN_BOOTSTRAP=false` (set `true` only for initial one-time admin creation, then immediately revert to `false` and restart).
- [ ] TLS reverse proxy (HTTPS) verified with valid certificate.
- [ ] PostgreSQL backup taken before `alembic upgrade head`.
- [ ] Qdrant collection `procurement_policies` snapshot taken before policy re-ingestion.
- [ ] AWS Budget alerts configured.

## Rollback Plan

1. **Application Rollback**:
   - Pin previous image tag / git commit and run `docker compose -f docker-compose.prod.yml up -d --no-deps backend frontend`.
2. **Database Rollback**:
   - If a migration introduced an issue, stop backend, restore pre-upgrade `pg_dump` via `pg_restore --clean --if-exists`, or run `alembic downgrade -1` if verified non-destructive.
3. **Qdrant Rollback**:
   - Restore the pre-change Qdrant snapshot via `/collections/procurement_policies/snapshots/recover`.

## Operational Troubleshooting

| Symptom | Check | Resolution |
|---|---|---|
| Backend exits at startup with `Invalid production configuration` | Inspect container stdout JSON logs | Fix missing/placeholder env vars in `.env.prod` |
| `/health/ready` returns `503` | Inspect `checks` JSON fields | Verify `postgres` or `storage` (`S3_BUCKET` / upload dir permissions) |
| `429 Too Many Requests` on `/api/v1/auth/login` | Query `audit_logs` for `login_failed` | Wait `AUTH_RATE_LIMIT_WINDOW_SECONDS` or verify valid login (auto-resets) |
| `400 Invalid Host header` | Check `TRUSTED_HOSTS` | Add the reverse proxy's `Host` header domain to `TRUSTED_HOSTS` |
| Policy search returns empty | Check `/health/ready` `qdrant` status & run `/api/v1/policies/ingest` | Ensure Qdrant is healthy and policies are indexed |
