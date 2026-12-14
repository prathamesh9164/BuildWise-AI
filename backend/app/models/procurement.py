"""Procurement request and item ORM models."""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.decisions import ProcurementDecision
    from app.models.materials import Material
    from app.models.orders import PurchaseOrder
    from app.models.projects import Project
    from app.models.quotations import Quotation, QuotationItem
    from app.models.users import User


class ProcurementRequest(TimestampMixin, Base):
    """Material requisition submitted for a construction project."""

    __tablename__ = "procurement_requests"
    __table_args__ = (
        CheckConstraint(
            "estimated_budget IS NULL OR estimated_budget >= 0",
            name="estimated_budget_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    request_number: Mapped[str] = mapped_column(
        String(60), unique=True, index=True, nullable=False
    )
    project_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("projects.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    requester_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(
        String(30), default="medium", server_default="medium", index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40), default="draft", server_default="draft", index=True, nullable=False
    )
    required_by_date: Mapped[date] = mapped_column(Date, nullable=False)
    estimated_budget: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )

    project: Mapped["Project"] = relationship(back_populates="procurement_requests")
    requester: Mapped["User"] = relationship(back_populates="procurement_requests")
    items: Mapped[list["ProcurementRequestItem"]] = relationship(
        back_populates="procurement_request", cascade="all, delete-orphan"
    )
    quotations: Mapped[list["Quotation"]] = relationship(
        back_populates="procurement_request"
    )
    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(
        back_populates="procurement_request"
    )
    decisions: Mapped[list["ProcurementDecision"]] = relationship(
        back_populates="procurement_request"
    )


class ProcurementRequestItem(TimestampMixin, Base):
    """Line item belonging to a procurement request."""

    __tablename__ = "procurement_request_items"
    __table_args__ = (
        UniqueConstraint(
            "procurement_request_id",
            "line_number",
            name="uq_pr_items_pr_id_line_number",
        ),
        UniqueConstraint(
            "id",
            "procurement_request_id",
            name="uq_pr_items_id_pr_id",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("line_number > 0", name="line_number_positive"),
        CheckConstraint(
            "estimated_unit_price IS NULL OR estimated_unit_price >= 0",
            name="estimated_unit_price_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    procurement_request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procurement_requests.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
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
    estimated_unit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    technical_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    specifications: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )

    procurement_request: Mapped["ProcurementRequest"] = relationship(
        back_populates="items"
    )
    material: Mapped["Material"] = relationship(
        back_populates="procurement_request_items"
    )
    quotation_items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="procurement_request_item",
        overlaps="quotation,items",
    )
