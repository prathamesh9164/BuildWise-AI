"""Staging store for extracted quotation documents backed by DocumentStorageBackend."""

from pathlib import Path

from fastapi import HTTPException, status

from app.schemas.quotation_documents import QuotationExtractionResult
from app.services.quotation_ingestion.storage import (
    DocumentStorageBackend,
    LocalDocumentStorage,
)


class QuotationStagingStore:
    """Manages staged quotation extraction results without touching official tables."""

    def __init__(
        self,
        staging_dir: str | Path,
        storage: DocumentStorageBackend | None = None,
    ) -> None:
        self.staging_dir = Path(staging_dir)
        self._storage: DocumentStorageBackend = storage or LocalDocumentStorage(
            upload_dir=self.staging_dir.parent / "quotation_uploads",
            staging_dir=self.staging_dir,
        )

    def save(self, result: QuotationExtractionResult) -> None:
        """Persist a staged extraction result as JSON."""
        self._storage.save_staging_json(
            result.document_id, result.model_dump_json(indent=2)
        )

    def load(self, document_id: str) -> QuotationExtractionResult:
        """Load a staged extraction result by document_id."""
        safe_id = Path(document_id).name
        if safe_id != document_id or not safe_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid document_id.",
            )
        raw = self._storage.load_staging_json(safe_id)
        if raw is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Quotation document '{document_id}' not found in staging.",
            )
        return QuotationExtractionResult.model_validate_json(raw)

    def delete(self, document_id: str) -> bool:
        """Delete staged extraction JSON by document_id."""
        safe_id = Path(document_id).name
        if safe_id != document_id or not safe_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid document_id.",
            )
        return self._storage.delete_staging_json(safe_id)
