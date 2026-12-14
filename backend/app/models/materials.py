"""Material category and material ORM models."""

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.analytics import MaterialPriceHistory
    from app.models.orders import PurchaseOrderItem
    from app.models.procurement import ProcurementRequestItem
    from app.models.quotations import QuotationItem


class MaterialCategory(TimestampMixin, Base):
    """Hierarchical category for construction materials."""

    __tablename__ = "material_categories"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_category_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("material_categories.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    parent_category: Mapped["MaterialCategory | None"] = relationship(
        remote_side="MaterialCategory.id",
        back_populates="subcategories",
    )
    subcategories: Mapped[list["MaterialCategory"]] = relationship(
        back_populates="parent_category"
    )
    materials: Mapped[list["Material"]] = relationship(back_populates="category")


class Material(TimestampMixin, Base):
    """Catalog item for a construction material."""

    __tablename__ = "materials"
    __table_args__ = (
        CheckConstraint(
            "standard_unit_price IS NULL OR standard_unit_price >= 0",
            name="standard_unit_price_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    sku: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    category_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("material_categories.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    unit_of_measure: Mapped[str] = mapped_column(String(30), nullable=False)
    standard_unit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="INR", server_default="INR", nullable=False
    )
    specifications: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", index=True, nullable=False
    )

    category: Mapped["MaterialCategory"] = relationship(back_populates="materials")
    price_history: Mapped[list["MaterialPriceHistory"]] = relationship(
        back_populates="material"
    )
    procurement_request_items: Mapped[list["ProcurementRequestItem"]] = relationship(
        back_populates="material"
    )
    quotation_items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="material"
    )
    purchase_order_items: Mapped[list["PurchaseOrderItem"]] = relationship(
        back_populates="material"
    )
