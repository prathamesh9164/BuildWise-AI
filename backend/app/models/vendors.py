"""Vendor and vendor document ORM models."""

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
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.analytics import MaterialPriceHistory, VendorPerformanceSnapshot
    from app.models.decisions import DecisionVendorEvaluation, ProcurementDecision
    from app.models.deliveries import Delivery
    from app.models.orders import PurchaseOrder
    from app.models.quotations import Quotation


class Vendor(TimestampMixin, Base):
    """Supplier or subcontractor providing construction materials."""

    __tablename__ = "vendors"
    __table_args__ = (
        CheckConstraint("payment_terms_days >= 0", name="payment_terms_non_negative"),
        CheckConstraint(
            "credit_limit IS NULL OR credit_limit >= 0",
            name="credit_limit_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    vendor_code: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    legal_name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    trade_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    tax_id: Mapped[str | None] = mapped_column(
        String(50), unique=True, nullable=True
    )
    contact_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str] = mapped_column(
        String(80), default="India", server_default="India", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40), default="active", server_default="active", index=True, nullable=False
    )
    payment_terms_days: Mapped[int] = mapped_column(
        Integer, default=30, server_default="30", nullable=False
    )
    credit_limit: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    capabilities: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )

    documents: Mapped[list["VendorDocument"]] = relationship(
        back_populates="vendor", cascade="all, delete-orphan"
    )
    quotations: Mapped[list["Quotation"]] = relationship(back_populates="vendor")
    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(
        back_populates="vendor",
        overlaps="quotation,purchase_orders",
    )
    deliveries: Mapped[list["Delivery"]] = relationship(back_populates="vendor")
    price_history: Mapped[list["MaterialPriceHistory"]] = relationship(
        back_populates="vendor"
    )
    performance_snapshots: Mapped[list["VendorPerformanceSnapshot"]] = relationship(
        back_populates="vendor", cascade="all, delete-orphan"
    )
    recommended_decisions: Mapped[list["ProcurementDecision"]] = relationship(
        back_populates="recommended_vendor"
    )
    decision_evaluations: Mapped[list["DecisionVendorEvaluation"]] = relationship(
        back_populates="vendor"
    )


class VendorDocument(TimestampMixin, Base):
    """Compliance, registration, or certification document for a vendor."""

    __tablename__ = "vendor_documents"
    __table_args__ = (
        UniqueConstraint(
            "vendor_id",
            "document_type",
            "document_number",
            name="uq_vendor_documents_vendor_type_number",
        ),
        CheckConstraint(
            "expiry_date IS NULL OR issue_date IS NULL OR expiry_date >= issue_date",
            name="expiry_after_issue",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    vendor_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(String(80), nullable=False)
    document_number: Mapped[str] = mapped_column(String(100), nullable=False)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(40),
        default="pending",
        server_default="pending",
        index=True,
        nullable=False,
    )
    file_uri: Mapped[str | None] = mapped_column(String(500), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )

    vendor: Mapped["Vendor"] = relationship(back_populates="documents")
