"""Read-only aggregate dashboard summary endpoint reusing existing ORM tables."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.rbac import has_permission, require_permission
from app.database.session import get_db
from app.models import (
    DecisionVendorEvaluation,
    ProcurementDecision,
    ProcurementPolicy,
    ProcurementRequest,
    Quotation,
    User,
    Vendor,
    VendorPerformanceSnapshot,
)

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


class DashboardSummaryResponse(BaseModel):
    """Read-only aggregate metrics from PostgreSQL."""

    total_procurement_requests: int
    total_quotations: int
    total_vendors: int
    vendor_evaluations_count: int
    pending_manual_reviews: int
    total_procurement_decisions: int
    active_policies: int


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    current_user: User = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return procurement counts scoped by ownership unless user holds procurement:read_all."""
    can_read_all = has_permission(current_user, "procurement:read_all")

    pr_stmt = select(func.count(ProcurementRequest.id))
    quote_stmt = select(func.count(Quotation.id))
    decision_evals_stmt = select(func.count(DecisionVendorEvaluation.id))
    pending_stmt = select(func.count(ProcurementDecision.id)).where(
        ProcurementDecision.decision_status.in_(["proposed", "needs_manual_review"])
    )
    decisions_stmt = select(func.count(ProcurementDecision.id))

    if not can_read_all:
        pr_stmt = pr_stmt.where(ProcurementRequest.requester_id == current_user.id)
        quote_stmt = quote_stmt.join(
            ProcurementRequest,
            Quotation.procurement_request_id == ProcurementRequest.id,
        ).where(ProcurementRequest.requester_id == current_user.id)
        decision_evals_stmt = decision_evals_stmt.join(
            ProcurementDecision,
            DecisionVendorEvaluation.procurement_decision_id == ProcurementDecision.id,
        ).where(ProcurementDecision.created_by_id == current_user.id)
        pending_stmt = pending_stmt.where(
            ProcurementDecision.created_by_id == current_user.id
        )
        decisions_stmt = decisions_stmt.where(
            ProcurementDecision.created_by_id == current_user.id
        )

    total_prs = db.scalar(pr_stmt) or 0
    total_quotes = db.scalar(quote_stmt) or 0
    # Shared reference catalog and policy counts are intentionally global
    total_vendors = db.scalar(select(func.count(Vendor.id))) or 0
    snapshots_count = db.scalar(select(func.count(VendorPerformanceSnapshot.id))) or 0
    decision_evals_count = db.scalar(decision_evals_stmt) or 0
    pending_reviews = db.scalar(pending_stmt) or 0
    total_decisions = db.scalar(decisions_stmt) or 0
    active_policies = (
        db.scalar(
            select(func.count(ProcurementPolicy.id)).where(
                ProcurementPolicy.is_active.is_(True)
            )
        )
        or 0
    )

    return DashboardSummaryResponse(
        total_procurement_requests=total_prs,
        total_quotations=total_quotes,
        total_vendors=total_vendors,
        vendor_evaluations_count=snapshots_count + decision_evals_count,
        pending_manual_reviews=pending_reviews,
        total_procurement_decisions=total_decisions,
        active_policies=active_policies,
    )
