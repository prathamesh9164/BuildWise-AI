"""Service-layer validation for cross-table and transactional business rules."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.deliveries import DeliveryItem
from app.models.knowledge import ProcurementPolicy
from app.models.orders import PurchaseOrderItem
from app.models.procurement import ProcurementRequestItem
from app.models.quotations import Quotation


class DomainValidationError(ValueError):
    """Raised when a cross-table or transactional business rule is violated."""


def validate_quotation_item_request_match(
    session: Session,
    quotation_id: int,
    procurement_request_item_id: int,
) -> None:
    """Ensure a quotation item links a quotation and PR item from the same request."""
    quotation_pr_id = session.scalar(
        select(Quotation.procurement_request_id).where(Quotation.id == quotation_id)
    )
    if quotation_pr_id is None:
        raise DomainValidationError(f"Quotation {quotation_id} does not exist.")

    pr_item_pr_id = session.scalar(
        select(ProcurementRequestItem.procurement_request_id).where(
            ProcurementRequestItem.id == procurement_request_item_id
        )
    )
    if pr_item_pr_id is None:
        raise DomainValidationError(
            f"ProcurementRequestItem {procurement_request_item_id} does not exist."
        )

    if quotation_pr_id != pr_item_pr_id:
        raise DomainValidationError(
            "Quotation item must belong to the same procurement request as its quotation."
        )


def validate_purchase_order_quotation_vendor(
    session: Session,
    vendor_id: int,
    quotation_id: int | None,
) -> None:
    """Ensure a purchase order referencing a quotation belongs to the same vendor."""
    if quotation_id is None:
        return

    quotation_vendor_id = session.scalar(
        select(Quotation.vendor_id).where(Quotation.id == quotation_id)
    )
    if quotation_vendor_id is None:
        raise DomainValidationError(f"Quotation {quotation_id} does not exist.")

    if quotation_vendor_id != vendor_id:
        raise DomainValidationError(
            "Purchase order must reference a quotation from the same vendor."
        )


def validate_delivery_quantity_within_ordered(
    session: Session,
    purchase_order_item_id: int,
    additional_received_quantity: Decimal,
) -> None:
    """Ensure cumulative received delivery quantities do not exceed ordered quantity."""
    if additional_received_quantity <= Decimal("0"):
        raise DomainValidationError("Received quantity must be greater than zero.")

    po_item = session.scalar(
        select(PurchaseOrderItem)
        .where(PurchaseOrderItem.id == purchase_order_item_id)
        .with_for_update()
    )
    if po_item is None:
        raise DomainValidationError(
            f"PurchaseOrderItem {purchase_order_item_id} does not exist."
        )

    already_received = session.scalar(
        select(func.coalesce(func.sum(DeliveryItem.received_quantity), Decimal("0.000")))
        .where(DeliveryItem.purchase_order_item_id == purchase_order_item_id)
    ) or Decimal("0.000")

    if already_received + additional_received_quantity > po_item.quantity:
        raise DomainValidationError(
            f"Cumulative received quantity ({already_received + additional_received_quantity}) "
            f"exceeds ordered quantity ({po_item.quantity}) for PO item {purchase_order_item_id}."
        )


def get_effective_policies(
    session: Session,
    as_of_date: date | None = None,
) -> list[ProcurementPolicy]:
    """Return active procurement policies effective on the given date."""
    target_date = as_of_date or date.today()
    stmt = (
        select(ProcurementPolicy)
        .where(
            ProcurementPolicy.is_active.is_(True),
            ProcurementPolicy.effective_from <= target_date,
            or_(
                ProcurementPolicy.effective_to.is_(None),
                ProcurementPolicy.effective_to >= target_date,
            ),
        )
        .order_by(ProcurementPolicy.policy_code.asc())
    )
    return list(session.scalars(stmt).all())
