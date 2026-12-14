"""Tool 5: Deterministic procurement policy compliance checker."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models.procurement import ProcurementRequest
from app.models.quotations import Quotation
from app.models.vendors import Vendor
from app.schemas.policy_rag import PolicySearchRequest, PolicySearchResponse
from app.services.policy_rag.qdrant_store import get_qdrant_client
from app.services.policy_rag.retrieval import retrieve_policies
from app.services.validation import get_effective_policies
from app.tools.exceptions import ToolDatabaseError, ToolNotFoundError
from app.tools.schemas import (
    CheckProcurementPolicyInput,
    CheckProcurementPolicyOutput,
    PolicyCheckResult,
    PolicyRuleEvaluation,
)


def check_procurement_policy(
    payload: CheckProcurementPolicyInput,
    session: Session,
) -> CheckProcurementPolicyOutput:
    """Evaluate deterministic procurement policy rules against DB records."""
    eval_date = payload.as_of_date or date.today()

    try:
        pr = session.scalar(
            select(ProcurementRequest)
            .options(joinedload(ProcurementRequest.items), joinedload(ProcurementRequest.quotations))
            .where(ProcurementRequest.id == payload.procurement_request_id)
        )
    except SQLAlchemyError as exc:
        raise ToolDatabaseError("Database error loading procurement request.") from exc

    if pr is None:
        raise ToolNotFoundError(
            f"ProcurementRequest {payload.procurement_request_id} not found."
        )

    quotation: Quotation | None = None
    vendor: Vendor | None = None
    if payload.quotation_id is not None:
        try:
            quotation = session.scalar(
                select(Quotation)
                .options(
                    joinedload(Quotation.vendor).joinedload(Vendor.documents),
                    joinedload(Quotation.items),
                )
                .where(
                    Quotation.id == payload.quotation_id,
                    Quotation.procurement_request_id == pr.id,
                )
            )
        except SQLAlchemyError as exc:
            raise ToolDatabaseError("Database error loading quotation.") from exc

        if quotation is None:
            raise ToolNotFoundError(
                f"Quotation {payload.quotation_id} not found for ProcurementRequest {pr.id}."
            )
        vendor = quotation.vendor

    active_policies = get_effective_policies(session, as_of_date=eval_date)
    policies_by_code = {p.policy_code: p for p in active_policies}
    evaluations: list[PolicyRuleEvaluation] = []

    # 1. Competitive quotation count (POL-001)
    if "POL-001" in policies_by_code:
        pol = policies_by_code["POL-001"]
        quote_count = len(pr.quotations)
        requires_three = pr.estimated_budget is not None and pr.estimated_budget > Decimal("100000")
        if requires_three and quote_count < 3:
            res: PolicyCheckResult = "FAIL"
            review = "Solicit at least 3 competitive quotations or obtain single-source waiver."
        else:
            res = "PASS"
            review = None
        evaluations.append(
            PolicyRuleEvaluation(
                policy_reference=f"{pol.policy_code} v{pol.version}",
                policy_title=pol.title,
                applicable_rule="At least 3 independent quotations required when estimated budget > INR 1,00,000.",
                result=res,
                evidence=f"Found {quote_count} quotation(s); estimated_budget={pr.estimated_budget}.",
                requires_approval_or_review=review,
            )
        )

    # 2. Budget approval & variance control (POL-002)
    if "POL-002" in policies_by_code and quotation is not None and pr.estimated_budget is not None:
        pol = policies_by_code["POL-002"]
        if quotation.total_amount > pr.estimated_budget * Decimal("1.10"):
            res = "FAIL"
            review = "Project Manager and Finance Controller sign-off required (>10% over budget)."
        elif quotation.total_amount > pr.estimated_budget:
            res = "REVIEW_REQUIRED"
            review = "Budget variance <= 10%; Project Manager review recommended."
        else:
            res = "PASS"
            review = None
        evaluations.append(
            PolicyRuleEvaluation(
                policy_reference=f"{pol.policy_code} v{pol.version}",
                policy_title=pol.title,
                applicable_rule="Quotations exceeding estimated budget by >10% require secondary sign-off.",
                result=res,
                evidence=f"Quotation total={quotation.total_amount}, PR estimated_budget={pr.estimated_budget}.",
                requires_approval_or_review=review,
            )
        )

    # 3. Approval thresholds matrix (POL-006)
    if "POL-006" in policies_by_code:
        pol = policies_by_code["POL-006"]
        amount = quotation.total_amount if quotation is not None else (pr.estimated_budget or Decimal("0"))
        if amount > Decimal("1500000"):
            tier_msg = "Finance Approver + Head of Procurement dual approval required (> INR 15,00,000)."
            res = "REVIEW_REQUIRED"
        elif amount > Decimal("250000"):
            tier_msg = "Project Manager approval required (INR 2,50,001 - 15,00,000)."
            res = "REVIEW_REQUIRED"
        else:
            tier_msg = "Site Procurement Officer approval sufficient (<= INR 2,50,000)."
            res = "PASS"
        evaluations.append(
            PolicyRuleEvaluation(
                policy_reference=f"{pol.policy_code} v{pol.version}",
                policy_title=pol.title,
                applicable_rule="Tiered procurement sign-off thresholds based on order value.",
                result=res,
                evidence=f"Evaluated amount={amount} INR.",
                requires_approval_or_review=tier_msg if res != "PASS" else None,
            )
        )

    # 4. Vendor compliance documentation (POL-007)
    if "POL-007" in policies_by_code and vendor is not None:
        pol = policies_by_code["POL-007"]
        docs = vendor.documents
        expired_docs = [
            d for d in docs
            if d.verification_status == "expired" or (d.expiry_date is not None and d.expiry_date < eval_date)
        ]
        if not docs or expired_docs:
            res = "FAIL"
            review = "Vendor has missing or expired compliance documents; blocked for POs > INR 1,00,000."
        elif any(d.verification_status != "verified" for d in docs):
            res = "REVIEW_REQUIRED"
            review = "Vendor has unverified compliance documents."
        else:
            res = "PASS"
            review = None
        evaluations.append(
            PolicyRuleEvaluation(
                policy_reference=f"{pol.policy_code} v{pol.version}",
                policy_title=pol.title,
                applicable_rule="Active vendors must hold valid, non-expired compliance documentation.",
                result=res,
                evidence=f"Total docs={len(docs)}, expired={len(expired_docs)}.",
                requires_approval_or_review=review,
            )
        )

    # 5. Quotation validity & completeness (POL-010)
    if "POL-010" in policies_by_code and quotation is not None:
        pol = policies_by_code["POL-010"]
        is_expired = quotation.status == "expired" or quotation.valid_until < eval_date
        is_incomplete = len(quotation.items) < len(pr.items)
        if is_expired:
            res = "FAIL"
            review = "Quotation is expired and ineligible without formal re-validation."
        elif is_incomplete:
            res = "REVIEW_REQUIRED"
            review = "Quotation does not cover all requested line items."
        else:
            res = "PASS"
            review = None
        evaluations.append(
            PolicyRuleEvaluation(
                policy_reference=f"{pol.policy_code} v{pol.version}",
                policy_title=pol.title,
                applicable_rule="Quotation must be valid on evaluation date and cover requested items.",
                result=res,
                evidence=f"valid_until={quotation.valid_until.isoformat()}, quoted_items={len(quotation.items)}/{len(pr.items)}.",
                requires_approval_or_review=review,
            )
        )

    if any(e.result == "FAIL" for e in evaluations):
        overall: PolicyCheckResult = "FAIL"
    elif any(e.result == "REVIEW_REQUIRED" for e in evaluations):
        overall = "REVIEW_REQUIRED"
    else:
        overall = "PASS"

    retrieved_evidence: PolicySearchResponse | None = None
    requires_human_interp = False
    interp_note: str | None = None

    if payload.policy_question:
        qdrant = get_qdrant_client()
        retrieved_evidence = retrieve_policies(
            session=session,
            qdrant_client=qdrant,
            request=PolicySearchRequest(
                query=payload.policy_question,
                procurement_context=f"PR {pr.request_number}, budget={pr.estimated_budget}",
                top_k=payload.top_k,
                mode="current",
            ),
            as_of_date=eval_date,
        )
        requires_human_interp = True
        interp_note = (
            "Semantic policy evidence was retrieved for reference; "
            "retrieval alone does not verify compliance and requires human review."
        )

    return CheckProcurementPolicyOutput(
        procurement_request_id=pr.id,
        quotation_id=payload.quotation_id,
        overall_result=overall,
        evaluation_mode=(
            "deterministic_rule_check_with_rag"
            if payload.policy_question
            else "deterministic_rule_check"
        ),
        evaluations=evaluations,
        retrieved_policy_evidence=retrieved_evidence,
        interpretation_requires_human_review=requires_human_interp,
        interpretation_note=interp_note,
    )
