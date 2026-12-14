"""FastAPI endpoints for quotation document upload, extraction, and validation."""

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.core.config import get_settings
from app.schemas.quotation_documents import (
    QuotationExtractionResult,
    QuotationUploadResponse,
    QuotationValidationResponse,
)
from app.services.quotation_ingestion.pipeline import run_extraction_pipeline
from app.services.quotation_ingestion.security import (
    enforce_upload_size,
    generate_safe_storage_target,
    safe_resolve_within_dir,
    validate_file_magic_bytes,
    validate_upload_extension,
)
from app.services.quotation_ingestion.staging_store import QuotationStagingStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/quotation-documents", tags=["quotation-documents"])


def _get_staging_store() -> QuotationStagingStore:
    settings = get_settings()
    return QuotationStagingStore(settings.quotation_staging_dir)


@router.post(
    "/upload",
    response_model=QuotationUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_quotation_document(
    file: UploadFile = File(...),
) -> QuotationUploadResponse:
    """Securely upload a PDF or Excel (.xlsx) quotation document into staging."""
    settings = get_settings()
    file_format = validate_upload_extension(
        file.filename, settings.allowed_quotation_extensions
    )

    content = await file.read()
    enforce_upload_size(len(content), settings.max_upload_size_bytes)
    validate_file_magic_bytes(content, file_format)

    upload_dir = Path(settings.quotation_upload_dir)
    document_id, stored_filename, target_path = generate_safe_storage_target(
        upload_dir, file_format
    )
    target_path.write_bytes(content)

    store = _get_staging_store()
    initial_record = QuotationExtractionResult(
        document_id=document_id,
        stored_filename=stored_filename,
        file_format=file_format,
        status="uploaded",
        created_at=datetime.now(timezone.utc),
    )
    store.save(initial_record)
    logger.info("Uploaded quotation document_id=%s format=%s", document_id, file_format)

    return QuotationUploadResponse(
        document_id=document_id,
        status="uploaded",
        stored_filename=stored_filename,
        file_format=file_format,
        file_size_bytes=len(content),
        message="Quotation document uploaded to staging. Call /extract to parse and validate.",
    )


@router.post(
    "/{document_id}/extract",
    response_model=QuotationExtractionResult,
)
def extract_quotation_document(document_id: str) -> QuotationExtractionResult:
    """Extract structured data and run financial validation on a staged document."""
    settings = get_settings()
    store = _get_staging_store()
    existing = store.load(document_id)

    upload_path = safe_resolve_within_dir(
        Path(settings.quotation_upload_dir), existing.stored_filename
    )
    if not upload_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Uploaded file for document '{document_id}' not found.",
        )

    file_format: Literal["pdf", "xlsx"] = existing.file_format
    try:
        result = run_extraction_pipeline(
            document_id=document_id,
            stored_filename=existing.stored_filename,
            file_path=upload_path,
            file_format=file_format,
            enable_ocr_fallback=settings.enable_ocr_fallback,
        )
    except ValueError as exc:
        failed_record = QuotationExtractionResult(
            document_id=document_id,
            stored_filename=existing.stored_filename,
            file_format=file_format,
            status="failed",
            created_at=existing.created_at,
        )
        store.save(failed_record)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    store.save(result)
    logger.info("Extracted quotation document_id=%s status=%s", document_id, result.status)
    return result


@router.get(
    "/{document_id}",
    response_model=QuotationExtractionResult,
)
def get_quotation_extraction(document_id: str) -> QuotationExtractionResult:
    """Retrieve staged extraction results for a quotation document."""
    store = _get_staging_store()
    return store.load(document_id)


@router.get(
    "/{document_id}/validation",
    response_model=QuotationValidationResponse,
)
def get_quotation_validation(document_id: str) -> QuotationValidationResponse:
    """Retrieve validation errors, warnings, and missing/ambiguous fields."""
    store = _get_staging_store()
    record = store.load(document_id)
    error_count = sum(1 for i in record.validation_issues if i.severity == "error")
    warning_count = sum(1 for i in record.validation_issues if i.severity == "warning")

    return QuotationValidationResponse(
        document_id=record.document_id,
        status=record.status,
        is_valid=(error_count == 0 and record.status == "validated"),
        error_count=error_count,
        warning_count=warning_count,
        issues=record.validation_issues,
        missing_fields=record.missing_fields,
        ambiguous_fields=record.ambiguous_fields,
    )
