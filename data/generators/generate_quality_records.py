"""Generator for synthetic quality inspections and vendor performance snapshots."""

from datetime import timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.analytics import VendorPerformanceSnapshot
from app.models.deliveries import Delivery, QualityInspection
from app.models.users import User
from app.models.vendors import Vendor
from data.generators.config import REFERENCE_DATE


def generate_quality_records(
    session: Session,
    count: int,
    deliveries: list[Delivery],
    vendors: list[Vendor],
    users: list[User],
    vendor_tiers: dict[int, str],
    rng: np.random.Generator,
) -> tuple[list[QualityInspection], list[VendorPerformanceSnapshot]]:
    """Generate `count` quality inspections and per-vendor performance snapshots."""
    inspectors = [
        u for u in users if u.role in {"quality_inspector", "site_engineer"}
    ] or users

    # Collect delivery items in deterministic order
    candidate_items = [
        (delivery, d_item)
        for delivery in deliveries
        for d_item in delivery.items
    ]
    if not candidate_items:
        raise ValueError("Cannot generate quality inspections without delivery items.")

    inspections: list[QualityInspection] = []
    for idx in range(count):
        delivery, d_item = candidate_items[idx % len(candidate_items)]
        inspector = inspectors[idx % len(inspectors)]
        tier = vendor_tiers.get(delivery.vendor_id, "standard")

        inspected_qty = d_item.received_quantity
        if tier == "reliable_high_quality":
            reject_rate = float(rng.uniform(0.0, 0.02))
        elif tier == "standard":
            reject_rate = float(rng.uniform(0.01, 0.07))
        else:
            reject_rate = float(rng.uniform(0.08, 0.28))

        rejected_qty = (inspected_qty * Decimal(str(round(reject_rate, 4)))).quantize(
            Decimal("0.001")
        )
        if rejected_qty > inspected_qty:
            rejected_qty = inspected_qty
        accepted_qty = (inspected_qty - rejected_qty).quantize(Decimal("0.001"))

        if rejected_qty == Decimal("0.000"):
            status = "passed"
            defect_notes = None
        elif reject_rate <= 0.08:
            status = "conditional_pass"
            defect_notes = "Minor surface/packaging defects on rejected units."
        else:
            status = "failed"
            defect_notes = "Material failed grade/dimension tolerance check; NCR raised."

        inspections.append(
            QualityInspection(
                delivery_item_id=d_item.id,
                inspector_id=inspector.id,
                inspected_at=delivery.received_at + timedelta(hours=4),
                inspected_quantity=inspected_qty,
                accepted_quantity=accepted_qty,
                rejected_quantity=rejected_qty,
                inspection_status=status,
                defect_notes=defect_notes,
            )
        )

    session.add_all(inspections)
    session.flush()

    # Also generate one performance snapshot per vendor reflecting their historical tier
    snapshots: list[VendorPerformanceSnapshot] = []
    for vendor in vendors:
        tier = vendor_tiers.get(vendor.id, "standard")
        if tier == "reliable_high_quality":
            otd = Decimal(str(round(float(rng.uniform(92.0, 99.5)), 2)))
            qar = Decimal(str(round(float(rng.uniform(96.0, 99.8)), 2)))
            pcs = Decimal(str(round(float(rng.uniform(82.0, 93.0)), 2)))
        elif tier == "standard":
            otd = Decimal(str(round(float(rng.uniform(78.0, 91.0)), 2)))
            qar = Decimal(str(round(float(rng.uniform(88.0, 96.0)), 2)))
            pcs = Decimal(str(round(float(rng.uniform(75.0, 90.0)), 2)))
        else:
            otd = Decimal(str(round(float(rng.uniform(52.0, 74.0)), 2)))
            qar = Decimal(str(round(float(rng.uniform(68.0, 85.0)), 2)))
            pcs = Decimal(str(round(float(rng.uniform(85.0, 97.0)), 2)))

        overall = (
            otd * Decimal("0.35") + qar * Decimal("0.35") + pcs * Decimal("0.30")
        ).quantize(Decimal("0.01"))

        snapshots.append(
            VendorPerformanceSnapshot(
                vendor_id=vendor.id,
                snapshot_date=REFERENCE_DATE,
                on_time_delivery_rate=otd,
                quality_acceptance_rate=qar,
                price_competitiveness_score=pcs,
                overall_score=overall,
                total_orders_evaluated=int(rng.integers(3, 25)),
                metrics_payload={"reliability_tier": tier, "synthetic": True},
            )
        )

    session.add_all(snapshots)
    session.flush()
    return inspections, snapshots
