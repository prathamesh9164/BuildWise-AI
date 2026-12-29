"""FastAPI endpoints for quotation document upload, extraction, and validation."""

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.rbac import (
    assert_owner_or_permission,
    get_current_user,
    has_permission,
    require_permission,
)
from app.core.config import get_settings
from app.database.session import get_db
from app.models.auth import StagedQuotationDocument
from app.models.users import User
from app.schemas.quotation_documents import (
    QuotationDeleteResponse,
    QuotationExtractionResult,
    QuotationUploadResponse,
    QuotationValidationResponse,
    StagedQuotationListItem,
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
from app.services.quotation_ingestion.storage import get_document_storage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/quotation-documents", tags=["quotation-documents"])


def _get_staging_store() -> QuotationStagingStore:
    settings = get_settings()
    return QuotationStagingStore(
        settings.quotation_staging_dir,
        storage=get_document_storage(settings),
    )


_ALLOWED_MIME_TYPES: dict[Literal["pdf", "xlsx"], set[str]] = {
    "pdf": {"application/pdf", "application/octet-stream"},
    "xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
        "application/octet-stream",
    },
}


def _ensure_persistent_upload_storage_enabled() -> None:
    settings = get_settings()
    if (
        settings.storage_backend.strip().lower() == "local"
        and not settings.allow_ephemeral_uploads
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Quotation document uploads are disabled on ephemeral hosting "
                "without persistent object storage."
            ),
        )


@router.post(
    "/upload",
    response_model=QuotationUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_quotation_document(
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission("quotations:upload_own")),
    db: Session = Depends(get_db),
) -> QuotationUploadResponse:
    """Securely upload a PDF or Excel (.xlsx) quotation document into staging."""
    _ensure_persistent_upload_storage_enabled()
    settings = get_settings()
    file_format = validate_upload_extension(
        file.filename, settings.allowed_quotation_extensions
    )
    if file.content_type and file.content_type.lower() not in _ALLOWED_MIME_TYPES[file_format]:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported content type '{file.content_type}' for {file_format}.",
        )

    content = await file.read()
    enforce_upload_size(len(content), settings.max_upload_size_bytes)
    validate_file_magic_bytes(content, file_format)

    upload_dir = Path(settings.quotation_upload_dir)
    document_id, stored_filename, _target_path = generate_safe_storage_target(
        upload_dir, file_format
    )
    try:
        storage = get_document_storage(settings)
        storage.save_upload(stored_filename, content)

        store = _get_staging_store()
        initial_record = QuotationExtractionResult(
            document_id=document_id,
            stored_filename=stored_filename,
            file_format=file_format,
            status="uploaded",
            created_at=datetime.now(timezone.utc),
        )
        store.save(initial_record)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Object storage upload failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document object storage is temporarily unavailable.",
        ) from exc

    try:
        db.add(
            StagedQuotationDocument(
                document_id=document_id,
                owner_user_id=current_user.id,
                original_filename=Path(file.filename or stored_filename).name[:255],
                stored_filename=stored_filename,
                file_format=file_format,
                status="uploaded",
            )
        )
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="staged_quotation_document",
            entity_id=document_id,
            action="quotation_uploaded",
            new_state={"file_format": file_format, "status": "uploaded"},
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            storage.delete_upload(stored_filename)
            store.delete(document_id)
        except Exception:
            pass
        logger.error("Database commit failed after storage upload: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to persist quotation metadata.",
        ) from exc
    logger.info("Uploaded quotation document_id=%s format=%s", document_id, file_format)

    return QuotationUploadResponse(
        document_id=document_id,
        status="uploaded",
        stored_filename=stored_filename,
        file_format=file_format,
        file_size_bytes=len(content),
        message="Quotation document uploaded to staging. Call /extract to parse and validate.",
    )


def authorize_staged_doc(
    db: Session, document_id: str, current_user: User
) -> StagedQuotationDocument:
    """Fail-closed ownership/RBAC check for staged quotation documents."""
    doc_row = db.scalar(
        select(StagedQuotationDocument).where(
            StagedQuotationDocument.document_id == document_id
        )
    )
    if doc_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Quotation document '{document_id}' not found.",
        )
    assert_owner_or_permission(
        user=current_user,
        owner_user_id=doc_row.owner_user_id,
        read_all_permission="quotations:read_all",
        db=db,
        resource_type="staged_quotation_document",
        resource_id=document_id,
    )
    return doc_row


_authorize_staged_doc = authorize_staged_doc


@router.post(
    "/{document_id}/extract",
    response_model=QuotationExtractionResult,
)
def extract_quotation_document(
    document_id: str,
    current_user: User = Depends(require_permission("quotations:upload_own")),
    db: Session = Depends(get_db),
) -> QuotationExtractionResult:
    """Extract structured data and run financial validation on a staged document."""
    settings = get_settings()
    store = _get_staging_store()
    doc_row = _authorize_staged_doc(db, document_id, current_user)
    existing = store.load(document_id)

    try:
        storage = get_document_storage(settings)
        if not storage.upload_exists(existing.stored_filename):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Uploaded file for document '{document_id}' not found.",
            )
        upload_path = storage.materialize_local_path(existing.stored_filename)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Object storage retrieval failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document object storage is temporarily unavailable.",
        ) from exc
    is_temp_s3_file = settings.storage_backend.strip().lower() in {"supabase", "s3"}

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
        if doc_row is not None:
            doc_row.status = "failed"
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    finally:
        if is_temp_s3_file and upload_path.exists():
            try:
                upload_path.unlink(missing_ok=True)
            except OSError:
                pass

    store.save(result)
    if doc_row is not None:
        doc_row.status = result.status
        db.commit()
    logger.info("Extracted quotation document_id=%s status=%s", document_id, result.status)
    return result


@router.get(
    "/{document_id}",
    response_model=QuotationExtractionResult,
)
def get_quotation_extraction(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuotationExtractionResult:
    """Retrieve staged extraction results for a quotation document."""
    _authorize_staged_doc(db, document_id, current_user)
    store = _get_staging_store()
    return store.load(document_id)


@router.get(
    "/{document_id}/validation",
    response_model=QuotationValidationResponse,
)
def get_quotation_validation(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuotationValidationResponse:
    """Retrieve validation errors, warnings, and missing/ambiguous fields."""
    _authorize_staged_doc(db, document_id, current_user)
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


@router.get("", response_model=list[StagedQuotationListItem])
def list_quotation_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StagedQuotationListItem]:
    """List staged quotation documents scoped by RBAC ownership."""
    stmt = select(StagedQuotationDocument).order_by(
        StagedQuotationDocument.created_at.desc()
    )
    if not has_permission(current_user, "quotations:read_all"):
        stmt = stmt.where(StagedQuotationDocument.owner_user_id == current_user.id)
    rows = db.scalars(stmt).all()
    return [
        StagedQuotationListItem(
            document_id=r.document_id,
            original_filename=r.original_filename,
            file_format=r.file_format,  # type: ignore[arg-type]
            status=r.status,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/{document_id}/download")
def download_quotation_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Download the original uploaded quotation file after ownership verification."""
    settings = get_settings()
    doc_row = _authorize_staged_doc(db, document_id, current_user)
    store = _get_staging_store()
    record = store.load(document_id)
    stored_filename = doc_row.stored_filename if doc_row is not None else record.stored_filename
    original_filename = (
        doc_row.original_filename if doc_row is not None else record.stored_filename
    )
    safe_dl_name = Path(original_filename).name.replace('"', "")

    try:
        storage = get_document_storage(settings)
        if not storage.upload_exists(stored_filename):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Uploaded file for document '{document_id}' not found.",
            )
        content = storage.read_upload(stored_filename)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Object storage download failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document object storage is temporarily unavailable.",
        ) from exc

    media_type = (
        "application/pdf"
        if record.file_format == "pdf"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_dl_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{document_id}", response_model=QuotationDeleteResponse)
def delete_quotation_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuotationDeleteResponse:
    """Delete a staged quotation document and its storage objects safely."""
    settings = get_settings()
    doc_row = _authorize_staged_doc(db, document_id, current_user)
    store = _get_staging_store()
    record = store.load(document_id)
    stored_filename = doc_row.stored_filename if doc_row is not None else record.stored_filename

    try:
        storage = get_document_storage(settings)
        storage.delete_upload(stored_filename)
        store.delete(document_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Object storage deletion failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document object storage is temporarily unavailable.",
        ) from exc

    if doc_row is not None:
        db.delete(doc_row)
    record_audit_event(
        db,
        actor_user_id=current_user.id,
        entity_type="staged_quotation_document",
        entity_id=document_id,
        action="quotation_deleted",
    )
    db.commit()
    return QuotationDeleteResponse(
        document_id=document_id,
        deleted=True,
        message="Quotation document and staging metadata deleted.",
    )
