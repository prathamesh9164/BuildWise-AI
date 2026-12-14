"""Purchase order and purchase order item ORM models."""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.deliveries import Delivery, DeliveryItem
    from app.models.materials import Material
    from app.models.procurement import ProcurementRequest
    from app.models.projects import Project
    from app.models.quotations import Quotation, QuotationItem
    from app.models.users import User
    from app.models.vendors import Vendor


class PurchaseOrder(TimestampMixin, Base):
    """Formal purchase order issued to a vendor."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["quotation_id", "vendor_id"],
            ["quotations.id", "quotations.vendor_id"],
            name="fk_purchase_orders_quotation_vendor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "expected_delivery_date IS NULL OR expected_delivery_date >= order_date",
            name="expected_delivery_after_order_date",
        ),
        CheckConstraint("subtotal_amount >= 0", name="subtotal_non_negative"),
        CheckConstraint("tax_amount >= 0", name="tax_non_negative"),
        CheckConstraint("shipping_amount >= 0", name="shipping_non_negative"),
        CheckConstraint("total_amount >= 0", name="total_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    po_number: Mapped[str] = mapped_column(
        String(60), unique=True, index=True, nullable=False
    )
    procurement_request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procurement_requests.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("projects.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    vendor_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    quotation_id: Mapped[int | None] = mapped_column(
        BigInteger,
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    order_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(40), default="draft", server_default="draft", index=True, nullable=False
    )
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    shipping_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    shipping_address: Mapped[str | None] = mapped_column(Text, nullable=True)

    procurement_request: Mapped["ProcurementRequest"] = relationship(
        back_populates="purchase_orders"
    )
    project: Mapped["Project"] = relationship(back_populates="purchase_orders")
    vendor: Mapped["Vendor"] = relationship(
        back_populates="purchase_orders",
        overlaps="quotation,purchase_orders",
    )
    quotation: Mapped["Quotation | None"] = relationship(
        back_populates="purchase_orders",
        overlaps="vendor,purchase_orders",
    )
    created_by: Mapped["User"] = relationship(
        back_populates="created_purchase_orders"
    )
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan"
    )
    deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="purchase_order"
    )


class PurchaseOrderItem(TimestampMixin, Base):
    """Line item belonging to a purchase order."""

    __tablename__ = "purchase_order_items"
    __table_args__ = (
        UniqueConstraint(
            "purchase_order_id",
            "line_number",
            name="uq_po_items_po_id_line_number",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("line_number > 0", name="line_number_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("line_total >= 0", name="line_total_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    quotation_item_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("quotation_items.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    material_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("materials.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(30), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="items")
    quotation_item: Mapped["QuotationItem | None"] = relationship(
        back_populates="purchase_order_items"
    )
    material: Mapped["Material"] = relationship(back_populates="purchase_order_items")
    delivery_items: Mapped[list["DeliveryItem"]] = relationship(
        back_populates="purchase_order_item"
    )
