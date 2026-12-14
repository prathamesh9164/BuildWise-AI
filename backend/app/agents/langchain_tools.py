"""LangChain StructuredTool wrappers around the six Phase 5 deterministic tools."""

from typing import Any

from langchain_core.tools import StructuredTool
from sqlalchemy.orm import Session

from app.tools.comparison_tools import compare_vendor_quotes
from app.tools.cost_calculator import calculate_total_cost
from app.tools.policy_tools import check_procurement_policy
from app.tools.quotation_tools import extract_quotation_data
from app.tools.schemas import (
    CheckProcurementPolicyInput,
    CompareVendorQuotesInput,
    CostCalculationInput,
    EvaluateVendorInput,
    ExtractQuotationDataInput,
    ValidateSpecificationsInput,
)
from app.tools.specification_tools import validate_specifications
from app.tools.vendor_tools import evaluate_vendor


def build_procurement_tools(session: Session) -> dict[str, StructuredTool]:
    """Create LangChain StructuredTool instances bound to the active DB session."""

    def _calc_cost(**kwargs: Any) -> dict[str, Any]:
        return calculate_total_cost(CostCalculationInput(**kwargs)).model_dump(mode="json")

    def _extract_quote(**kwargs: Any) -> dict[str, Any]:
        return extract_quotation_data(ExtractQuotationDataInput(**kwargs)).model_dump(
            mode="json"
        )

    def _compare_quotes(**kwargs: Any) -> dict[str, Any]:
        return compare_vendor_quotes(
            CompareVendorQuotesInput(**kwargs), session=session
        ).model_dump(mode="json")

    def _validate_specs(**kwargs: Any) -> dict[str, Any]:
        return validate_specifications(
            ValidateSpecificationsInput(**kwargs), session=session
        ).model_dump(mode="json")

    def _check_policy(**kwargs: Any) -> dict[str, Any]:
        return check_procurement_policy(
            CheckProcurementPolicyInput(**kwargs), session=session
        ).model_dump(mode="json")

    def _eval_vendor(**kwargs: Any) -> dict[str, Any]:
        return evaluate_vendor(EvaluateVendorInput(**kwargs), session=session).model_dump(
            mode="json"
        )

    return {
        "calculate_total_cost": StructuredTool.from_function(
            func=_calc_cost,
            name="calculate_total_cost",
            description="Calculate deterministic landed cost breakdown using Decimal.",
            args_schema=CostCalculationInput,
        ),
        "extract_quotation_data": StructuredTool.from_function(
            func=_extract_quote,
            name="extract_quotation_data",
            description="Retrieve staged quotation extraction results without approving them.",
            args_schema=ExtractQuotationDataInput,
        ),
        "compare_vendor_quotes": StructuredTool.from_function(
            func=_compare_quotes,
            name="compare_vendor_quotes",
            description="Compare vendor quotations for a procurement request with safeguards.",
            args_schema=CompareVendorQuotesInput,
        ),
        "validate_specifications": StructuredTool.from_function(
            func=_validate_specs,
            name="validate_specifications",
            description="Validate requested material specifications against vendor quotations.",
            args_schema=ValidateSpecificationsInput,
        ),
        "check_procurement_policy": StructuredTool.from_function(
            func=_check_policy,
            name="check_procurement_policy",
            description="Run deterministic procurement policy rules and optional RAG retrieval.",
            args_schema=CheckProcurementPolicyInput,
        ),
        "evaluate_vendor": StructuredTool.from_function(
            func=_eval_vendor,
            name="evaluate_vendor",
            description="Evaluate vendor using historical records and separate hard eligibility.",
            args_schema=EvaluateVendorInput,
        ),
    }
