"""Specialized LangGraph agent nodes for the BuildWise AI procurement workflow."""

from datetime import date
from decimal import Decimal
import logging
import re
import time
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.agents.langchain_tools import build_procurement_tools
from app.agents.schemas import (
    AgentExecutionStatus,
    PolicyEvidence,
    ProcurementDecision,
    ProcurementRequirement,
    QuotationEvidence,
    RequestedMaterialItem,
    VendorComparison,
    VendorEvaluation,
)
from app.agents.state import ProcurementGraphState
from app.models.procurement import ProcurementRequest, ProcurementRequestItem
from app.models.quotations import Quotation
from app.schemas.policy_rag import PolicySearchRequest, PolicySearchResponse
from app.services.policy_rag.retrieval import retrieve_policies
from app.services.quotation_ingestion.staging_store import QuotationStagingStore
from app.tools.comparison_tools import compare_vendor_quotes
from app.tools.cost_calculator import calculate_total_cost
from app.tools.exceptions import ToolError
from app.tools.policy_tools import check_procurement_policy
from app.tools.quotation_tools import extract_quotation_data
from app.tools.schemas import (
    CheckProcurementPolicyInput,
    CompareVendorQuotesInput,
    CostCalculationInput,
    CostLineItemInput,
    EvaluateVendorInput,
    ExtractQuotationDataInput,
    ValidateSpecificationsInput,
)
from app.tools.specification_tools import validate_specifications
from app.tools.vendor_tools import evaluate_vendor

logger = logging.getLogger(__name__)


def _append_trace(
    state: ProcurementGraphState,
    entry: AgentExecutionStatus,
) -> list[AgentExecutionStatus]:
    trace = list(state.get("agent_trace") or [])
    trace.append(entry)
    return trace


def _parse_nl_requirement_deterministic(
    user_request: str,
    project_context: str | None,
) -> ProcurementRequirement:
    """Deterministic fallback parser when no live/mocked LLM is provided."""
    text = user_request.strip()
    missing: list[str] = []

    # Extract quantity + unit patterns like "200 bags", "15 mt", "500 sqm"
    qty_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(bags?|mt|metric tons?|tons?|sqm|cbm|units?|sheets?|rolls?|coils?)\b",
        text,
        flags=re.IGNORECASE,
    )
    qty = Decimal(qty_match.group(1)) if qty_match else None
    unit = qty_match.group(2).lower() if qty_match else None

    budget_match = re.search(
        r"(?:budget|under|max|within)\s*(?:inr|rs\.?)?\s*([\d,]+(?:\.\d+)?)",
        text,
        flags=re.IGNORECASE,
    )
    budget = Decimal(budget_match.group(1).replace(",", "")) if budget_match else None

    material_keywords = [
        "cement",
        "rebar",
        "steel",
        "aggregate",
        "sand",
        "brick",
        "aac block",
        "tile",
        "pipe",
        "cable",
        "paint",
        "plywood",
        "roofing",
    ]
    found_materials = [kw for kw in material_keywords if kw in text.lower()]

    items: list[RequestedMaterialItem] = []
    for mat in found_materials:
        items.append(RequestedMaterialItem(material_name=mat, quantity=qty, unit=unit))

    if not items:
        missing.append("material_names")
    if qty is None:
        missing.append("quantities_and_units")

    sufficient = len(items) > 0 and qty is not None
    return ProcurementRequirement(
        mode="exploratory_nl",
        procurement_request_id=None,
        project_context=project_context,
        items=items,
        budget_amount=budget,
        currency="INR",
        missing_or_ambiguous_fields=missing,
        is_sufficient_to_proceed=sufficient,
    )


class ProcurementAgentNodes:
    """Container binding DB session, Qdrant, staging store, and optional LLM."""

    def __init__(
        self,
        session: Session,
        qdrant_client: QdrantClient,
        staging_store: QuotationStagingStore | None = None,
        llm: BaseChatModel | None = None,
        qdrant_collection: str | None = None,
        max_llm_retries: int = 1,
    ) -> None:
        self.session = session
        self.qdrant_client = qdrant_client
        self.staging_store = staging_store
        self.llm = llm
        self.qdrant_collection = qdrant_collection
        self.max_llm_retries = max_llm_retries
        self.lc_tools = build_procurement_tools(session)

    def supervisor_node(self, state: ProcurementGraphState) -> dict[str, Any]:
        """Coordinate workflow routing, iteration limits, and terminal status."""
        t0 = time.perf_counter()
        iteration = int(state.get("iteration_count") or 0) + 1
        max_iter = int(state.get("max_iterations") or 12)

        if iteration > max_iter:
            entry = AgentExecutionStatus(
                agent_name="supervisor",
                status="failed",
                duration_ms=(time.perf_counter() - t0) * 1000,
                summary="Maximum graph iterations exceeded.",
                error="MAX_ITERATIONS_EXCEEDED",
            )
            return {
                "iteration_count": iteration,
                "workflow_status": "FAILED",
                "explanation": "Workflow stopped after reaching maximum iteration limit.",
                "next_node": "__end__",
                "agent_trace": _append_trace(state, entry),
            }

        if state.get("errors"):
            entry = AgentExecutionStatus(
                agent_name="supervisor",
                status="failed",
                duration_ms=(time.perf_counter() - t0) * 1000,
                summary="Terminating due to workflow execution error.",
                error="; ".join(state["errors"]),
            )
            return {
                "iteration_count": iteration,
                "workflow_status": state.get("workflow_status") or "FAILED",
                "explanation": state.get("explanation") or "; ".join(state["errors"]),
                "next_node": "__end__",
                "agent_trace": _append_trace(state, entry),
            }

        req = state.get("parsed_requirements")
        if req is None:
            next_node = "requirement_agent"
            summary = "Routing to Requirement Agent to parse procurement objective."
        elif not req.is_sufficient_to_proceed:
            entry = AgentExecutionStatus(
                agent_name="supervisor",
                status="completed",
                duration_ms=(time.perf_counter() - t0) * 1000,
                summary="Insufficient procurement requirements; requesting clarification.",
            )
            return {
                "iteration_count": iteration,
                "workflow_status": "NEEDS_CLARIFICATION",
                "explanation": (
                    "Procurement request is missing required details: "
                    + ", ".join(req.missing_or_ambiguous_fields)
                ),
                "next_node": "__end__",
                "agent_trace": _append_trace(state, entry),
            }
        elif state.get("quotation_evidence") is None:
            next_node = "quotation_agent"
            summary = "Routing to Quotation Agent to gather and validate quotations."
        elif state.get("policy_evidence") is None:
            next_node = "compliance_agent"
            summary = "Routing to Compliance Agent for policy RAG and rule checks."
        elif state.get("vendor_evaluations") is None:
            next_node = "vendor_evaluation_agent"
            summary = "Routing to Vendor Evaluation Agent for scoring and eligibility."
        elif state.get("decision") is None:
            next_node = "decision_agent"
            summary = "Routing to Decision Agent to aggregate evidence and rank vendors."
        else:
            next_node = "__end__"
            summary = f"Workflow complete with status={state.get('workflow_status')}."

        entry = AgentExecutionStatus(
            agent_name="supervisor",
            status="completed",
            duration_ms=(time.perf_counter() - t0) * 1000,
            summary=summary,
        )
        return {
            "iteration_count": iteration,
            "next_node": next_node,
            "agent_trace": _append_trace(state, entry),
        }

    def requirement_agent_node(self, state: ProcurementGraphState) -> dict[str, Any]:
        """Parse either an existing DB ProcurementRequest or natural-language request."""
        t0 = time.perf_counter()
        pr_id = state.get("procurement_request_id")
        user_req = state.get("user_request", "")
        proj_ctx = state.get("project_context")
        warnings = list(state.get("warnings") or [])

        if pr_id is not None:
            pr = self.session.scalar(
                select(ProcurementRequest)
                .options(
                    joinedload(ProcurementRequest.items).joinedload(
                        ProcurementRequestItem.material
                    ),
                    joinedload(ProcurementRequest.project),
                )
                .where(ProcurementRequest.id == pr_id)
            )
            if pr is None:
                entry = AgentExecutionStatus(
                    agent_name="requirement_agent",
                    status="failed",
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    summary=f"ProcurementRequest {pr_id} not found.",
                    error=f"ProcurementRequest {pr_id} does not exist.",
                )
                return {
                    "errors": [f"ProcurementRequest {pr_id} does not exist."],
                    "workflow_status": "FAILED",
                    "explanation": f"ProcurementRequest {pr_id} was not found in the database.",
                    "agent_trace": _append_trace(state, entry),
                }

            items = [
                RequestedMaterialItem(
                    material_name=it.material.name if it.material else f"Material-{it.material_id}",
                    quantity=it.quantity,
                    unit=it.unit_of_measure,
                    specifications=dict(it.specifications or {}),
                )
                for it in pr.items
            ]
            missing = [] if items else ["procurement_request_items"]
            req = ProcurementRequirement(
                mode="existing_pr",
                procurement_request_id=pr.id,
                project_context=proj_ctx or f"{pr.project.project_code} - {pr.project.name}",
                items=items,
                budget_amount=pr.estimated_budget,
                currency=pr.currency,
                delivery_deadline=pr.required_by_date,
                missing_or_ambiguous_fields=missing,
                is_sufficient_to_proceed=len(items) > 0,
            )
        else:
            req = None
            if self.llm is not None:
                # Controlled retry on LLM structured output
                structured_llm = self.llm.with_structured_output(ProcurementRequirement)
                for attempt in range(self.max_llm_retries + 1):
                    try:
                        parsed = structured_llm.invoke(
                            [
                                SystemMessage(
                                    content=(
                                        "Extract construction procurement requirements. "
                                        "Set mode='exploratory_nl' and procurement_request_id=None. "
                                        "Never invent missing quantities, materials, or budgets; "
                                        "list missing fields in missing_or_ambiguous_fields and set "
                                        "is_sufficient_to_proceed=False if material or quantity is missing."
                                    )
                                ),
                                HumanMessage(content=user_req),
                            ]
                        )
                        if isinstance(parsed, ProcurementRequirement):
                            req = parsed
                            req.procurement_request_id = None
                            req.mode = "exploratory_nl"
                            break
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Requirement LLM attempt %d failed: %s", attempt + 1, type(exc).__name__)
                        if attempt == self.max_llm_retries:
                            warnings.append(
                                "LLM structured extraction failed; used deterministic requirement parser."
                            )
            if req is None:
                req = _parse_nl_requirement_deterministic(user_req, proj_ctx)

        entry = AgentExecutionStatus(
            agent_name="requirement_agent",
            status="completed",
            duration_ms=(time.perf_counter() - t0) * 1000,
            summary=(
                f"Parsed {len(req.items)} item(s), mode={req.mode}, "
                f"sufficient={req.is_sufficient_to_proceed}."
            ),
        )
        return {
            "parsed_requirements": req,
            "warnings": warnings,
            "agent_trace": _append_trace(state, entry),
        }

    def quotation_agent_node(self, state: ProcurementGraphState) -> dict[str, Any]:
        """Gather DB and staged quotations, run cost and specification tools."""
        t0 = time.perf_counter()
        req = state["parsed_requirements"]
        eval_date = state.get("as_of_date") or date.today()
        staged_ids = state.get("quotation_document_ids") or []
        tool_calls: list[str] = []
        warnings = list(state.get("warnings") or [])

        staged_results = []
        for doc_id in staged_ids:
            try:
                tool_calls.append("extract_quotation_data")
                staged = extract_quotation_data(
                    ExtractQuotationDataInput(document_id=doc_id),
                    staging_store=self.staging_store,
                )
                staged_results.append(staged)
                if staged.requires_manual_review:
                    warnings.append(
                        f"Staged document {doc_id} requires manual review (status={staged.status})."
                    )
            except ToolError as exc:
                warnings.append(f"Staged document {doc_id}: {exc}")

        comparison = None
        cost_breakdowns = []
        spec_checks = []

        if req and req.procurement_request_id is not None:
            try:
                tool_calls.append("compare_vendor_quotes")
                comparison = compare_vendor_quotes(
                    CompareVendorQuotesInput(
                        procurement_request_id=req.procurement_request_id,
                        as_of_date=eval_date,
                        enforce_budget=True,
                    ),
                    session=self.session,
                )

                # Calculate deterministic cost breakdown and spec validation per quote
                quotes = list(
                    self.session.scalars(
                        select(Quotation)
                        .options(joinedload(Quotation.items))
                        .where(Quotation.procurement_request_id == req.procurement_request_id)
                    )
                    .unique()
                    .all()
                )
                for q in quotes:
                    if q.items:
                        tool_calls.append("calculate_total_cost")
                        cost_items = [
                            CostLineItemInput(
                                line_number=idx + 1,
                                quantity=qi.quantity,
                                unit_price=qi.unit_price,
                                gst_rate=Decimal("0"),
                            )
                            for idx, qi in enumerate(q.items)
                        ]
                        cost_breakdowns.append(
                            calculate_total_cost(
                                CostCalculationInput(
                                    line_items=cost_items,
                                    tax_mode="exclusive",
                                    freight=q.shipping_amount,
                                    additional_charges=q.tax_amount,
                                    currency=q.currency,
                                )
                            )
                        )
                    tool_calls.append("validate_specifications")
                    spec_checks.append(
                        validate_specifications(
                            ValidateSpecificationsInput(quotation_id=q.id),
                            session=self.session,
                        )
                    )
            except ToolError as exc:
                entry = AgentExecutionStatus(
                    agent_name="quotation_agent",
                    status="failed",
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    tool_calls=tool_calls,
                    summary="Tool execution failed during quotation analysis.",
                    error=str(exc),
                )
                return {
                    "errors": [str(exc)],
                    "workflow_status": "FAILED",
                    "agent_trace": _append_trace(state, entry),
                }

        has_quotes = bool(
            (comparison and comparison.total_quotations_compared > 0) or staged_results
        )
        if not has_quotes:
            warnings.append("No quotations found for the procurement request.")

        evidence = QuotationEvidence(
            quotation_comparison=comparison,
            staged_quotations=staged_results,
            cost_breakdowns=cost_breakdowns,
            specification_checks=spec_checks,
            has_quotations=has_quotes,
            warnings=warnings,
        )
        entry = AgentExecutionStatus(
            agent_name="quotation_agent",
            status="completed",
            duration_ms=(time.perf_counter() - t0) * 1000,
            tool_calls=tool_calls,
            summary=(
                f"Compared {comparison.total_quotations_compared if comparison else 0} DB quote(s) "
                f"and {len(staged_results)} staged document(s)."
            ),
        )
        return {
            "quotation_evidence": evidence,
            "cost_breakdown": cost_breakdowns,
            "specification_results": spec_checks,
            "warnings": warnings,
            "agent_trace": _append_trace(state, entry),
        }

    def compliance_agent_node(self, state: ProcurementGraphState) -> dict[str, Any]:
        """Run deterministic policy checks and Qdrant RAG policy retrieval."""
        t0 = time.perf_counter()
        req = state["parsed_requirements"]
        q_ev = state.get("quotation_evidence")
        eval_date = state.get("as_of_date") or date.today()
        tool_calls: list[str] = []
        warnings = list(state.get("warnings") or [])

        det_checks = None
        if req and req.procurement_request_id is not None:
            # Pick best/first eligible quote if available for quote-level policy checks
            target_qid = None
            if q_ev and q_ev.quotation_comparison and q_ev.quotation_comparison.quotations:
                eligible_q = next(
                    (
                        q
                        for q in q_ev.quotation_comparison.quotations
                        if q.eligibility_status == "eligible"
                    ),
                    None,
                )
                target_qid = (
                    eligible_q.quotation_id
                    if eligible_q
                    else q_ev.quotation_comparison.quotations[0].quotation_id
                )

            tool_calls.append("check_procurement_policy")
            det_checks = check_procurement_policy(
                CheckProcurementPolicyInput(
                    procurement_request_id=req.procurement_request_id,
                    quotation_id=target_qid,
                    as_of_date=eval_date,
                ),
                session=self.session,
            )

        rag_resp: PolicySearchResponse | None = None
        try:
            rag_query = (
                f"Procurement approval, vendor compliance, budget, and quotation validity rules for: "
                f"{state.get('user_request', '')}"
            )
            rag_resp = retrieve_policies(
                session=self.session,
                qdrant_client=self.qdrant_client,
                collection_name=self.qdrant_collection,
                request=PolicySearchRequest(
                    query=rag_query,
                    procurement_context=(
                        f"budget={req.budget_amount}" if req and req.budget_amount else None
                    ),
                    top_k=4,
                    mode="current",
                ),
                as_of_date=eval_date,
            )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Policy RAG retrieval unavailable: {type(exc).__name__}.")

        has_rag = bool(rag_resp and rag_resp.has_relevant_evidence)
        if not has_rag:
            warnings.append(
                "No relevant policy evidence retrieved from Qdrant; manual policy review required."
            )

        requires_review = (
            not has_rag
            or (det_checks is not None and det_checks.overall_result != "PASS")
        )
        policy_ev = PolicyEvidence(
            deterministic_checks=det_checks,
            rag_evidence=rag_resp,
            has_sufficient_policy_evidence=has_rag,
            requires_human_review=requires_review,
            warnings=warnings,
        )
        entry = AgentExecutionStatus(
            agent_name="compliance_agent",
            status="completed",
            duration_ms=(time.perf_counter() - t0) * 1000,
            tool_calls=tool_calls,
            summary=(
                f"Deterministic policy={det_checks.overall_result if det_checks else 'N/A'}, "
                f"RAG chunks={len(rag_resp.results) if rag_resp else 0}."
            ),
        )
        return {
            "policy_evidence": policy_ev,
            "warnings": warnings,
            "agent_trace": _append_trace(state, entry),
        }

    def vendor_evaluation_agent_node(self, state: ProcurementGraphState) -> dict[str, Any]:
        """Evaluate every candidate vendor using the existing evaluate_vendor tool."""
        t0 = time.perf_counter()
        req = state["parsed_requirements"]
        q_ev = state.get("quotation_evidence")
        eval_date = state.get("as_of_date") or date.today()
        tool_calls: list[str] = []
        evaluations: list[VendorEvaluation] = []
        warnings = list(state.get("warnings") or [])

        eligible_ids: list[int] = []
        disqualified_ids: list[int] = []
        review_ids: list[int] = []

        if q_ev and q_ev.quotation_comparison:
            for q_entry in q_ev.quotation_comparison.quotations:
                tool_calls.append("evaluate_vendor")
                ev = evaluate_vendor(
                    EvaluateVendorInput(
                        vendor_id=q_entry.vendor_id,
                        procurement_request_id=req.procurement_request_id if req else None,
                        quotation_id=q_entry.quotation_id,
                        as_of_date=eval_date,
                    ),
                    session=self.session,
                )
                evaluations.append(VendorEvaluation(evaluation=ev))
                if ev.missing_historical_data:
                    warnings.append(
                        f"Vendor {ev.vendor_code} missing historical data: "
                        + ", ".join(ev.missing_historical_data)
                    )

                if q_entry.eligibility_status == "ineligible" or not ev.is_eligible:
                    disqualified_ids.append(q_entry.vendor_id)
                elif q_entry.eligibility_status == "requires_manual_review":
                    review_ids.append(q_entry.vendor_id)
                else:
                    eligible_ids.append(q_entry.vendor_id)

        comparison_summary = VendorComparison(
            comparison=q_ev.quotation_comparison if q_ev else None,
            eligible_vendor_ids=eligible_ids,
            disqualified_vendor_ids=disqualified_ids,
            manual_review_vendor_ids=review_ids,
        )
        entry = AgentExecutionStatus(
            agent_name="vendor_evaluation_agent",
            status="completed",
            duration_ms=(time.perf_counter() - t0) * 1000,
            tool_calls=tool_calls,
            summary=(
                f"Evaluated {len(evaluations)} vendor(s): "
                f"eligible={len(eligible_ids)}, review={len(review_ids)}, "
                f"disqualified={len(disqualified_ids)}."
            ),
        )
        return {
            "vendor_evaluations": evaluations,
            "vendor_comparison": comparison_summary,
            "warnings": warnings,
            "agent_trace": _append_trace(state, entry),
        }

    def decision_agent_node(self, state: ProcurementGraphState) -> dict[str, Any]:
        """Aggregate all structured results and produce a non-binding decision."""
        t0 = time.perf_counter()
        req = state.get("parsed_requirements")
        q_ev = state.get("quotation_evidence")
        p_ev = state.get("policy_evidence")
        v_evals = state.get("vendor_evaluations") or []
        v_cmp = state.get("vendor_comparison")

        eval_by_vendor = {ve.evaluation.vendor_id: ve.evaluation for ve in v_evals}
        eligible_ranked: list[dict[str, Any]] = []
        disqualified: list[dict[str, Any]] = []
        review_candidates: list[dict[str, Any]] = []

        if q_ev and q_ev.quotation_comparison:
            for q_entry in q_ev.quotation_comparison.quotations:
                ev = eval_by_vendor.get(q_entry.vendor_id)
                score = ev.final_weighted_score if ev else Decimal("0.00")
                reasons = list(q_entry.reasons)
                if ev and not ev.is_eligible:
                    reasons.extend(ev.disqualification_reasons)

                row = {
                    "vendor_id": q_entry.vendor_id,
                    "vendor_name": q_entry.vendor_name,
                    "quotation_id": q_entry.quotation_id,
                    "quotation_number": q_entry.quotation_number,
                    "total_landed_cost": str(q_entry.total_landed_cost),
                    "weighted_score": str(score),
                    "eligibility_status": q_entry.eligibility_status,
                    "reasons": reasons,
                }

                if q_entry.eligibility_status == "ineligible" or (ev and not ev.is_eligible):
                    disqualified.append(row)
                elif q_entry.eligibility_status == "requires_manual_review":
                    review_candidates.append(row)
                else:
                    eligible_ranked.append(row)

        eligible_ranked.sort(
            key=lambda r: (-Decimal(r["weighted_score"]), Decimal(r["total_landed_cost"]))
        )

        # Determine workflow status strictly from safeguards
        staged_needs_review = bool(
            q_ev and any(s.requires_manual_review for s in q_ev.staged_quotations)
        )
        policy_fail = bool(
            p_ev and p_ev.deterministic_checks and p_ev.deterministic_checks.overall_result == "FAIL"
        )
        policy_review = bool(p_ev and p_ev.requires_human_review)

        if not eligible_ranked and review_candidates:
            outcome = "NEEDS_MANUAL_REVIEW"
            rationale = (
                "No fully eligible quotation found; incomplete or missing-specification "
                "quotations require manual engineering/commercial review."
            )
        elif not eligible_ranked:
            outcome = "NO_SUITABLE_VENDOR"
            rationale = (
                "No suitable vendor qualified after applying mandatory specification, "
                "validity, budget, and compliance eligibility safeguards."
            )
        elif staged_needs_review or policy_fail or policy_review:
            outcome = "NEEDS_MANUAL_REVIEW"
            rationale = (
                f"Top eligible vendor is {eligible_ranked[0]['vendor_name']} "
                f"(score={eligible_ranked[0]['weighted_score']}), but policy/staged checks "
                "require human review before approval."
            )
        else:
            outcome = "COMPLETED"
            top = eligible_ranked[0]
            rationale = (
                f"Recommended {top['vendor_name']} (Quotation {top['quotation_number']}, "
                f"landed cost {top['total_landed_cost']} {req.currency if req else 'INR'}, "
                f"weighted score {top['weighted_score']}/100). All mandatory safeguards passed; "
                "human approval required before issuing a purchase order."
            )

        top_rec = eligible_ranked[0] if eligible_ranked else None
        decision = ProcurementDecision(
            outcome=outcome,  # type: ignore[arg-type]
            recommended_vendor_id=top_rec["vendor_id"] if top_rec else None,
            recommended_vendor_name=top_rec["vendor_name"] if top_rec else None,
            recommended_quotation_id=top_rec["quotation_id"] if top_rec else None,
            recommended_total_cost=(
                Decimal(top_rec["total_landed_cost"]) if top_rec else None
            ),
            currency=req.currency if req else "INR",
            ranked_eligible_vendors=eligible_ranked,
            disqualified_vendors=disqualified,
            rationale=rationale,
            requires_human_approval=True,
            auto_po_created=False,
        )

        entry = AgentExecutionStatus(
            agent_name="decision_agent",
            status="completed",
            duration_ms=(time.perf_counter() - t0) * 1000,
            summary=f"Decision outcome={outcome}, eligible={len(eligible_ranked)}, disqualified={len(disqualified)}.",
        )
        return {
            "decision": decision,
            "workflow_status": outcome,
            "explanation": rationale,
            "agent_trace": _append_trace(state, entry),
        }
