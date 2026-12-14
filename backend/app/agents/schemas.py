"""Structured Pydantic schemas for the Phase 7 multi-agent procurement workflow."""

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.policy_rag import PolicySearchResponse
from app.tools.schemas import (
    CheckProcurementPolicyOutput,
    CompareVendorQuotesOutput,
    CostCalculationOutput,
    EvaluateVendorOutput,
    ExtractQuotationDataOutput,
    ValidateSpecificationsOutput,
)

WorkflowStatus = Literal[
    "COMPLETED",
    "NEEDS_CLARIFICATION",
    "NEEDS_MANUAL_REVIEW",
    "NO_SUITABLE_VENDOR",
    "FAILED",
]


class RequestedMaterialItem(BaseModel):
    """Single material requirement extracted from natural language or DB PR."""

    material_name: str
    quantity: Decimal | None = None
    unit: str | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)


class ProcurementRequirement(BaseModel):
    """Structured procurement requirement produced by the Requirement Agent."""

    mode: Literal["existing_pr", "exploratory_nl"]
    procurement_request_id: int | None = None
    project_context: str | None = None
    items: list[RequestedMaterialItem] = Field(default_factory=list)
    budget_amount: Decimal | None = None
    currency: str = "INR"
    delivery_deadline: date | None = None
    missing_or_ambiguous_fields: list[str] = Field(default_factory=list)
    is_sufficient_to_proceed: bool = True


class AgentExecutionStatus(BaseModel):
    """Observability record for a single agent node execution."""

    agent_name: str
    status: Literal["completed", "skipped", "failed", "retried"]
    duration_ms: float
    tool_calls: list[str] = Field(default_factory=list)
    summary: str
    error: str | None = None


class QuotationEvidence(BaseModel):
    """Structured quotation evidence collected by the Quotation Agent."""

    quotation_comparison: CompareVendorQuotesOutput | None = None
    staged_quotations: list[ExtractQuotationDataOutput] = Field(default_factory=list)
    cost_breakdowns: list[CostCalculationOutput] = Field(default_factory=list)
    specification_checks: list[ValidateSpecificationsOutput] = Field(default_factory=list)
    has_quotations: bool = False
    warnings: list[str] = Field(default_factory=list)


class PolicyEvidence(BaseModel):
    """Combined deterministic policy checks and RAG evidence."""

    deterministic_checks: CheckProcurementPolicyOutput | None = None
    rag_evidence: PolicySearchResponse | None = None
    has_sufficient_policy_evidence: bool = True
    requires_human_review: bool = False
    warnings: list[str] = Field(default_factory=list)


class VendorEvaluation(BaseModel):
    """Structured evaluation for one vendor."""

    evaluation: EvaluateVendorOutput


class VendorComparison(BaseModel):
    """Aggregated vendor comparison summary."""

    comparison: CompareVendorQuotesOutput | None = None
    eligible_vendor_ids: list[int] = Field(default_factory=list)
    disqualified_vendor_ids: list[int] = Field(default_factory=list)
    manual_review_vendor_ids: list[int] = Field(default_factory=list)


class ProcurementDecision(BaseModel):
    """Final non-binding procurement recommendation produced by Decision Agent."""

    outcome: WorkflowStatus
    recommended_vendor_id: int | None = None
    recommended_vendor_name: str | None = None
    recommended_quotation_id: int | None = None
    recommended_total_cost: Decimal | None = None
    currency: str = "INR"
    ranked_eligible_vendors: list[dict[str, Any]] = Field(default_factory=list)
    disqualified_vendors: list[dict[str, Any]] = Field(default_factory=list)
    rationale: str
    requires_human_approval: bool = True
    auto_po_created: bool = False


class ProcurementAnalyzeRequest(BaseModel):
    """API request payload for POST /api/v1/procurement/analyze."""

    natural_language_request: str = Field(min_length=3)
    procurement_request_id: int | None = None
    quotation_document_ids: list[str] = Field(default_factory=list)
    project_context: str | None = None
    thread_id: str | None = None
    as_of_date: date | None = None


class ProcurementWorkflowResponse(BaseModel):
    """Structured response returned by POST /api/v1/procurement/analyze."""

    thread_id: str
    workflow_status: WorkflowStatus
    parsed_requirements: ProcurementRequirement | None = None
    vendor_comparison: VendorComparison | None = None
    cost_breakdown: list[CostCalculationOutput] = Field(default_factory=list)
    policy_evidence: PolicyEvidence | None = None
    vendor_scores: list[VendorEvaluation] = Field(default_factory=list)
    eligibility_results: dict[str, Any] = Field(default_factory=dict)
    recommendation: ProcurementDecision | None = None
    explanation: str
    warnings: list[str] = Field(default_factory=list)
    agent_execution_summary: list[AgentExecutionStatus] = Field(default_factory=list)


class LLMHealthResponse(BaseModel):
    """Health check response for configured LLM provider (never exposes keys)."""

    status: Literal["ok", "misconfigured"]
    provider: str
    model: str
    model_supported: bool
    api_key_configured: bool
    detail: str | None = None
