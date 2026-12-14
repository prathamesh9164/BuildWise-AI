"""Generator for synthetic vendor quotations and challenging evaluation scenarios."""

from datetime import timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.procurement import ProcurementRequest, ProcurementRequestItem
from app.models.quotations import Quotation, QuotationItem
from app.models.vendors import Vendor
from data.generators.config import REFERENCE_DATE


def generate_quotations(
    session: Session,
    count: int,
    requests: list[ProcurementRequest],
    vendors: list[Vendor],
    vendor_tiers: dict[int, str],
    rng: np.random.Generator,
) -> list[Quotation]:
    """Generate `count` vendor quotations with competitive and challenging scenarios."""
    active_vendors = [v for v in vendors if v.status == "active"] or vendors
    quotations: list[Quotation] = []
    planned_q_items: list[list[dict[str, object]]] = []

    for idx in range(count):
        pr = requests[idx % len(requests)]
        # Pick distinct vendor per PR cycle where possible
        vendor_offset = (idx // len(requests)) * 7 + idx
        vendor = active_vendors[vendor_offset % len(active_vendors)]
        tier = vendor_tiers.get(vendor.id, "standard")

        # Assign scenario flags deterministically
        scenarios: list[str] = []
        is_expired = float(rng.random()) < 0.12
        is_incomplete = float(rng.random()) < 0.10 and len(pr.items) > 1
        is_partial_qty = float(rng.random()) < 0.12
        is_missing_specs = float(rng.random()) < 0.10
        is_spec_mismatch = float(rng.random()) < 0.10
        is_over_budget = float(rng.random()) < 0.15

        if is_expired:
            scenarios.append("expired_quotation")
        if is_incomplete:
            scenarios.append("incomplete_quotation")
        if is_partial_qty:
            scenarios.append("partial_quantity")
        if is_missing_specs:
            scenarios.append("missing_specifications")
        if is_spec_mismatch:
            scenarios.append("specification_mismatch")
        if is_over_budget:
            scenarios.append("exceeds_budget")

        if is_expired:
            q_date = REFERENCE_DATE - timedelta(days=int(rng.integers(35, 70)))
            valid_until = q_date + timedelta(days=int(rng.integers(10, 25)))
            q_status = "expired"
        else:
            q_date = REFERENCE_DATE - timedelta(days=int(rng.integers(1, 20)))
            valid_until = REFERENCE_DATE + timedelta(days=int(rng.integers(10, 45)))
            q_status = "submitted"

        # Tier-driven pricing & lead time
        if tier == "reliable_high_quality":
            base_mult = float(rng.uniform(0.98, 1.08))
            lead_days = int(rng.integers(3, 10))
            discount_pct = float(rng.choice([0.0, 2.0, 3.0]))
        elif tier == "standard":
            base_mult = float(rng.uniform(0.93, 1.06))
            lead_days = int(rng.integers(5, 16))
            discount_pct = float(rng.choice([0.0, 2.5, 5.0]))
        else:
            base_mult = float(rng.uniform(0.84, 0.98))
            lead_days = int(rng.integers(10, 28))
            discount_pct = float(rng.choice([5.0, 7.5, 10.0]))

        if is_over_budget:
            base_mult *= float(rng.uniform(1.22, 1.40))

        pr_items: list[ProcurementRequestItem] = list(pr.items)
        if is_incomplete:
            pr_items = pr_items[:-1]

        subtotal = Decimal("0.00")
        item_payloads: list[dict[str, object]] = []

        for item_idx, pr_item in enumerate(pr_items):
            qty = pr_item.quantity
            if is_partial_qty and item_idx == 0 and qty > Decimal("2"):
                qty = (qty * Decimal("0.60")).quantize(Decimal("0.001"))

            est_price = pr_item.estimated_unit_price or Decimal("500.00")
            unit_price = (
                est_price * Decimal(str(round(base_mult * (1.0 - discount_pct / 100.0), 4)))
            ).quantize(Decimal("0.01"))
            line_total = (qty * unit_price).quantize(Decimal("0.01"))
            subtotal += line_total

            if is_missing_specs:
                specs: dict[str, object] = {}
            elif is_spec_mismatch and item_idx == 0:
                specs = dict(pr_item.specifications)
                specs["grade"] = "NON-STANDARD-ALT"
                specs["spec_mismatch"] = True
            else:
                specs = dict(pr_item.specifications)

            item_payloads.append(
                {
                    "pr_id": pr.id,
                    "pr_item_id": pr_item.id,
                    "material_id": pr_item.material_id,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "line_total": line_total,
                    "lead_time_days": lead_days,
                    "specifications": specs,
                }
            )

        tax_rate = Decimal(str(rng.choice([0.12, 0.18])))
        tax_amount = (subtotal * tax_rate).quantize(Decimal("0.01"))
        shipping_amount = Decimal(str(int(rng.integers(15, 120)) * 100))
        total_amount = (subtotal + tax_amount + shipping_amount).quantize(Decimal("0.01"))

        quotations.append(
            Quotation(
                procurement_request_id=pr.id,
                vendor_id=vendor.id,
                quotation_number=f"QT-{vendor.vendor_code}-{idx + 1:06d}",
                quotation_date=q_date,
                valid_until=valid_until,
                status=q_status,
                subtotal_amount=subtotal,
                tax_amount=tax_amount,
                shipping_amount=shipping_amount,
                total_amount=total_amount,
                currency="INR",
                delivery_lead_days=lead_days,
                payment_terms=f"Net {vendor.payment_terms_days} days",
                terms_and_conditions={
                    "discount_pct": discount_pct,
                    "tax_rate_pct": float(tax_rate * 100),
                    "freight_mode": "vendor_arranged",
                    "scenario_tags": scenarios,
                },
            )
        )
        planned_q_items.append(item_payloads)

    session.add_all(quotations)
    session.flush()

    q_item_objects: list[QuotationItem] = []
    for quotation, payloads in zip(quotations, planned_q_items, strict=True):
        for payload in payloads:
            q_item_objects.append(
                QuotationItem(
                    quotation_id=quotation.id,
                    procurement_request_id=int(payload["pr_id"]),  # type: ignore[arg-type]
                    procurement_request_item_id=int(payload["pr_item_id"]),  # type: ignore[arg-type]
                    material_id=int(payload["material_id"]),  # type: ignore[arg-type]
                    quantity=payload["quantity"],  # type: ignore[arg-type]
                    unit_price=payload["unit_price"],  # type: ignore[arg-type]
                    line_total=payload["line_total"],  # type: ignore[arg-type]
                    currency="INR",
                    lead_time_days=int(payload["lead_time_days"]),  # type: ignore[arg-type]
                    specifications=payload["specifications"],  # type: ignore[arg-type]
                )
            )

    session.add_all(q_item_objects)
    session.flush()
    return quotations
