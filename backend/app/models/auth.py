"""Authentication, workflow thread ownership, and staged document ORM models."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.procurement import ProcurementRequest
    from app.models.users import User


class RefreshToken(Base):
    """Rotating refresh token record stored as SHA-256 hash."""

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    jti: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    replaced_by_jti: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="refresh_tokens")


class WorkflowThread(TimestampMixin, Base):
    """Ownership record associating a LangGraph thread_id with an authenticated user."""

    __tablename__ = "workflow_threads"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    thread_id: Mapped[str] = mapped_column(
        String(100), unique=True, index=True, nullable=False
    )
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    procurement_request_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("procurement_requests.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    workflow_status: Mapped[str | None] = mapped_column(
        String(40), index=True, nullable=True
    )

    owner: Mapped["User"] = relationship(back_populates="workflow_threads")
    procurement_request: Mapped["ProcurementRequest | None"] = relationship()


class StagedQuotationDocument(TimestampMixin, Base):
    """Ownership and lifecycle metadata for uploaded quotation documents."""

    __tablename__ = "staged_quotation_documents"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="uploaded", server_default="uploaded", index=True, nullable=False
    )

    owner: Mapped["User"] = relationship(back_populates="staged_documents")
