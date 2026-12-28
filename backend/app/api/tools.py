"""Read-only FastAPI endpoints for testing the deterministic procurement tools."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.rbac import require_permission
from app.database.session import get_db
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


@router.get("/staged-quotations/{document_id}", response_model=ExtractQuotationDataOutput)
def api_extract_quotation_data(
    document_id: str,
    _user: User = Depends(require_permission("tools:read")),
) -> ExtractQuotationDataOutput:
    """Retrieve staged quotation extraction data without approving it."""
    try:
        return extract_quotation_data(ExtractQuotationDataInput(document_id=document_id))
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/compare-quotes", response_model=CompareVendorQuotesOutput)
def api_compare_vendor_quotes(
    payload: CompareVendorQuotesInput,
    _user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> CompareVendorQuotesOutput:
    """Compare quotations for a procurement request."""
    try:
        return compare_vendor_quotes(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/validate-specifications", response_model=ValidateSpecificationsOutput)
def api_validate_specifications(
    payload: ValidateSpecificationsInput,
    _user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> ValidateSpecificationsOutput:
    """Validate requested vs. quoted material specifications."""
    try:
        return validate_specifications(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/check-policy", response_model=CheckProcurementPolicyOutput)
def api_check_procurement_policy(
    payload: CheckProcurementPolicyInput,
    _user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> CheckProcurementPolicyOutput:
    """Run deterministic procurement policy compliance checks."""
    try:
        return check_procurement_policy(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc


@router.post("/evaluate-vendor", response_model=EvaluateVendorOutput)
def api_evaluate_vendor(
    payload: EvaluateVendorInput,
    _user: User = Depends(require_permission("tools:read")),
    db: Session = Depends(get_db),
) -> EvaluateVendorOutput:
    """Evaluate a vendor using historical records and separate eligibility rules."""
    try:
        return evaluate_vendor(payload, session=db)
    except (ToolInputError, ToolNotFoundError, ToolDatabaseError) as exc:
        raise _handle_tool_error(exc) from exc
