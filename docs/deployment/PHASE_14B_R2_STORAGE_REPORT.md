# Phase 14B — Cloudflare R2 Persistent Storage Report

> **Report Date**: 2026-12-15 | **Provider**: Cloudflare R2 (S3-Compatible API) | **Cost**: ₹0/month within free allowance

---

## 1. Architecture & Storage Abstraction

- **Protocol**: `DocumentStorageBackend` in `backend/app/services/quotation_ingestion/storage.py`.
- **Implementations**:
  - `LocalDocumentStorage` (`STORAGE_PROVIDER=local`): Used in local development.
  - `S3DocumentStorage` (`STORAGE_PROVIDER=r2` or `s3`): Used in production. For `r2`, connects via `boto3` to `https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com` with `region_name="auto"`.
- **Staging Persistence**: `QuotationStagingStore` delegates `save()`, `load()`, and `delete()` to `DocumentStorageBackend`, persisting both original binaries (`quotations/uploads/<uuid>.<ext>`) and extracted staging JSON (`quotations/staging/<uuid>.json`) in R2 rather than Render's ephemeral disk.
- **PostgreSQL Metadata**: `staged_quotation_documents` stores `document_id` (UUID), `owner_user_id`, `original_filename`, `stored_filename` (`<uuid>.<ext>`), `file_format`, and `status`. File bytes are **never** stored in PostgreSQL.

---

## 2. Quotation Upload, Extraction, Download & Deletion Workflow

1. `POST /api/v1/quotation-documents/upload`: Validates `quotations:upload_own` permission, extension (`.pdf`/`.xlsx`), MIME type, size (`<= 10 MB`), and magic bytes (`%PDF-` / `PK\x03\x04`); generates a UUIDv4 key (`<uuid>.<ext>`); uploads binary + initial staging JSON to R2; commits `StagedQuotationDocument` + audit log.
2. `POST /api/v1/quotation-documents/{document_id}/extract`: Verifies ownership, downloads binary from R2 to a temporary file, runs extraction & financial validation, deletes temporary file in `finally`, and saves updated staging JSON to R2.
3. `GET /api/v1/quotation-documents`: Lists documents scoped by `owner_user_id` (or all if `quotations:read_all`).
4. `GET /api/v1/quotation-documents/{document_id}/download`: Verifies ownership and streams the original file with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
5. `DELETE /api/v1/quotation-documents/{document_id}`: Verifies ownership, deletes binary + staging JSON from R2, deletes DB metadata, and records `quotation_deleted` audit event.
6. **Failure Behavior**: If R2 is unreachable, endpoints return **`503 Service Unavailable`** without falling back to ephemeral local disk.

---

## 3. Environment Variables & Free Allowance

| Variable | Description |
|---|---|
| `STORAGE_PROVIDER` | `r2` (also accepts `STORAGE_BACKEND`) |
| `R2_ACCOUNT_ID` | Cloudflare Account ID (auto-builds `https://<id>.r2.cloudflarestorage.com`) |
| `R2_ACCESS_KEY_ID` | R2 S3 API Access Key ID |
| `R2_SECRET_ACCESS_KEY` | R2 S3 API Secret Access Key |
| `R2_BUCKET_NAME` | Private R2 bucket name |
| `R2_ENDPOINT_URL` | Optional explicit endpoint override |
| `R2_REGION` | `auto` |

- **Cloudflare R2 Free Allowance**: 10 GB/month storage, 1M Class A ops/month, 10M Class B ops/month, zero egress fees. Under portfolio-demo usage (<10 MB per upload), usage stays well within the free allowance; deleting unused staged documents keeps storage near 0 GB.
