"""Read-only FastAPI endpoints for testing the deterministic procurement tools."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.quotation_documents import authorize_staged_doc
from app.auth.rbac import assert_owner_or_permission, require_permission
from app.database.session import get_db
from app.models.procurement import ProcurementRequest
from app.models.quotations import Quotation
from app.models.users import User
from app.tools.comparison_tools import compare_vendor_quotes
from app.tools.cost_calculator import calculate_total_cost
from app.tools.exceptions import ToolDatabaseError, ToolInputError, ToolNotFoundError
from app.tools.policy_tools import check_procurement_policy
from app.tools.quotation_tools import extract_quotation_data
from app.tools.schemas import (
    CheckProcurementPolicyInput,
    CheckProcurementPolicyOutput,
    CompareVendorQuotesInput,
    CompareVendorQuotesOutput,
    CostCalculationInput,
    CostCalculationOutput,
    EvaluateVendorInput,
    EvaluateVendorOutput,
    ExtractQuotationDataInput,
    ExtractQuotationDataOutput,
    ValidateSpecificationsInput,
    ValidateSpecificationsOutput,
)
from app.tools.specification_tools import validate_specifications
from app.tools.vendor_tools import evaluate_vendor

router = APIRouter(prefix="/api/v1/tools", tags=["procurement-tools"])


def _handle_tool_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ToolNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ToolInputError):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        )
    if isinstance(exc, ToolDatabaseError):
        return HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        )
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post("/calculate-cost", response_model=CostCalculationOutput)
def api_calculate_total_cost(
    payload: CostCalculationInput,
    _user: User = Depends(require_permission("tools:read")),
) -> CostCalculationOutput:
    """Calculate deterministic quotation landed cost breakdown."""
    try:
        return calculate_total_cost(payload)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


def _authorize_pr_access(
    db: Session, current_user: User, pr_id: int | None
) -> None:
    if pr_id is None:
        return
    pr = db.get(ProcurementRequest, pr_id)
    if pr is not None:
        assert_owner_or_permission(
            user=current_user,
            owner_user_id=pr.requester_id,
            read_all_permission="procurement:read_all",
            db=db,
            resource_type="procurement_request",
            resource_id=str(pr.id),
        )


def _authorize_quotation_access(
    db: Session, current_user: User, quotation_id: int | None
) -> None:
    if quotation_id is None:
        return
    quotation = db.get(Quotation, quotation_id)
    if quotation is not None:
        _authorize_pr_access(db, current_user, quotation.procurement_request_id)


@router.get("/staged-quotations/{document_id}", response_model=ExtractQuotationDataOutput)
def api_extract_quotation_data(
    document_id: str,
    current_user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> ExtractQuotationDataOutput:
    """Retrieve staged quotation extraction data without approving it."""
    authorize_staged_doc(db, document_id, current_user)
    try:
        return extract_quotation_data(ExtractQuotationDataInput(document_id=document_id))
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/compare-quotes", response_model=CompareVendorQuotesOutput)
def api_compare_vendor_quotes(
    payload: CompareVendorQuotesInput,
    current_user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> CompareVendorQuotesOutput:
    """Compare quotations for a procurement request."""
    _authorize_pr_access(db, current_user, payload.procurement_request_id)
    for qid in payload.quotation_ids or []:
        _authorize_quotation_access(db, current_user, qid)
    try:
        return compare_vendor_quotes(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/validate-specifications", response_model=ValidateSpecificationsOutput)
def api_validate_specifications(
    payload: ValidateSpecificationsInput,
    current_user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> ValidateSpecificationsOutput:
    """Validate requested vs. quoted material specifications."""
    _authorize_quotation_access(db, current_user, payload.quotation_id)
    try:
        return validate_specifications(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/check-policy", response_model=CheckProcurementPolicyOutput)
def api_check_procurement_policy(
    payload: CheckProcurementPolicyInput,
    current_user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> CheckProcurementPolicyOutput:
    """Run deterministic procurement policy compliance checks."""
    _authorize_pr_access(db, current_user, payload.procurement_request_id)
    _authorize_quotation_access(db, current_user, payload.quotation_id)
    try:
        return check_procurement_policy(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/evaluate-vendor", response_model=EvaluateVendorOutput)
def api_evaluate_vendor(
    payload: EvaluateVendorInput,
    current_user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> EvaluateVendorOutput:
    """Evaluate a vendor using historical records and separate eligibility rules."""
    _authorize_pr_access(db, current_user, payload.procurement_request_id)
    _authorize_quotation_access(db, current_user, payload.quotation_id)
    try:
        return evaluate_vendor(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc
