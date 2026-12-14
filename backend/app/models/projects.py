"""Project ORM model."""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Identity,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.orders import PurchaseOrder
    from app.models.procurement import ProcurementRequest
    from app.models.users import User


class Project(TimestampMixin, Base):
    """Construction project requiring material procurement."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "budget_amount IS NULL OR budget_amount >= 0",
            name="budget_non_negative",
        ),
        CheckConstraint(
            "target_end_date IS NULL OR start_date IS NULL "
            "OR target_end_date >= start_date",
            name="target_end_after_start",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_code: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    project_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="active", server_default="active", index=True, nullable=False
    )
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    budget_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    manager_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )

    manager: Mapped["User"] = relationship(back_populates="managed_projects")
    procurement_requests: Mapped[list["ProcurementRequest"]] = relationship(
        back_populates="project"
    )
    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(
        back_populates="project"
    )
