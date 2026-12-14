"""File-backed staging store for extracted quotation documents."""

from pathlib import Path

from fastapi import HTTPException, status

from app.schemas.quotation_documents import QuotationExtractionResult
from app.services.quotation_ingestion.security import safe_resolve_within_dir


class QuotationStagingStore:
    """Manages staged quotation extraction results without touching official tables."""

    def __init__(self, staging_dir: str | Path) -> None:
        self.staging_dir = Path(staging_dir)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def save(self, result: QuotationExtractionResult) -> None:
        """Persist a staged extraction result as JSON."""
        target = safe_resolve_within_dir(self.staging_dir, f"{result.document_id}.json")
        target.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    def load(self, document_id: str) -> QuotationExtractionResult:
        """Load a staged extraction result by document_id."""
        # Reject any non-UUID-like traversal characters
        safe_id = Path(document_id).name
        if safe_id != document_id or not safe_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid document_id.",
            )
        target = safe_resolve_within_dir(self.staging_dir, f"{safe_id}.json")
        if not target.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Quotation document '{document_id}' not found in staging.",
            )
        return QuotationExtractionResult.model_validate_json(
            target.read_text(encoding="utf-8")
        )
