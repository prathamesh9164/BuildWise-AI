# Phase 14D — Live Supabase Storage Integration Verification Report

> **Report Date**: 2026-12-28 | **Bucket**: `buildwise-ai-quotations` (Private) | **Auth Format**: `SUPABASE_SECRET_KEY` (`sb_secret_...` via `apikey` header)

---

## 1. Environment & Live Bucket Connectivity

- `.env` validated with `malformed_lines: []`:
  - `STORAGE_PROVIDER=supabase`
  - `SUPABASE_URL` configured (`https://...supabase.co`)
  - `SUPABASE_SECRET_KEY` configured (`sb_secret_...`)
  - `SUPABASE_STORAGE_BUCKET=buildwise-ai-quotations`
- **Bucket Status (`GET /storage/v1/bucket/buildwise-ai-quotations`)**: `200 OK`, **`public: False`** (confirmed private).
- **Unauthenticated Public URL Probe**: `GET /storage/v1/object/public/buildwise-ai-quotations/...` returned `400 Bad Request` (private access enforced).

---

## 2. Live Storage Object Tests (Direct `SupabaseDocumentStorage`)

| Test | Result | Evidence |
|---|---|---|
| PDF Upload (`sample_1_standard.pdf`) | **PASS** | `POST .../quotations/uploads/<uuid>.pdf` -> `200 OK`, `upload_exists() == True` |
| Excel Upload (`sample_3_excel.xlsx`) | **PASS** | `POST .../quotations/uploads/<uuid>.xlsx` -> `200 OK`, `upload_exists() == True` |
| PDF SHA-256 Integrity | **PASS** | `PDF_SHA256_MATCH: True` |
| Excel SHA-256 Integrity | **PASS** | `XLSX_SHA256_MATCH: True` |
| Staging JSON Upload & Retrieval | **PASS** | `STAGING_JSON_OK: True` |
| Short-Lived Signed URL Generation | **PASS** | `POST /object/sign/...` -> `200 OK` (`SIGNED_URL_GENERATED: True`) |
| Cleanup & Removal Verification | **PASS** | `CLEANUP_EXISTS: False False None` |

---

## 3. End-to-End Application Integration (Live Supabase PG + Live Storage)

- **Upload (`POST /api/v1/quotation-documents/upload`)**: `201 Created` (`document_id=a9e9a64e-...`).
- **Extraction (`POST /{doc_id}/extract`)**: `200 OK` (`status=validated`), staging JSON persisted in `buildwise-ai-quotations`.
- **Listing (`GET /api/v1/quotation-documents`)**: `200 OK` (fixed `has_permission(current_user, "quotations:read_all")` argument bug discovered during live test).
- **Authorized Download (`GET /{doc_id}/download`)**: `200 OK`, SHA-256 matched `sample_1_standard.pdf`.
- **Retry Extraction (`POST /{doc_id}/extract`)**: `200 OK` (`status=validated`).
- **Cross-User Isolation (`GET`, `/download`, `DELETE` by second user)**: `403`, `403`, `403`.
- **Deletion (`DELETE /{doc_id}`)**: `200 OK`; verified `POST_DEL_STORAGE_EXISTS: False` and `POST_DEL_PG_ROW: False`.
- Ephemeral test users, audit logs, and refresh tokens cleaned up (`TEST_USERS_CLEANED: True`).

---

## 4. Mocked vs. Live Test Distinction

- **Live Verification (`phase14d_verify.py`)**: Executed against the real `buildwise-ai-quotations` bucket and Supabase PostgreSQL.
- **Automated Regression Suite**:
  - Backend `pytest`: `86 passed` (uses `FakeSupabaseHttpClient` for isolated CI-safe storage tests).
  - Frontend: `eslint .`, `tsc -b && vite build`, `vitest run` (`10 passed`).
