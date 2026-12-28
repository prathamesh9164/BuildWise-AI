"""User ORM model."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, Identity, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.audit import AuditLog
    from app.models.auth import RefreshToken, StagedQuotationDocument, WorkflowThread
    from app.models.decisions import ProcurementDecision
    from app.models.deliveries import Delivery, QualityInspection
    from app.models.knowledge import ProcurementPolicy
    from app.models.orders import PurchaseOrder
    from app.models.procurement import ProcurementRequest
    from app.models.projects import Project


class User(TimestampMixin, Base):
    """System user participating in construction procurement workflows."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", index=True, nullable=False
    )
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    managed_projects: Mapped[list["Project"]] = relationship(
        back_populates="manager"
    )
    procurement_requests: Mapped[list["ProcurementRequest"]] = relationship(
        back_populates="requester"
    )
    created_purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(
        back_populates="created_by"
    )
    received_deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="received_by"
    )
    quality_inspections: Mapped[list["QualityInspection"]] = relationship(
        back_populates="inspector"
    )
    owned_policies: Mapped[list["ProcurementPolicy"]] = relationship(
        back_populates="owner"
    )
    approved_decisions: Mapped[list["ProcurementDecision"]] = relationship(
        foreign_keys="ProcurementDecision.approved_by_id",
        back_populates="approved_by",
    )
    created_decisions: Mapped[list["ProcurementDecision"]] = relationship(
        foreign_keys="ProcurementDecision.created_by_id",
        back_populates="created_by",
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    workflow_threads: Mapped[list["WorkflowThread"]] = relationship(
        back_populates="owner"
    )
    staged_documents: Mapped[list["StagedQuotationDocument"]] = relationship(
        back_populates="owner"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="actor_user"
    )
