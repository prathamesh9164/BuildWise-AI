"""Typed LangGraph state definition for the multi-agent procurement workflow."""

from datetime import date
from typing import TypedDict

from app.agents.schemas import (
    AgentExecutionStatus,
    PolicyEvidence,
    ProcurementDecision,
    ProcurementRequirement,
    QuotationEvidence,
    VendorComparison,
    VendorEvaluation,
    WorkflowStatus,
)
from app.tools.schemas import CostCalculationOutput, ValidateSpecificationsOutput


class ProcurementGraphState(TypedDict, total=False):
    """Shared state passed across LangGraph supervisor and specialized agent nodes."""

    thread_id: str
    user_request: str
    procurement_request_id: int | None
    quotation_document_ids: list[str]
    project_context: str | None
    as_of_date: date | None

    parsed_requirements: ProcurementRequirement | None
    quotation_evidence: QuotationEvidence | None
    cost_breakdown: list[CostCalculationOutput]
    specification_results: list[ValidateSpecificationsOutput]
    policy_evidence: PolicyEvidence | None
    vendor_evaluations: list[VendorEvaluation]
    vendor_comparison: VendorComparison | None
    decision: ProcurementDecision | None

    workflow_status: WorkflowStatus
    explanation: str
    warnings: list[str]
    errors: list[str]
    agent_trace: list[AgentExecutionStatus]

    next_node: str
    iteration_count: int
    retry_count: int
    max_iterations: int
