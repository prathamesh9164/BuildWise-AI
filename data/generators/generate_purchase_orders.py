"""Generator for synthetic purchase orders and purchase order line items."""

from datetime import timedelta

import numpy as np
from sqlalchemy.orm import Session

from app.models.orders import PurchaseOrder, PurchaseOrderItem
from app.models.quotations import Quotation
from app.models.users import User
from data.generators.config import REFERENCE_DATE


def generate_purchase_orders(
    session: Session,
    count: int,
    quotations: list[Quotation],
    users: list[User],
    rng: np.random.Generator,
) -> list[PurchaseOrder]:
    """Generate `count` purchase orders linked to valid non-expired quotations."""
    officers = [
        u for u in users if u.role in {"procurement_officer", "project_manager"}
    ] or users

    # Prefer valid (non-expired) quotations, one per procurement request where possible
    eligible_quotes = [q for q in quotations if q.status != "expired"]
    seen_prs: set[int] = set()
    selected_quotes: list[Quotation] = []

    for q in eligible_quotes:
        if q.procurement_request_id not in seen_prs:
            selected_quotes.append(q)
            seen_prs.add(q.procurement_request_id)
        if len(selected_quotes) >= count:
            break

    # If more POs are requested than unique PRs, allow additional eligible quotes
    if len(selected_quotes) < count:
        for q in eligible_quotes:
            if q not in selected_quotes:
                selected_quotes.append(q)
            if len(selected_quotes) >= count:
                break

    if len(selected_quotes) < count:
        raise ValueError(
            f"Only {len(selected_quotes)} eligible non-expired quotations available for {count} POs."
        )

    purchase_orders: list[PurchaseOrder] = []
    for idx, quote in enumerate(selected_quotes[:count]):
        officer = officers[idx % len(officers)]
        order_date = min(
            quote.valid_until,
            max(quote.quotation_date, REFERENCE_DATE - timedelta(days=int(rng.integers(0, 10)))),
        )
        lead_days = quote.delivery_lead_days if quote.delivery_lead_days is not None else 7
        expected_delivery = order_date + timedelta(days=lead_days)

        purchase_orders.append(
            PurchaseOrder(
                po_number=f"PO-2026-{idx + 1:05d}",
                procurement_request_id=quote.procurement_request_id,
                project_id=quote.procurement_request.project_id,
                vendor_id=quote.vendor_id,
                quotation_id=quote.id,
                created_by_id=officer.id,
                order_date=order_date,
                expected_delivery_date=expected_delivery,
                status="issued" if idx % 5 != 0 else "partially_received",
                subtotal_amount=quote.subtotal_amount,
                tax_amount=quote.tax_amount,
                shipping_amount=quote.shipping_amount,
                total_amount=quote.total_amount,
                currency=quote.currency,
                shipping_address=quote.procurement_request.project.location,
            )
        )

    session.add_all(purchase_orders)
    session.flush()

    po_items: list[PurchaseOrderItem] = []
    for po, quote in zip(purchase_orders, selected_quotes[:count], strict=True):
        for line_no, q_item in enumerate(quote.items, start=1):
            po_items.append(
                PurchaseOrderItem(
                    purchase_order_id=po.id,
                    quotation_item_id=q_item.id,
                    material_id=q_item.material_id,
                    line_number=line_no,
                    quantity=q_item.quantity,
                    unit_of_measure=q_item.procurement_request_item.unit_of_measure,
                    unit_price=q_item.unit_price,
                    line_total=q_item.line_total,
                    currency=q_item.currency,
                )
            )

    session.add_all(po_items)
    session.flush()
    return purchase_orders
