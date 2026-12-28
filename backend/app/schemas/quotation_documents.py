"""Pydantic schemas for quotation document ingestion, extraction, and validation."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class ExtractionEvidence(BaseModel):
    """Audit trail linking an extracted field to its source location and confidence."""

    field: str
    source_location: str
    raw_value: str
    confidence: float = Field(ge=0.0, le=1.0)


class ExtractedVendorInfo(BaseModel):
    """Vendor details extracted from a quotation document (missing fields remain None)."""

    vendor_name: str | None = None
    address: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    synthetic_tax_id: str | None = None


class ExtractedQuotationHeader(BaseModel):
    """Quotation header metadata extracted from a document."""

    quotation_number: str | None = None
    quotation_date: date | None = None
    valid_until: date | None = None
    currency: str | None = None
    payment_terms: str | None = None
    delivery_terms: str | None = None
    tax_mode: Literal["exclusive", "inclusive", "unknown"] = "unknown"
    raw_quotation_date: str | None = None
    raw_valid_until: str | None = None


class ExtractedQuotationLineItem(BaseModel):
    """Single line item extracted from a quotation document."""

    line_number: int
    material_name: str | None = None
    brand: str | None = None
    description: str | None = None
    specification: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    discount_pct: Decimal | None = None
    discount_amount: Decimal | None = None
    gst_rate: Decimal | None = None
    line_total: Decimal | None = None
    raw_values: dict[str, Any] = Field(default_factory=dict)


class ExtractedAdditionalCharges(BaseModel):
    """Freight, packaging, taxes, and totals extracted from a quotation."""

    freight: Decimal | None = None
    packaging: Decimal | None = None
    other_charges: Decimal | None = None
    tax_summary: Decimal | None = None
    subtotal: Decimal | None = None
    grand_total: Decimal | None = None
    raw_values: dict[str, Any] = Field(default_factory=dict)


class ValidationIssue(BaseModel):
    """Field-level or financial validation finding."""

    severity: Literal["error", "warning"]
    code: str
    field: str
    message: str
    expected_value: str | None = None
    actual_value: str | None = None


class QuotationUploadResponse(BaseModel):
    """Response returned after securely uploading a quotation document."""

    document_id: str
    status: Literal["uploaded", "draft", "needs_review", "validated", "failed"]
    stored_filename: str
    file_format: Literal["pdf", "xlsx"]
    file_size_bytes: int
    message: str


class QuotationExtractionResult(BaseModel):
    """Full structured extraction and validation payload for a staged quotation."""

    document_id: str
    stored_filename: str
    file_format: Literal["pdf", "xlsx"]
    status: Literal["uploaded", "draft", "needs_review", "validated", "failed"]
    is_scanned_pdf: bool = False
    ocr_used: bool = False
    vendor: ExtractedVendorInfo = Field(default_factory=ExtractedVendorInfo)
    header: ExtractedQuotationHeader = Field(default_factory=ExtractedQuotationHeader)
    line_items: list[ExtractedQuotationLineItem] = Field(default_factory=list)
    charges: ExtractedAdditionalCharges = Field(
        default_factory=ExtractedAdditionalCharges
    )
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    evidence: list[ExtractionEvidence] = Field(default_factory=list)
    raw_audit_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class QuotationValidationResponse(BaseModel):
    """Focused validation summary for a staged quotation document."""

    document_id: str
    status: Literal["uploaded", "draft", "needs_review", "validated", "failed"]
    is_valid: bool
    error_count: int
    warning_count: int
    issues: list[ValidationIssue] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)


class StagedQuotationListItem(BaseModel):
    """Summary metadata for a staged quotation document."""

    document_id: str
    original_filename: str
    file_format: Literal["pdf", "xlsx"]
    status: str
    created_at: datetime


class QuotationDeleteResponse(BaseModel):
    """Confirmation of staged quotation document deletion."""

    document_id: str
    deleted: bool
    message: str
