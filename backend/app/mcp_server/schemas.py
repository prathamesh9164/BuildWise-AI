"""Pydantic schemas for MCP tool inputs and outputs reusing Phases 5-7 models."""

from datetime import date

from pydantic import BaseModel, Field

from app.agents.schemas import ProcurementAnalyzeRequest, ProcurementWorkflowResponse
from app.schemas.policy_rag import PolicySearchRequest, PolicySearchResponse
from app.tools.schemas import (
    CheckProcurementPolicyInput,
    CheckProcurementPolicyOutput,
    CompareVendorQuotesInput,
    CompareVendorQuotesOutput,
    CostCalculationInput,
    CostCalculationOutput,
    EvaluateVendorInput,
    EvaluateVendorOutput,
    ValidateSpecificationsInput,
    ValidateSpecificationsOutput,
)


class MCPSearchPoliciesInput(BaseModel):
    """Input schema for MCP search_procurement_policies tool."""

    query: str = Field(min_length=2, description="Natural-language policy question.")
    procurement_context: str | None = Field(
        default=None, description="Optional procurement context (e.g., budget, material)."
    )
    top_k: int = Field(default=5, ge=1, le=20)
    mode: str = Field(
        default="current",
        description="Policy retrieval mode: 'current' (default) or 'historical'.",
    )
    as_of_date: date | None = None


__all__ = [
    "CheckProcurementPolicyInput",
    "CheckProcurementPolicyOutput",
    "CompareVendorQuotesInput",
    "CompareVendorQuotesOutput",
    "CostCalculationInput",
    "CostCalculationOutput",
    "EvaluateVendorInput",
    "EvaluateVendorOutput",
    "MCPSearchPoliciesInput",
    "PolicySearchRequest",
    "PolicySearchResponse",
    "ProcurementAnalyzeRequest",
    "ProcurementWorkflowResponse",
    "ValidateSpecificationsInput",
    "ValidateSpecificationsOutput",
]
