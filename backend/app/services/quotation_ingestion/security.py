"""Security utilities for quotation document uploads and temporary file handling."""

from pathlib import Path
from typing import Literal
import uuid

from fastapi import HTTPException, status


def validate_upload_extension(
    filename: str | None,
    allowed_extensions: tuple[str, ...],
) -> Literal["pdf", "xlsx"]:
    """Validate uploaded filename extension without trusting path components."""
    if not filename or not filename.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a valid filename.",
        )

    # Strip any directory traversal segments before inspecting extension
    base_name = Path(filename).name
    ext = Path(base_name).suffix.lower()
    if ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type '{ext or 'unknown'}'. Allowed: {', '.join(allowed_extensions)}.",
        )
    return "pdf" if ext == ".pdf" else "xlsx"


def validate_file_magic_bytes(content: bytes, file_format: Literal["pdf", "xlsx"]) -> None:
    """Verify file magic bytes match the declared extension."""
    if file_format == "pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted PDF file signature.",
        )
    if file_format == "xlsx" and not content.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted Excel (.xlsx) file signature.",
        )


def enforce_upload_size(size_bytes: int, max_size_bytes: int) -> None:
    """Reject empty or oversized uploads."""
    if size_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if size_bytes > max_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File size ({size_bytes} bytes) exceeds maximum limit ({max_size_bytes} bytes).",
        )


def generate_safe_storage_target(
    upload_dir: Path,
    file_format: Literal["pdf", "xlsx"],
) -> tuple[str, str, Path]:
    """Generate a UUID document_id and safe path confined to upload_dir."""
    document_id = str(uuid.uuid4())
    stored_filename = f"{document_id}.{file_format}"
    upload_dir.mkdir(parents=True, exist_ok=True)
    target_path = safe_resolve_within_dir(upload_dir, stored_filename)
    return document_id, stored_filename, target_path


def safe_resolve_within_dir(base_dir: Path, filename: str) -> Path:
    """Resolve a filename strictly inside base_dir, preventing path traversal."""
    resolved_base = base_dir.resolve()
    candidate = (resolved_base / Path(filename).name).resolve()
    if not candidate.is_relative_to(resolved_base):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file path.",
        )
    return candidate
