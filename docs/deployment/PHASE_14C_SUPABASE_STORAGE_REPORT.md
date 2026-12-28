# Phase 14C — Supabase Storage Integration Report

> **Report Date**: 2026-12-28 | **Provider**: Supabase Storage (Native REST API) | **Bucket**: `buildwise-ai-quotations` (Private) | **Cost**: ₹0/month (Supabase Free 1 GB)

---

## 1. Architecture & Dependency Cleanup

- **Removed**: Cloudflare R2 configuration (`r2_*`), `boto3` dependency from `requirements.txt` and `requirements-render.txt` (zero AWS/R2 SDK needed).
- **Implemented**: `SupabaseDocumentStorage` in `backend/app/services/quotation_ingestion/storage.py` using `httpx` (already present in dependencies) against `{SUPABASE_URL}/storage/v1`:
  - `POST /object/{bucket}/{key}` (`x-upsert: true`) for uploads & staging JSON.
  - `GET /object/{bucket}/{key}` for downloads & extraction materialization.
  - `HEAD /object/{bucket}/{key}` for existence checks.
  - `DELETE /object/{bucket}/{key}` for object cleanup.
  - `POST /object/sign/{bucket}/{key}` for optional short-lived signed URLs.
- **Object Key Structure**:
  - Original files: `quotations/uploads/{document_uuid}.{extension}`
  - Staging JSON: `quotations/staging/{document_uuid}.json`
- **Local Development**: `STORAGE_PROVIDER=local` (`LocalDocumentStorage`) remains the default for local dev.

---

## 2. Security, Ownership & Failure Handling

- **Private Bucket**: `buildwise-ai-quotations` stays private; `SUPABASE_SECRET_KEY` (`sb_secret_...`, sent strictly via `apikey` header without `Authorization: Bearer`) or legacy `SUPABASE_SERVICE_ROLE_KEY` is used strictly server-side and never exposed to the frontend or logs.
- **Validation**: Extension allowlist (`.pdf`, `.xlsx`), MIME type check, 10 MB size limit, magic bytes (`%PDF-`, `PK\x03\x04`), UUIDv4 keys, and path-traversal rejection.
- **RBAC & Partial Failure Guard**:
  - Every `GET`, `POST /extract`, `GET /download`, and `DELETE` enforces `assert_owner_or_permission`.
  - If Supabase Storage is unreachable, endpoints return **`503 Service Unavailable`** without falling back to Render's ephemeral disk.
  - If PostgreSQL `commit()` fails after upload, `upload_quotation_document()` rolls back and performs best-effort deletion of the uploaded binary and staging JSON so no orphan objects remain.

---

## 3. Verification Results (Mocked vs. Live)

- **Mocked Automated Tests (`backend/tests/test_r2_and_csrf_reload.py`)**: **Passed** via `FakeSupabaseHttpClient` covering upload, `503` outage handling, invalid file type (`415`), oversized file (`413`), duplicate filenames, unauthorized upload (`401`), cross-user rejection (`403`), extraction + staging JSON persistence, authorized download, signed URL helper, and deletion cleanup.
- **Live Bucket Smoke Test**: **Not executed** in this workspace because `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are not configured in local `.env` (`has_supabase_url: False`, `has_service_role_key: False`). Once set in Render / `.env`, `GET /health/ready` will report `storage: "configured"`.
