"""Tool 2: Retrieve staged quotation extraction results safely."""

from fastapi import HTTPException

from app.core.config import get_settings
from app.services.quotation_ingestion.staging_store import QuotationStagingStore
from app.tools.exceptions import ToolNotFoundError
from app.tools.schemas import ExtractQuotationDataInput, ExtractQuotationDataOutput


def extract_quotation_data(
    payload: ExtractQuotationDataInput,
    staging_store: QuotationStagingStore | None = None,
) -> ExtractQuotationDataOutput:
    """Retrieve structured extraction data from the quotation staging layer.

    Never treats a staged or unreviewed document as an approved official
    procurement quotation.
    """
    store = staging_store or QuotationStagingStore(get_settings().quotation_staging_dir)
    try:
        staged = store.load(payload.document_id)
    except HTTPException as exc:
        raise ToolNotFoundError(str(exc.detail)) from exc

    requires_review = staged.status != "validated" or bool(
        staged.missing_fields or staged.ambiguous_fields
    )
    return ExtractQuotationDataOutput(
        document_id=staged.document_id,
        status=staged.status,
        is_approved_official_quotation=False,
        requires_manual_review=requires_review,
        vendor=staged.vendor,
        header=staged.header,
        line_items=staged.line_items,
        charges=staged.charges,
        missing_fields=staged.missing_fields,
        ambiguous_fields=staged.ambiguous_fields,
        validation_warnings=staged.validation_issues,
        evidence=staged.evidence,
    )
