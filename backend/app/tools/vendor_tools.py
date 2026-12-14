"""Tool 6: Weighted vendor scoring and separate hard eligibility evaluator."""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models.analytics import VendorPerformanceSnapshot
from app.models.deliveries import Delivery, DeliveryItem, QualityInspection
from app.models.quotations import Quotation
from app.models.vendors import Vendor
from app.tools.exceptions import ToolDatabaseError, ToolNotFoundError
from app.tools.schemas import (
    EvaluateVendorInput,
    EvaluateVendorOutput,
    ScoreComponent,
    ValidateSpecificationsInput,
)
from app.tools.specification_tools import validate_specifications

WEIGHTS: dict[str, Decimal] = {
    "price_competitiveness": Decimal("0.35"),
    "quality_performance": Decimal("0.25"),
    "delivery_performance": Decimal("0.20"),
    "specification_compliance": Decimal("0.10"),
    "payment_terms": Decimal("0.05"),
    "reliability": Decimal("0.05"),
}


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _clamp_100(val: Decimal) -> Decimal:
    return max(Decimal("0.00"), min(Decimal("100.00"), _q2(val)))


def evaluate_vendor(
    payload: EvaluateVendorInput,
    session: Session,
) -> EvaluateVendorOutput:
    """Evaluate a vendor using historical records and separate hard eligibility rules."""
    eval_date = payload.as_of_date or date.today()

    try:
        vendor = session.scalar(
            select(Vendor)
            .options(joinedload(Vendor.documents))
            .where(Vendor.id == payload.vendor_id)
        )
    except SQLAlchemyError as exc:
        raise ToolDatabaseError(f"Database error loading vendor {payload.vendor_id}.") from exc

    if vendor is None:
        raise ToolNotFoundError(f"Vendor {payload.vendor_id} not found.")

    quotation: Quotation | None = None
    if payload.quotation_id is not None:
        quotation = session.scalar(
            select(Quotation).where(
                Quotation.id == payload.quotation_id,
                Quotation.vendor_id == vendor.id,
            )
        )
        if quotation is None:
            raise ToolNotFoundError(
                f"Quotation {payload.quotation_id} not found for Vendor {vendor.id}."
            )

    # 1. Hard eligibility rules (kept strictly separate from weighted score)
    disqualifications: list[str] = []
    if vendor.status != "active":
        disqualifications.append(f"Vendor status is '{vendor.status}', not 'active'.")

    expired_docs = [
        d for d in vendor.documents
        if d.verification_status == "expired" or (d.expiry_date is not None and d.expiry_date < eval_date)
    ]
    if not vendor.documents:
        disqualifications.append("Vendor has no compliance documents on file.")
    elif expired_docs:
        disqualifications.append(f"Vendor has {len(expired_docs)} expired compliance document(s).")

    if quotation is not None:
        if quotation.status == "expired" or quotation.valid_until < eval_date:
            disqualifications.append("Referenced quotation is expired.")

    # 2. Gather historical records (missing data -> conservative 0.00, explicitly tracked)
    missing_history: list[str] = []

    latest_snapshot = session.scalar(
        select(VendorPerformanceSnapshot)
        .where(VendorPerformanceSnapshot.vendor_id == vendor.id)
        .order_by(VendorPerformanceSnapshot.snapshot_date.desc())
    )

    inspections = list(
        session.scalars(
            select(QualityInspection)
            .join(DeliveryItem, QualityInspection.delivery_item_id == DeliveryItem.id)
            .join(Delivery, DeliveryItem.delivery_id == Delivery.id)
            .where(Delivery.vendor_id == vendor.id)
        ).all()
    )
    deliveries = list(
        session.scalars(select(Delivery).where(Delivery.vendor_id == vendor.id)).all()
    )

    # Price competitiveness (35%)
    if latest_snapshot is not None:
        price_score = _clamp_100(latest_snapshot.price_competitiveness_score)
        price_data = f"Snapshot {latest_snapshot.snapshot_date.isoformat()} score={price_score}"
        price_missing = False
    elif quotation is not None and payload.procurement_request_id is not None:
        peer_quotes = list(
            session.scalars(
                select(Quotation).where(
                    Quotation.procurement_request_id == payload.procurement_request_id
                )
            ).all()
        )
        if peer_quotes:
            min_total = min(q.total_amount for q in peer_quotes)
            ratio = (min_total / quotation.total_amount) if quotation.total_amount > 0 else Decimal("0")
            price_score = _clamp_100(ratio * Decimal("100"))
            price_data = f"Compared quote {quotation.total_amount} against min {min_total}"
            price_missing = False
        else:
            price_score = Decimal("0.00")
            price_data = "No peer quotations or price snapshot available."
            price_missing = True
            missing_history.append("price_competitiveness")
    else:
        price_score = Decimal("0.00")
        price_data = "No performance snapshot or quotation provided."
        price_missing = True
        missing_history.append("price_competitiveness")

    # Quality performance (25%)
    if inspections:
        total_inspected = sum(i.inspected_quantity for i in inspections)
        total_accepted = sum(i.accepted_quantity for i in inspections)
        qual_score = (
            _clamp_100((total_accepted / total_inspected) * Decimal("100"))
            if total_inspected > 0
            else Decimal("0.00")
        )
        qual_data = f"{len(inspections)} inspection(s), accepted {total_accepted}/{total_inspected}"
        qual_missing = False
    elif latest_snapshot is not None:
        qual_score = _clamp_100(latest_snapshot.quality_acceptance_rate)
        qual_data = f"Snapshot {latest_snapshot.snapshot_date.isoformat()} rate={qual_score}%"
        qual_missing = False
    else:
        qual_score = Decimal("0.00")
        qual_data = "No quality inspection or snapshot history."
        qual_missing = True
        missing_history.append("quality_performance")

    # Delivery performance (20%)
    if deliveries:
        on_time = sum(1 for d in deliveries if d.status == "received")
        deliv_score = _clamp_100((Decimal(on_time) / Decimal(len(deliveries))) * Decimal("100"))
        deliv_data = f"{on_time}/{len(deliveries)} on-time deliveries"
        deliv_missing = False
    elif latest_snapshot is not None:
        deliv_score = _clamp_100(latest_snapshot.on_time_delivery_rate)
        deliv_data = f"Snapshot {latest_snapshot.snapshot_date.isoformat()} rate={deliv_score}%"
        deliv_missing = False
    else:
        deliv_score = Decimal("0.00")
        deliv_data = "No delivery or snapshot history."
        deliv_missing = True
        missing_history.append("delivery_performance")

    # Specification compliance (10%)
    if quotation is not None:
        spec_res = validate_specifications(
            ValidateSpecificationsInput(quotation_id=quotation.id), session=session
        )
        if spec_res.overall_status == "MATCH":
            spec_score = Decimal("100.00")
        elif spec_res.overall_status == "PARTIAL_MATCH":
            spec_score = Decimal("50.00")
        elif spec_res.overall_status == "MISMATCH":
            spec_score = Decimal("0.00")
            disqualifications.append("Mandatory specification mismatch on referenced quotation.")
        else:
            spec_score = Decimal("0.00")
            missing_history.append("specification_compliance")
        spec_data = f"Quotation {quotation.quotation_number} spec_status={spec_res.overall_status}"
        spec_missing = spec_res.overall_status == "UNKNOWN"
    else:
        spec_score = Decimal("0.00")
        spec_data = "No quotation provided for specification check."
        spec_missing = True
        missing_history.append("specification_compliance")

    # Payment terms (5%) - longer credit period favors buyer working capital
    if vendor.payment_terms_days >= 60:
        pay_score = Decimal("100.00")
    elif vendor.payment_terms_days >= 45:
        pay_score = Decimal("85.00")
    elif vendor.payment_terms_days >= 30:
        pay_score = Decimal("70.00")
    else:
        pay_score = Decimal("40.00")
    pay_data = f"Net {vendor.payment_terms_days} days"

    # Reliability (5%)
    if latest_snapshot is not None:
        rel_score = _clamp_100(latest_snapshot.overall_score)
        rel_data = f"Snapshot overall_score={rel_score}, orders={latest_snapshot.total_orders_evaluated}"
        rel_missing = False
    else:
        rel_score = Decimal("0.00")
        rel_data = "No historical reliability snapshot."
        rel_missing = True
        missing_history.append("reliability")

    raw_map = [
        ("price_competitiveness", price_score, price_data, price_missing),
        ("quality_performance", qual_score, qual_data, qual_missing),
        ("delivery_performance", deliv_score, deliv_data, deliv_missing),
        ("specification_compliance", spec_score, spec_data, spec_missing),
        ("payment_terms", pay_score, pay_data, False),
        ("reliability", rel_score, rel_data, rel_missing),
    ]

    components: list[ScoreComponent] = []
    final_score = Decimal("0.00")
    for name, raw_s, data_desc, is_missing in raw_map:
        w = WEIGHTS[name]
        contrib = _q2(raw_s * w)
        final_score += contrib
        components.append(
            ScoreComponent(
                criterion=name,
                weight=w,
                raw_score=raw_s,
                weighted_contribution=contrib,
                data_used=data_desc,
                is_missing_data=is_missing,
            )
        )

    return EvaluateVendorOutput(
        vendor_id=vendor.id,
        vendor_code=vendor.vendor_code,
        vendor_name=vendor.legal_name,
        is_eligible=(len(disqualifications) == 0),
        disqualification_reasons=disqualifications,
        final_weighted_score=_clamp_100(final_score),
        components=components,
        missing_historical_data=missing_history,
    )
