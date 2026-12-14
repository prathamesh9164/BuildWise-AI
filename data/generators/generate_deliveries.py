"""Generator for synthetic deliveries and delivery line items."""

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.deliveries import Delivery, DeliveryItem
from app.models.orders import PurchaseOrder
from app.models.users import User


def generate_deliveries(
    session: Session,
    count: int,
    purchase_orders: list[PurchaseOrder],
    users: list[User],
    vendor_tiers: dict[int, str],
    rng: np.random.Generator,
) -> list[Delivery]:
    """Generate `count` deliveries with vendor-tier-driven timeliness and quantities."""
    receivers = [
        u for u in users if u.role in {"site_engineer", "procurement_officer"}
    ] or users

    deliveries: list[Delivery] = []
    # Track remaining quantity per purchase_order_item_id so cumulative receipts never exceed ordered qty
    remaining_qty_by_po_item: dict[int, Decimal] = {}
    for po in purchase_orders:
        for po_item in po.items:
            remaining_qty_by_po_item[po_item.id] = po_item.quantity

    selected_pos = [purchase_orders[idx % len(purchase_orders)] for idx in range(count)]

    for idx, po in enumerate(selected_pos):
        receiver = receivers[idx % len(receivers)]
        tier = vendor_tiers.get(po.vendor_id, "standard")

        if tier == "reliable_high_quality":
            delay_days = int(rng.choice([-1, 0, 0, 1]))
        elif tier == "standard":
            delay_days = int(rng.choice([0, 1, 2, 4]))
        else:
            delay_days = int(rng.integers(3, 12))

        base_date = po.expected_delivery_date or (po.order_date + timedelta(days=7))
        delivery_date = max(po.order_date, base_date + timedelta(days=delay_days))
        received_at = datetime.combine(delivery_date, time(10, 30), tzinfo=timezone.utc)

        deliveries.append(
            Delivery(
                delivery_number=f"DEL-2026-{idx + 1:05d}",
                purchase_order_id=po.id,
                vendor_id=po.vendor_id,
                received_by_id=receiver.id,
                delivery_date=delivery_date,
                received_at=received_at,
                status="received" if delay_days <= 2 else "received_delayed",
                challan_number=f"CH-SYN-{idx + 1:06d}",
                notes=(
                    "On-time site receipt."
                    if delay_days <= 0
                    else f"Delivered {delay_days} day(s) after expected date."
                ),
            )
        )

    session.add_all(deliveries)
    session.flush()

    delivery_items: list[DeliveryItem] = []
    for delivery, po in zip(deliveries, selected_pos, strict=True):
        is_partial = po.status == "partially_received"
        for po_item in po.items:
            avail = remaining_qty_by_po_item.get(po_item.id, Decimal("0.000"))
            if avail <= Decimal("0.000"):
                continue

            if is_partial and avail > Decimal("2.000"):
                recv = (avail * Decimal("0.75")).quantize(Decimal("0.001"))
            else:
                recv = avail

            if recv <= Decimal("0.000"):
                continue

            remaining_qty_by_po_item[po_item.id] = avail - recv
            delivery_items.append(
                DeliveryItem(
                    delivery_id=delivery.id,
                    purchase_order_item_id=po_item.id,
                    received_quantity=recv,
                    unit_of_measure=po_item.unit_of_measure,
                    condition_notes="Intact packaging" if delivery.status == "received" else "Delayed arrival checked",
                )
            )

    session.add_all(delivery_items)
    session.flush()
    return deliveries
