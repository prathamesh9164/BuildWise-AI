"""End-to-end extraction and validation pipeline for uploaded quotation documents."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from app.schemas.quotation_documents import QuotationExtractionResult, ValidationIssue
from app.services.quotation_ingestion.excel_extractor import extract_excel_quotation
from app.services.quotation_ingestion.financial_validator import validate_extracted_quotation
from app.services.quotation_ingestion.parser import parse_pdf_quotation_text
from app.services.quotation_ingestion.pdf_extractor import extract_pdf_text


def run_extraction_pipeline(
    document_id: str,
    stored_filename: str,
    file_path: Path,
    file_format: Literal["pdf", "xlsx"],
    enable_ocr_fallback: bool = True,
) -> QuotationExtractionResult:
    """Extract structured data and run deterministic validation on a staged file."""
    is_scanned_pdf = False
    ocr_used = False
    extra_issues: list[ValidationIssue] = []

    if file_format == "pdf":
        pdf_out = extract_pdf_text(file_path, enable_ocr_fallback=enable_ocr_fallback)
        is_scanned_pdf = pdf_out.is_scanned_pdf
        ocr_used = pdf_out.ocr_used
        if pdf_out.ocr_warning:
            extra_issues.append(
                ValidationIssue(
                    severity="warning",
                    code="SCANNED_PDF_OCR_FALLBACK",
                    field="document",
                    message=pdf_out.ocr_warning,
                )
            )
        vendor, header, line_items, charges, evidence = parse_pdf_quotation_text(
            pdf_out.normalized_text
        )
        raw_audit = {
            "page_count": pdf_out.page_count,
            "is_scanned_pdf": pdf_out.is_scanned_pdf,
            "ocr_used": pdf_out.ocr_used,
            "raw_pages": pdf_out.pages_text,
        }
    else:
        vendor, header, line_items, charges, evidence, raw_audit = extract_excel_quotation(
            file_path
        )

    missing_fields, ambiguous_fields, issues = validate_extracted_quotation(
        vendor=vendor,
        header=header,
        line_items=line_items,
        charges=charges,
    )
    all_issues = extra_issues + issues
    has_errors = any(i.severity == "error" for i in all_issues)
    status: Literal["draft", "needs_review", "validated"] = (
        "needs_review" if (has_errors or missing_fields or ambiguous_fields) else "validated"
    )

    return QuotationExtractionResult(
        document_id=document_id,
        stored_filename=stored_filename,
        file_format=file_format,
        status=status,
        is_scanned_pdf=is_scanned_pdf,
        ocr_used=ocr_used,
        vendor=vendor,
        header=header,
        line_items=line_items,
        charges=charges,
        missing_fields=missing_fields,
        ambiguous_fields=ambiguous_fields,
        validation_issues=all_issues,
        evidence=evidence,
        raw_audit_payload=raw_audit,
        created_at=datetime.now(timezone.utc),
    )
