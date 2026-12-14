"""Tool 3: Structured multi-criteria vendor quotation comparison."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models.procurement import ProcurementRequest
from app.models.quotations import Quotation, QuotationItem
from app.tools.exceptions import ToolDatabaseError, ToolNotFoundError
from app.tools.schemas import (
    CompareVendorQuotesInput,
    CompareVendorQuotesOutput,
    EligibilityStatus,
    QuotationComparisonEntry,
    ValidateSpecificationsInput,
)
from app.tools.specification_tools import validate_specifications


def compare_vendor_quotes(
    payload: CompareVendorQuotesInput,
    session: Session,
) -> CompareVendorQuotesOutput:
    """Compare vendor quotations for a procurement request using deterministic safeguards."""
    eval_date = payload.as_of_date or date.today()

    try:
        pr = session.scalar(
            select(ProcurementRequest)
            .options(joinedload(ProcurementRequest.items))
            .where(ProcurementRequest.id == payload.procurement_request_id)
        )
    except SQLAlchemyError as exc:
        raise ToolDatabaseError(
            f"Database error loading procurement request {payload.procurement_request_id}."
        ) from exc

    if pr is None:
        raise ToolNotFoundError(
            f"ProcurementRequest {payload.procurement_request_id} not found."
        )

    try:
        stmt = (
            select(Quotation)
            .options(
                joinedload(Quotation.vendor),
                joinedload(Quotation.items).joinedload(QuotationItem.material),
            )
            .where(Quotation.procurement_request_id == pr.id)
        )
        if payload.quotation_ids is not None:
            stmt = stmt.where(Quotation.id.in_(payload.quotation_ids))

        quotations = list(session.scalars(stmt).unique().all())
    except SQLAlchemyError as exc:
        raise ToolDatabaseError("Database error loading quotations for comparison.") from exc

    if payload.quotation_ids is not None:
        found_ids = {q.id for q in quotations}
        missing_ids = [qid for qid in payload.quotation_ids if qid not in found_ids]
        if missing_ids:
            raise ToolNotFoundError(
                f"Quotations {missing_ids} not found for ProcurementRequest {pr.id}."
            )

    req_items_by_id = {item.id: item for item in pr.items}
    entries: list[QuotationComparisonEntry] = []

    for quote in quotations:
        reasons: list[str] = []
        missing_info: list[str] = []
        shortfall_items: list[str] = []

        is_expired = quote.status == "expired" or quote.valid_until < eval_date
        if is_expired:
            reasons.append(f"Quotation expired (valid_until={quote.valid_until.isoformat()}).")

        within_budget: bool | None = None
        if pr.estimated_budget is not None:
            within_budget = quote.total_amount <= pr.estimated_budget
            if payload.enforce_budget and not within_budget:
                reasons.append(
                    f"Total landed cost ({quote.total_amount}) exceeds estimated budget ({pr.estimated_budget})."
                )

        # Completeness & quantity checks
        quoted_by_pr_item = {qi.procurement_request_item_id: qi for qi in quote.items}
        if len(quoted_by_pr_item) < len(req_items_by_id):
            missing_info.append("incomplete_line_items")
            reasons.append(
                f"Incomplete quotation: covers {len(quoted_by_pr_item)} of {len(req_items_by_id)} requested items."
            )

        for pr_item_id, pr_item in req_items_by_id.items():
            qi = quoted_by_pr_item.get(pr_item_id)
            if qi is not None and qi.quantity < pr_item.quantity:
                label = qi.material.name if qi.material else f"PRItem-{pr_item_id}"
                shortfall_items.append(label)
                reasons.append(
                    f"Insufficient quantity for {label}: quoted {qi.quantity} < requested {pr_item.quantity}."
                )

        if quote.delivery_lead_days is None:
            missing_info.append("delivery_lead_days")
            reasons.append("Delivery lead time is missing.")
        if not quote.payment_terms:
            missing_info.append("payment_terms")

        spec_res = validate_specifications(
            ValidateSpecificationsInput(quotation_id=quote.id), session=session
        )
        if spec_res.overall_status == "MISMATCH":
            reasons.append("Mandatory specification mismatch detected.")
        elif spec_res.overall_status in {"UNKNOWN", "PARTIAL_MATCH"}:
            missing_info.append("incomplete_specifications")
            reasons.append(
                f"Specification compatibility is {spec_res.overall_status}; manual review required."
            )

        # Classify strictly: ineligible > requires_manual_review > eligible
        hard_fail = (
            is_expired
            or spec_res.overall_status == "MISMATCH"
            or (payload.enforce_budget and within_budget is False)
        )
        needs_review = (
            bool(missing_info)
            or bool(shortfall_items)
            or spec_res.overall_status in {"UNKNOWN", "PARTIAL_MATCH"}
        )

        if hard_fail:
            eligibility: EligibilityStatus = "ineligible"
        elif needs_review:
            eligibility = "requires_manual_review"
        else:
            eligibility = "eligible"

        entries.append(
            QuotationComparisonEntry(
                quotation_id=quote.id,
                quotation_number=quote.quotation_number,
                vendor_id=quote.vendor_id,
                vendor_name=quote.vendor.legal_name,
                eligibility_status=eligibility,
                reasons=reasons,
                total_landed_cost=quote.total_amount,
                currency=quote.currency,
                requested_items_count=len(req_items_by_id),
                quoted_items_count=len(quoted_by_pr_item),
                quantity_shortfall_items=shortfall_items,
                specification_status=spec_res.overall_status,
                delivery_lead_days=quote.delivery_lead_days,
                quotation_date=quote.quotation_date,
                valid_until=quote.valid_until,
                is_expired=is_expired,
                within_budget=within_budget,
                payment_terms=quote.payment_terms,
                missing_information=missing_info,
            )
        )

    rank_order = {"eligible": 0, "requires_manual_review": 1, "ineligible": 2}
    entries.sort(key=lambda e: (rank_order[e.eligibility_status], e.total_landed_cost))

    eligible_count = sum(1 for e in entries if e.eligibility_status == "eligible")
    ineligible_count = sum(1 for e in entries if e.eligibility_status == "ineligible")
    manual_review_count = sum(
        1 for e in entries if e.eligibility_status == "requires_manual_review"
    )

    return CompareVendorQuotesOutput(
        procurement_request_id=pr.id,
        request_number=pr.request_number,
        estimated_budget=pr.estimated_budget,
        currency=pr.currency,
        total_quotations_compared=len(entries),
        eligible_count=eligible_count,
        ineligible_count=ineligible_count,
        manual_review_count=manual_review_count,
        no_suitable_vendor=(eligible_count == 0),
        quotations=entries,
    )
