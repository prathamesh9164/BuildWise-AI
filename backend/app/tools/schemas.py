"""Pydantic v2 input and output schemas for all six procurement tools."""

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.policy_rag import PolicySearchResponse
from app.schemas.quotation_documents import (
    ExtractedAdditionalCharges,
    ExtractedQuotationHeader,
    ExtractedQuotationLineItem,
    ExtractedVendorInfo,
    ExtractionEvidence,
    ValidationIssue,
)

# ---------------------------------------------------------------------------
# Tool 1: calculate_total_cost
# ---------------------------------------------------------------------------


class CostLineItemInput(BaseModel):
    """Input line item for deterministic landed cost calculation."""

    line_number: int = Field(ge=1)
    material_name: str | None = None
    quantity: Decimal = Field(gt=Decimal("0"))
    unit_price: Decimal = Field(ge=Decimal("0"))
    discount_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("100"))
    discount_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    gst_rate: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("100"))


class CostCalculationInput(BaseModel):
    """Input payload for calculate_total_cost."""

    line_items: list[CostLineItemInput] = Field(min_length=1)
    tax_mode: Literal["exclusive", "inclusive"] = "exclusive"
    freight: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    packaging: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    additional_charges: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)


class CostLineItemBreakdown(BaseModel):
    """Calculated monetary breakdown for a single line item."""

    line_number: int
    material_name: str | None = None
    quantity: Decimal
    unit_price: Decimal
    gross_amount: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    gst_rate: Decimal
    gst_amount: Decimal
    line_total: Decimal


class CostCalculationOutput(BaseModel):
    """Complete deterministic cost breakdown."""

    currency: str
    tax_mode: Literal["exclusive", "inclusive"]
    line_items: list[CostLineItemBreakdown]
    subtotal_pretax: Decimal
    total_discount: Decimal
    total_gst: Decimal
    freight: Decimal
    packaging: Decimal
    additional_charges: Decimal
    grand_total: Decimal


# ---------------------------------------------------------------------------
# Tool 2: extract_quotation_data
# ---------------------------------------------------------------------------


class ExtractQuotationDataInput(BaseModel):
    """Input payload for retrieving staged quotation extraction data."""

    document_id: str = Field(min_length=1)


class ExtractQuotationDataOutput(BaseModel):
    """Staged quotation extraction output (never auto-approved as official)."""

    document_id: str
    status: Literal["uploaded", "draft", "needs_review", "validated", "failed"]
    is_approved_official_quotation: bool = False
    requires_manual_review: bool
    vendor: ExtractedVendorInfo
    header: ExtractedQuotationHeader
    line_items: list[ExtractedQuotationLineItem]
    charges: ExtractedAdditionalCharges
    missing_fields: list[str]
    ambiguous_fields: list[str]
    validation_warnings: list[ValidationIssue]
    evidence: list[ExtractionEvidence]


# ---------------------------------------------------------------------------
# Tool 4: validate_specifications
# ---------------------------------------------------------------------------

SpecStatus = Literal["MATCH", "MISMATCH", "PARTIAL_MATCH", "UNKNOWN"]


class SpecPairInput(BaseModel):
    """Explicit requested vs. quoted specification pair."""

    item_label: str = "item"
    requested_unit: str | None = None
    quoted_unit: str | None = None
    requested_specs: dict[str, Any] = Field(default_factory=dict)
    quoted_specs: dict[str, Any] = Field(default_factory=dict)


class ValidateSpecificationsInput(BaseModel):
    """Input for validate_specifications (DB quotation_id or explicit spec pairs)."""

    quotation_id: int | None = None
    items: list[SpecPairInput] | None = None


class AttributeComparisonResult(BaseModel):
    """Comparison outcome for a single specification attribute."""

    attribute: str
    requested_value: Any | None = None
    quoted_value: Any | None = None
    status: SpecStatus


class ItemSpecificationResult(BaseModel):
    """Specification comparison result for one line item."""

    item_label: str
    status: SpecStatus
    matched_attributes: list[str]
    mismatched_attributes: list[str]
    missing_attributes: list[str]
    details: list[AttributeComparisonResult]


class ValidateSpecificationsOutput(BaseModel):
    """Overall specification validation result across items."""

    overall_status: SpecStatus
    quotation_id: int | None = None
    item_results: list[ItemSpecificationResult]


# ---------------------------------------------------------------------------
# Tool 3: compare_vendor_quotes
# ---------------------------------------------------------------------------

EligibilityStatus = Literal["eligible", "ineligible", "requires_manual_review"]


class CompareVendorQuotesInput(BaseModel):
    """Input for compare_vendor_quotes."""

    procurement_request_id: int
    quotation_ids: list[int] | None = None
    as_of_date: date | None = None
    enforce_budget: bool = True


class QuotationComparisonEntry(BaseModel):
    """Structured comparison entry for a single vendor quotation."""

    quotation_id: int
    quotation_number: str
    vendor_id: int
    vendor_name: str
    eligibility_status: EligibilityStatus
    reasons: list[str]
    total_landed_cost: Decimal
    currency: str
    requested_items_count: int
    quoted_items_count: int
    quantity_shortfall_items: list[str]
    specification_status: SpecStatus
    delivery_lead_days: int | None = None
    quotation_date: date
    valid_until: date
    is_expired: bool
    within_budget: bool | None = None
    payment_terms: str | None = None
    missing_information: list[str]


class CompareVendorQuotesOutput(BaseModel):
    """Structured comparison across quotations for a procurement request."""

    procurement_request_id: int
    request_number: str
    estimated_budget: Decimal | None = None
    currency: str
    total_quotations_compared: int
    eligible_count: int
    ineligible_count: int
    manual_review_count: int
    no_suitable_vendor: bool
    quotations: list[QuotationComparisonEntry]


# ---------------------------------------------------------------------------
# Tool 5: check_procurement_policy
# ---------------------------------------------------------------------------

PolicyCheckResult = Literal["PASS", "FAIL", "REVIEW_REQUIRED"]


class CheckProcurementPolicyInput(BaseModel):
    """Input for deterministic procurement policy compliance checks + optional RAG."""

    procurement_request_id: int
    quotation_id: int | None = None
    as_of_date: date | None = None
    policy_question: str | None = None
    top_k: int = Field(default=3, ge=1, le=10)


class PolicyRuleEvaluation(BaseModel):
    """Single deterministic policy rule evaluation."""

    policy_reference: str
    policy_title: str
    applicable_rule: str
    result: PolicyCheckResult
    evidence: str
    requires_approval_or_review: str | None = None


class CheckProcurementPolicyOutput(BaseModel):
    """Aggregated policy compliance report."""

    procurement_request_id: int
    quotation_id: int | None = None
    overall_result: PolicyCheckResult
    evaluation_mode: str = "deterministic_rule_check"
    evaluations: list[PolicyRuleEvaluation]
    retrieved_policy_evidence: PolicySearchResponse | None = None
    interpretation_requires_human_review: bool = False
    interpretation_note: str | None = None


# ---------------------------------------------------------------------------
# Tool 6: evaluate_vendor
# ---------------------------------------------------------------------------


class EvaluateVendorInput(BaseModel):
    """Input for weighted vendor evaluation + hard eligibility check."""

    vendor_id: int
    procurement_request_id: int | None = None
    quotation_id: int | None = None
    as_of_date: date | None = None


class ScoreComponent(BaseModel):
    """Weighted scoring breakdown for one criterion."""

    criterion: str
    weight: Decimal
    raw_score: Decimal
    weighted_contribution: Decimal
    data_used: str
    is_missing_data: bool = False


class EvaluateVendorOutput(BaseModel):
    """Vendor evaluation combining separate hard eligibility and weighted score."""

    vendor_id: int
    vendor_code: str
    vendor_name: str
    is_eligible: bool
    disqualification_reasons: list[str]
    final_weighted_score: Decimal
    components: list[ScoreComponent]
    missing_historical_data: list[str]
