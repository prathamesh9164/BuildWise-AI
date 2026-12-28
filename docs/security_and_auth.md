# BuildWise AI — Authentication, RBAC & Persistent Workflow State (Phase 11)

## 1. Authentication Architecture & Token Lifecycle
- **Password Hashing**: Argon2id (`argon2-cffi`) — plaintext passwords are never stored or logged.
- **Access Tokens**: Short-lived signed HS256 JWTs (`15` minutes default via `ACCESS_TOKEN_EXPIRE_MINUTES`), validated for signature, `iss` (`AUTH_JWT_ISSUER`), `aud` (`AUTH_JWT_AUDIENCE`), `exp`, and `type="access"`.
- **Refresh Tokens**: Cryptographically random opaque tokens stored as SHA-256 hashes in `refresh_tokens`, delivered in `HttpOnly; SameSite=Lax` cookies (`buildwise_refresh_token` scoped to `/api/v1/auth`).
- **Rotation & Replay Protection**: Every `POST /api/v1/auth/refresh` rotates to a new `jti` and revokes the previous token. Replaying a revoked refresh token triggers automatic revocation of all active refresh tokens for that user.
- **CSRF Protection**: Double-submit CSRF cookie (`buildwise_csrf_token`) + `X-CSRF-Token` header required on `/refresh` and `/logout`.
- **Rate Limiting**: Sliding-window per-`(IP, email)` login rate limiter (`AUTH_RATE_LIMIT_MAX_ATTEMPTS`, `AUTH_RATE_LIMIT_WINDOW_SECONDS`).

## 2. Role-Based Access Control (RBAC) Matrix
| Role | Permissions |
| :--- | :--- |
| `admin` | `users:manage`, `policies:ingest`, `policies:read`, `procurement:analyze`, `procurement:read_all`, `procurement:create_request`, `quotations:upload_own`, `quotations:read_all`, `decisions:review`, `dashboard:read`, `tools:read` |
| `procurement_manager` | `policies:read`, `procurement:analyze`, `procurement:read_all`, `procurement:create_request`, `quotations:upload_own`, `quotations:read_all`, `dashboard:read`, `tools:read` |
| `requester` | `policies:read`, `procurement:analyze`, `procurement:read_own` (own PRs & decisions only), `procurement:create_request`, `quotations:upload_own`, `quotations:read_own` (own staged docs only), `dashboard:read`, `tools:read` |
| `approver` | `policies:read`, `procurement:read_all`, `decisions:review` (approve/reject eligible decisions; no auto-PO), `dashboard:read`, `tools:read` |

## 3. Initial Administrator Bootstrap (One-Time Setup)
```powershell
cd backend
$env:ALLOW_ADMIN_BOOTSTRAP="true"
$env:BOOTSTRAP_ADMIN_EMAIL="admin@buildwise-local.example"
$env:BOOTSTRAP_ADMIN_PASSWORD="<STRONG_12_PLUS_CHAR_PASSWORD>"
.\.venv\Scripts\python.exe -m app.auth.bootstrap_admin
```
Immediately after setup, set `ALLOW_ADMIN_BOOTSTRAP=false` and unset `BOOTSTRAP_ADMIN_PASSWORD`.

## 4. Database Migrations & Rollback
```powershell
# Upgrade
cd backend
.\.venv\Scripts\alembic.exe upgrade head

# Rollback Phase 11 migration (if needed)
.\.venv\Scripts\alembic.exe downgrade 099820c38f8b
```

## 5. Persistent History & PostgreSQL LangGraph Checkpointing
- **Persistent History**: `POST /api/v1/procurement/analyze` persists `WorkflowThread` (all runs) and `ProcurementDecision` (PR-linked runs with `created_by_id`, `thread_id`, `workflow_status`, `workflow_payload`). `GET /api/v1/procurement/history` and `/{decision_id}` enforce ownership.
- **PostgreSQL Checkpointing**: `get_postgres_checkpointer()` initializes `PostgresSaver` (`langgraph-checkpoint-postgres`) over a `psycopg_pool.ConnectionPool` with deterministic `setup()` and clean `pool.close()`.

## 6. MCP Authorization Model & Limitations
- **STDIO**: Locally controlled subprocess transport for desktop clients.
- **Streamable HTTP**: `BearerTokenAuthMiddleware` validates per-user JWT Bearer tokens (scoping PR & thread access to the authenticated principal via `current_mcp_principal`) as well as an optional `MCP_AUTH_TOKEN` service token.
- **Limitation**: Local STDIO clients inherit the local OS user's trust boundary and do not require an interactive login prompt.
