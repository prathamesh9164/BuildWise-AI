"""Procurement decision and vendor evaluation ORM models."""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.procurement import ProcurementRequest
    from app.models.quotations import Quotation
    from app.models.users import User
    from app.models.vendors import Vendor


class ProcurementDecision(TimestampMixin, Base):
    """Recorded procurement recommendation and approval decision."""

    __tablename__ = "procurement_decisions"
    __table_args__ = (
        CheckConstraint(
            "recommended_total_amount IS NULL OR recommended_total_amount >= 0",
            name="recommended_total_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    procurement_request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procurement_requests.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    recommended_vendor_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    recommended_quotation_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("quotations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    approved_by_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    thread_id: Mapped[str | None] = mapped_column(
        String(100), unique=True, index=True, nullable=True
    )
    workflow_status: Mapped[str | None] = mapped_column(
        String(40), index=True, nullable=True
    )
    workflow_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    decision_status: Mapped[str] = mapped_column(
        String(40),
        default="proposed",
        server_default="proposed",
        index=True,
        nullable=False,
    )
    recommended_total_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_factors: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    procurement_request: Mapped["ProcurementRequest"] = relationship(
        back_populates="decisions"
    )
    recommended_vendor: Mapped["Vendor | None"] = relationship(
        back_populates="recommended_decisions"
    )
    recommended_quotation: Mapped["Quotation | None"] = relationship(
        back_populates="recommended_in_decisions"
    )
    approved_by: Mapped["User | None"] = relationship(
        foreign_keys=[approved_by_id],
        back_populates="approved_decisions",
    )
    created_by: Mapped["User"] = relationship(
        foreign_keys=[created_by_id],
        back_populates="created_decisions",
    )
    vendor_evaluations: Mapped[list["DecisionVendorEvaluation"]] = relationship(
        back_populates="procurement_decision", cascade="all, delete-orphan"
    )


class DecisionVendorEvaluation(Base):
    """Per-vendor evaluation breakdown linked to a procurement decision."""

    __tablename__ = "decision_vendor_evaluations"
    __table_args__ = (
        UniqueConstraint(
            "procurement_decision_id",
            "vendor_id",
            name="uq_decision_vendor_eval_decision_vendor",
        ),
        CheckConstraint(
            "quoted_total_amount IS NULL OR quoted_total_amount >= 0",
            name="quoted_total_non_negative",
        ),
        CheckConstraint("rank > 0", name="rank_positive"),
        CheckConstraint(
            "price_score >= 0 AND price_score <= 100",
            name="price_score_range",
        ),
        CheckConstraint(
            "delivery_score >= 0 AND delivery_score <= 100",
            name="delivery_score_range",
        ),
        CheckConstraint(
            "quality_score >= 0 AND quality_score <= 100",
            name="quality_score_range",
        ),
        CheckConstraint(
            "compliance_score >= 0 AND compliance_score <= 100",
            name="compliance_score_range",
        ),
        CheckConstraint(
            "composite_score >= 0 AND composite_score <= 100",
            name="composite_score_range",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    procurement_decision_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procurement_decisions.id", ondelete="CASCADE"),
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
        ForeignKey("quotations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    quoted_total_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    price_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    delivery_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    quality_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    compliance_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    composite_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    is_selected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    evaluation_notes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    procurement_decision: Mapped["ProcurementDecision"] = relationship(
        back_populates="vendor_evaluations"
    )
    vendor: Mapped["Vendor"] = relationship(back_populates="decision_evaluations")
    quotation: Mapped["Quotation | None"] = relationship(
        back_populates="decision_evaluations"
    )
