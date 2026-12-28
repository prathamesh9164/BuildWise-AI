"""Read-only aggregate dashboard summary endpoint reusing existing ORM tables."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.rbac import require_permission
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
    _user: User = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return read-only procurement counts from existing PostgreSQL tables."""
    total_prs = db.scalar(select(func.count(ProcurementRequest.id))) or 0
    total_quotes = db.scalar(select(func.count(Quotation.id))) or 0
    total_vendors = db.scalar(select(func.count(Vendor.id))) or 0
    snapshots_count = db.scalar(select(func.count(VendorPerformanceSnapshot.id))) or 0
    decision_evals_count = db.scalar(select(func.count(DecisionVendorEvaluation.id))) or 0
    pending_reviews = (
        db.scalar(
            select(func.count(ProcurementDecision.id)).where(
                ProcurementDecision.decision_status.in_(
                    ["proposed", "needs_manual_review"]
                )
            )
        )
        or 0
    )
    total_decisions = db.scalar(select(func.count(ProcurementDecision.id))) or 0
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
