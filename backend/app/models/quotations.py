"""Vendor quotation and quotation item ORM models."""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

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
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.decisions import DecisionVendorEvaluation, ProcurementDecision
    from app.models.materials import Material
    from app.models.orders import PurchaseOrder, PurchaseOrderItem
    from app.models.procurement import ProcurementRequest, ProcurementRequestItem
    from app.models.vendors import Vendor


class Quotation(TimestampMixin, Base):
    """Vendor quotation submitted in response to a procurement request."""

    __tablename__ = "quotations"
    __table_args__ = (
        UniqueConstraint(
            "vendor_id",
            "quotation_number",
            name="uq_quotations_vendor_quotation_number",
        ),
        UniqueConstraint(
            "id",
            "procurement_request_id",
            name="uq_quotations_id_pr_id",
        ),
        UniqueConstraint(
            "id",
            "vendor_id",
            name="uq_quotations_id_vendor_id",
        ),
        CheckConstraint(
            "valid_until >= quotation_date",
            name="valid_until_gte_quotation_date",
        ),
        CheckConstraint("subtotal_amount >= 0", name="subtotal_non_negative"),
        CheckConstraint("tax_amount >= 0", name="tax_non_negative"),
        CheckConstraint("shipping_amount >= 0", name="shipping_non_negative"),
        CheckConstraint("total_amount >= 0", name="total_non_negative"),
        CheckConstraint(
            "delivery_lead_days IS NULL OR delivery_lead_days >= 0",
            name="delivery_lead_days_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    procurement_request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procurement_requests.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    vendor_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    quotation_number: Mapped[str] = mapped_column(String(80), nullable=False)
    quotation_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(40),
        default="submitted",
        server_default="submitted",
        index=True,
        nullable=False,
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
    delivery_lead_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(150), nullable=True)
    terms_and_conditions: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )

    procurement_request: Mapped["ProcurementRequest"] = relationship(
        back_populates="quotations"
    )
    vendor: Mapped["Vendor"] = relationship(back_populates="quotations")
    items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="quotation",
        cascade="all, delete-orphan",
        overlaps="quotation_items",
    )
    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(
        back_populates="quotation",
        overlaps="vendor",
    )
    recommended_in_decisions: Mapped[list["ProcurementDecision"]] = relationship(
        back_populates="recommended_quotation"
    )
    decision_evaluations: Mapped[list["DecisionVendorEvaluation"]] = relationship(
        back_populates="quotation"
    )


class QuotationItem(TimestampMixin, Base):
    """Line item within a vendor quotation, tied to the same procurement request."""

    __tablename__ = "quotation_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["quotation_id", "procurement_request_id"],
            ["quotations.id", "quotations.procurement_request_id"],
            name="fk_quotation_items_quotation_pr",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["procurement_request_item_id", "procurement_request_id"],
            [
                "procurement_request_items.id",
                "procurement_request_items.procurement_request_id",
            ],
            name="fk_quotation_items_pr_item_pr",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("line_total >= 0", name="line_total_non_negative"),
        CheckConstraint(
            "lead_time_days IS NULL OR lead_time_days >= 0",
            name="lead_time_days_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    quotation_id: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    procurement_request_id: Mapped[int] = mapped_column(
        BigInteger, index=True, nullable=False
    )
    procurement_request_item_id: Mapped[int] = mapped_column(
        BigInteger, index=True, nullable=False
    )
    material_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("materials.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    specifications: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )

    quotation: Mapped["Quotation"] = relationship(
        back_populates="items",
        overlaps="quotation_items",
    )
    procurement_request_item: Mapped["ProcurementRequestItem"] = relationship(
        back_populates="quotation_items",
        overlaps="items,quotation",
    )
    material: Mapped["Material"] = relationship(back_populates="quotation_items")
    purchase_order_items: Mapped[list["PurchaseOrderItem"]] = relationship(
        back_populates="quotation_item"
    )
