"""Tool 4: Deterministic specification compatibility validator."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models.quotations import Quotation, QuotationItem
from app.tools.exceptions import ToolDatabaseError, ToolInputError, ToolNotFoundError
from app.tools.schemas import (
    AttributeComparisonResult,
    ItemSpecificationResult,
    SpecPairInput,
    SpecStatus,
    ValidateSpecificationsInput,
    ValidateSpecificationsOutput,
)

IGNORED_META_KEYS = {"synthetic", "spec_mismatch"}


def _normalize_scalar(value: Any) -> str:
    return str(value).strip().lower()


def _compare_pair(pair: SpecPairInput) -> ItemSpecificationResult:
    # Filter out synthetic metadata flags so we compare actual engineering specs
    req_specs = {
        k: v for k, v in pair.requested_specs.items() if k not in IGNORED_META_KEYS
    }
    quo_specs = {
        k: v for k, v in pair.quoted_specs.items() if k not in IGNORED_META_KEYS
    }

    details: list[AttributeComparisonResult] = []
    matched: list[str] = []
    mismatched: list[str] = []
    missing: list[str] = []

    # Unit of measurement check if both or requested is provided
    if pair.requested_unit is not None:
        if pair.quoted_unit is None:
            missing.append("unit_of_measure")
            details.append(
                AttributeComparisonResult(
                    attribute="unit_of_measure",
                    requested_value=pair.requested_unit,
                    quoted_value=None,
                    status="UNKNOWN",
                )
            )
        elif _normalize_scalar(pair.requested_unit) == _normalize_scalar(pair.quoted_unit):
            matched.append("unit_of_measure")
            details.append(
                AttributeComparisonResult(
                    attribute="unit_of_measure",
                    requested_value=pair.requested_unit,
                    quoted_value=pair.quoted_unit,
                    status="MATCH",
                )
            )
        else:
            mismatched.append("unit_of_measure")
            details.append(
                AttributeComparisonResult(
                    attribute="unit_of_measure",
                    requested_value=pair.requested_unit,
                    quoted_value=pair.quoted_unit,
                    status="MISMATCH",
                )
            )

    if pair.quoted_specs.get("spec_mismatch") is True:
        mismatched.append("spec_mismatch_flag")
        details.append(
            AttributeComparisonResult(
                attribute="spec_mismatch_flag",
                requested_value=False,
                quoted_value=True,
                status="MISMATCH",
            )
        )

    for attr, req_val in req_specs.items():
        if attr not in quo_specs or quo_specs[attr] is None or str(quo_specs[attr]).strip() == "":
            missing.append(attr)
            details.append(
                AttributeComparisonResult(
                    attribute=attr,
                    requested_value=req_val,
                    quoted_value=None,
                    status="UNKNOWN",
                )
            )
        elif _normalize_scalar(req_val) == _normalize_scalar(quo_specs[attr]):
            matched.append(attr)
            details.append(
                AttributeComparisonResult(
                    attribute=attr,
                    requested_value=req_val,
                    quoted_value=quo_specs[attr],
                    status="MATCH",
                )
            )
        else:
            mismatched.append(attr)
            details.append(
                AttributeComparisonResult(
                    attribute=attr,
                    requested_value=req_val,
                    quoted_value=quo_specs[attr],
                    status="MISMATCH",
                )
            )

    if mismatched:
        item_status: SpecStatus = "MISMATCH"
    elif not req_specs and pair.requested_unit is None:
        item_status = "UNKNOWN"
    elif missing and not matched:
        item_status = "UNKNOWN"
    elif missing and matched:
        item_status = "PARTIAL_MATCH"
    else:
        item_status = "MATCH"

    return ItemSpecificationResult(
        item_label=pair.item_label,
        status=item_status,
        matched_attributes=matched,
        mismatched_attributes=mismatched,
        missing_attributes=missing,
        details=details,
    )


def validate_specifications(
    payload: ValidateSpecificationsInput,
    session: Session | None = None,
) -> ValidateSpecificationsOutput:
    """Compare requested material specifications against quoted specifications."""
    pairs: list[SpecPairInput] = []

    if payload.quotation_id is not None:
        if session is None:
            raise ToolInputError("Database session is required when quotation_id is provided.")
        try:
            quotation = session.scalar(
                select(Quotation)
                .options(
                    joinedload(Quotation.items).joinedload(QuotationItem.procurement_request_item),
                    joinedload(Quotation.items).joinedload(QuotationItem.material),
                )
                .where(Quotation.id == payload.quotation_id)
            )
        except SQLAlchemyError as exc:
            raise ToolDatabaseError(f"Database error loading quotation {payload.quotation_id}.") from exc

        if quotation is None:
            raise ToolNotFoundError(f"Quotation {payload.quotation_id} not found.")

        for q_item in quotation.items:
            pr_item = q_item.procurement_request_item
            mat_name = q_item.material.name if q_item.material else f"Material-{q_item.material_id}"
            pairs.append(
                SpecPairInput(
                    item_label=mat_name,
                    requested_unit=pr_item.unit_of_measure,
                    quoted_unit=q_item.material.unit_of_measure if q_item.material else pr_item.unit_of_measure,
                    requested_specs=dict(pr_item.specifications or {}),
                    quoted_specs=dict(q_item.specifications or {}),
                )
            )
    elif payload.items:
        pairs = payload.items
    else:
        raise ToolInputError("Either quotation_id or items must be provided.")

    if not pairs:
        return ValidateSpecificationsOutput(
            overall_status="UNKNOWN",
            quotation_id=payload.quotation_id,
            item_results=[],
        )

    results = [_compare_pair(p) for p in pairs]
    statuses = {r.status for r in results}

    if "MISMATCH" in statuses:
        overall: SpecStatus = "MISMATCH"
    elif statuses == {"MATCH"}:
        overall = "MATCH"
    elif "UNKNOWN" in statuses and "MATCH" not in statuses and "PARTIAL_MATCH" not in statuses:
        overall = "UNKNOWN"
    else:
        overall = "PARTIAL_MATCH"

    return ValidateSpecificationsOutput(
        overall_status=overall,
        quotation_id=payload.quotation_id,
        item_results=results,
    )
