"""Delivery, delivery item, and quality inspection ORM models."""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.orders import PurchaseOrder, PurchaseOrderItem
    from app.models.users import User
    from app.models.vendors import Vendor


class Delivery(TimestampMixin, Base):
    """Physical shipment received against a purchase order."""

    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    delivery_number: Mapped[str] = mapped_column(
        String(60), unique=True, index=True, nullable=False
    )
    purchase_order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("purchase_orders.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    vendor_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    received_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    delivery_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="received",
        server_default="received",
        index=True,
        nullable=False,
    )
    challan_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="deliveries")
    vendor: Mapped["Vendor"] = relationship(back_populates="deliveries")
    received_by: Mapped["User"] = relationship(back_populates="received_deliveries")
    items: Mapped[list["DeliveryItem"]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan"
    )


class DeliveryItem(TimestampMixin, Base):
    """Received line item within a delivery."""

    __tablename__ = "delivery_items"
    __table_args__ = (
        UniqueConstraint(
            "delivery_id",
            "purchase_order_item_id",
            name="uq_delivery_items_delivery_po_item",
        ),
        CheckConstraint("received_quantity > 0", name="received_quantity_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    delivery_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("deliveries.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    purchase_order_item_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("purchase_order_items.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(30), nullable=False)
    condition_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    delivery: Mapped["Delivery"] = relationship(back_populates="items")
    purchase_order_item: Mapped["PurchaseOrderItem"] = relationship(
        back_populates="delivery_items"
    )
    quality_inspections: Mapped[list["QualityInspection"]] = relationship(
        back_populates="delivery_item", cascade="all, delete-orphan"
    )


class QualityInspection(TimestampMixin, Base):
    """Quality inspection record for a delivered item."""

    __tablename__ = "quality_inspections"
    __table_args__ = (
        CheckConstraint("inspected_quantity > 0", name="inspected_quantity_positive"),
        CheckConstraint("accepted_quantity >= 0", name="accepted_non_negative"),
        CheckConstraint("rejected_quantity >= 0", name="rejected_non_negative"),
        CheckConstraint(
            "rejected_quantity <= inspected_quantity",
            name="rejected_lte_inspected",
        ),
        CheckConstraint(
            "accepted_quantity <= inspected_quantity",
            name="accepted_lte_inspected",
        ),
        CheckConstraint(
            "accepted_quantity + rejected_quantity <= inspected_quantity",
            name="accepted_plus_rejected_lte_inspected",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    delivery_item_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("delivery_items.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    inspector_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    inspected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    inspected_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False
    )
    accepted_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    rejected_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    inspection_status: Mapped[str] = mapped_column(
        String(40),
        default="passed",
        server_default="passed",
        index=True,
        nullable=False,
    )
    defect_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    delivery_item: Mapped["DeliveryItem"] = relationship(
        back_populates="quality_inspections"
    )
    inspector: Mapped["User"] = relationship(back_populates="quality_inspections")
