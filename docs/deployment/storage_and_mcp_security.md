# Document Storage Abstraction & MCP Security

## Quotation Document Storage (`storage.py`)

In multi-instance or ephemeral cloud deployments, local container filesystems do not persist across instance replacements. `backend/app/services/quotation_ingestion/storage.py` provides `DocumentStorageBackend`:

- **`LocalDocumentStorage` (`STORAGE_BACKEND=local`)**: Stores uploads in `QUOTATION_UPLOAD_DIR` and staging JSON in `QUOTATION_STAGING_DIR` using `safe_resolve_within_dir` path confinement.
- **`S3DocumentStorage` (`STORAGE_BACKEND=s3`)**: Stores uploads under `s3://<S3_BUCKET>/<S3_PREFIX>/uploads/<uuid>.<ext>` with `ServerSideEncryption="AES256"`. During extraction, `materialize_local_path()` downloads to a temporary file and removes it in a `finally` block.
- **Security Preserved**: Extension allowlisting, max upload size enforcement, magic-byte inspection, UUID filenames, path traversal rejection (`..`, `/`, `\`), and `StagedQuotationDocument.owner_user_id` ownership checks remain enforced regardless of backend.

## MCP Production Security

### Local STDIO Transport
- Intended strictly for local desktop MCP clients (e.g., Claude Desktop / Cursor) running under the developer's OS user.
- Never expose STDIO over unauthenticated sockets (`socat`, SSH port-forwarding to untrusted hosts).

### Remote Streamable HTTP Transport
- **TLS Required**: Must only be exposed behind HTTPS (`443`).
- **Authentication & Principal Isolation**:
  - Phase 11 added JWT authentication & principal context; however, if an installation falls back to a shared service token (`MCP_HTTP_TOKEN`), all callers share one principal and cannot isolate per-user workflow threads.
  - **Production Rule**: Require per-user short-lived JWTs (`Authorization: Bearer <access_token>`), validate issuer/audience/expiry, enforce `owner_user_id` on `analyze_procurement_request` and `workflow_threads`, apply reverse-proxy request-size limits (`<= 1 MB` for MCP JSON-RPC), and apply rate limiting.
  - Never expose MCP HTTP publicly without authentication and IP/VPN restrictions.
