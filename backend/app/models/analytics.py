"""Material price history and vendor performance snapshot ORM models."""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.materials import Material
    from app.models.vendors import Vendor


class MaterialPriceHistory(Base):
    """Historical price observation for a material."""

    __tablename__ = "material_price_history"
    __table_args__ = (
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        Index(
            "ix_material_price_history_material_date",
            "material_id",
            "effective_date",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    material_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("materials.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    vendor_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    effective_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_reference_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    material: Mapped["Material"] = relationship(back_populates="price_history")
    vendor: Mapped["Vendor | None"] = relationship(back_populates="price_history")


class VendorPerformanceSnapshot(Base):
    """Periodic vendor performance evaluation snapshot."""

    __tablename__ = "vendor_performance_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "vendor_id",
            "snapshot_date",
            name="uq_vendor_performance_vendor_date",
        ),
        CheckConstraint(
            "on_time_delivery_rate >= 0 AND on_time_delivery_rate <= 100",
            name="on_time_rate_range",
        ),
        CheckConstraint(
            "quality_acceptance_rate >= 0 AND quality_acceptance_rate <= 100",
            name="quality_rate_range",
        ),
        CheckConstraint(
            "price_competitiveness_score >= 0 AND price_competitiveness_score <= 100",
            name="price_score_range",
        ),
        CheckConstraint(
            "overall_score >= 0 AND overall_score <= 100",
            name="overall_score_range",
        ),
        CheckConstraint(
            "total_orders_evaluated >= 0",
            name="total_orders_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    vendor_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    snapshot_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    on_time_delivery_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False
    )
    quality_acceptance_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False
    )
    price_competitiveness_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False
    )
    overall_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    total_orders_evaluated: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    metrics_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    vendor: Mapped["Vendor"] = relationship(back_populates="performance_snapshots")
