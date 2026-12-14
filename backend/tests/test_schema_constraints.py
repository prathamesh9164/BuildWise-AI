"""Tests for PostgreSQL unique, check, and foreign key constraints."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Delivery,
    DeliveryItem,
    Material,
    MaterialCategory,
    ProcurementRequest,
    ProcurementRequestItem,
    Project,
    PurchaseOrder,
    PurchaseOrderItem,
    QualityInspection,
    Quotation,
    QuotationItem,
    User,
    Vendor,
)


def _seed_core_entities(session: Session) -> dict[str, object]:
    """Create minimal valid parent records for constraint tests."""
    user = User(
        email="buyer@buildwise-synthetic.example",
        full_name="Aarav Mehta",
        role="procurement_officer",
    )
    session.add(user)
    session.flush()

    project = Project(
        project_code="PRJ-001",
        name="Metro Depot Phase 1",
        location="Pune, India",
        project_type="infrastructure",
        manager_id=user.id,
    )
    category = MaterialCategory(code="CAT-CEM", name="Cement & Concrete")
    vendor_a = Vendor(
        vendor_code="VND-001",
        legal_name="Synthetic Build Supplies Pvt Ltd",
        tax_id="27SYNTH0001A1Z5",
    )
    vendor_b = Vendor(
        vendor_code="VND-002",
        legal_name="Synthetic Steel Corp",
        tax_id="27SYNTH0002B1Z9",
    )
    session.add_all([project, category, vendor_a, vendor_b])
    session.flush()

    material = Material(
        sku="MAT-OPC53",
        name="OPC 53 Grade Cement",
        category_id=category.id,
        unit_of_measure="bag",
        standard_unit_price=Decimal("410.00"),
    )
    session.add(material)
    session.flush()

    pr1 = ProcurementRequest(
        request_number="PR-2026-001",
        project_id=project.id,
        requester_id=user.id,
        title="Foundation Cement Batch",
        required_by_date=date(2026, 6, 15),
    )
    pr2 = ProcurementRequest(
        request_number="PR-2026-002",
        project_id=project.id,
        requester_id=user.id,
        title="Superstructure Cement Batch",
        required_by_date=date(2026, 7, 15),
    )
    session.add_all([pr1, pr2])
    session.flush()

    pr1_item = ProcurementRequestItem(
        procurement_request_id=pr1.id,
        material_id=material.id,
        line_number=1,
        quantity=Decimal("100.000"),
        unit_of_measure="bag",
    )
    pr2_item = ProcurementRequestItem(
        procurement_request_id=pr2.id,
        material_id=material.id,
        line_number=1,
        quantity=Decimal("50.000"),
        unit_of_measure="bag",
    )
    session.add_all([pr1_item, pr2_item])
    session.flush()

    return {
        "user": user,
        "project": project,
        "category": category,
        "material": material,
        "vendor_a": vendor_a,
        "vendor_b": vendor_b,
        "pr1": pr1,
        "pr2": pr2,
        "pr1_item": pr1_item,
        "pr2_item": pr2_item,
    }


def test_unique_constraints_enforced(db_session: Session) -> None:
    """Duplicate user email and duplicate vendor quotation numbers are rejected."""
    ctx = _seed_core_entities(db_session)
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    vendor_a: Vendor = ctx["vendor_a"]  # type: ignore[assignment]

    dup_user = User(
        email="buyer@buildwise-synthetic.example",
        full_name="Duplicate User",
        role="site_engineer",
    )
    db_session.add(dup_user)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    ctx = _seed_core_entities(db_session)
    pr1 = ctx["pr1"]  # type: ignore[assignment]
    vendor_a = ctx["vendor_a"]  # type: ignore[assignment]

    q1 = Quotation(
        procurement_request_id=pr1.id,
        vendor_id=vendor_a.id,
        quotation_number="QT-100",
        quotation_date=date(2026, 5, 1),
        valid_until=date(2026, 5, 30),
        subtotal_amount=Decimal("40000.00"),
        total_amount=Decimal("40000.00"),
    )
    q2 = Quotation(
        procurement_request_id=pr1.id,
        vendor_id=vendor_a.id,
        quotation_number="QT-100",
        quotation_date=date(2026, 5, 2),
        valid_until=date(2026, 5, 30),
        subtotal_amount=Decimal("39000.00"),
        total_amount=Decimal("39000.00"),
    )
    db_session.add_all([q1, q2])
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_non_positive_quantity_rejected(db_session: Session) -> None:
    """Quantities <= 0 are rejected by database CHECK constraints."""
    ctx = _seed_core_entities(db_session)
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    material: Material = ctx["material"]  # type: ignore[assignment]

    bad_item = ProcurementRequestItem(
        procurement_request_id=pr1.id,
        material_id=material.id,
        line_number=2,
        quantity=Decimal("0.000"),
        unit_of_measure="bag",
    )
    db_session.add(bad_item)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_negative_monetary_value_rejected(db_session: Session) -> None:
    """Negative monetary totals and unit prices are rejected."""
    ctx = _seed_core_entities(db_session)
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    vendor_a: Vendor = ctx["vendor_a"]  # type: ignore[assignment]

    bad_quote = Quotation(
        procurement_request_id=pr1.id,
        vendor_id=vendor_a.id,
        quotation_number="QT-NEG",
        quotation_date=date(2026, 5, 1),
        valid_until=date(2026, 5, 15),
        subtotal_amount=Decimal("-10.00"),
        total_amount=Decimal("100.00"),
    )
    db_session.add(bad_quote)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_quotation_validity_before_quote_date_rejected(db_session: Session) -> None:
    """Quotation valid_until earlier than quotation_date is rejected."""
    ctx = _seed_core_entities(db_session)
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    vendor_a: Vendor = ctx["vendor_a"]  # type: ignore[assignment]

    q_date = date(2026, 5, 10)
    bad_quote = Quotation(
        procurement_request_id=pr1.id,
        vendor_id=vendor_a.id,
        quotation_number="QT-DATE-ERR",
        quotation_date=q_date,
        valid_until=q_date - timedelta(days=1),
        subtotal_amount=Decimal("1000.00"),
        total_amount=Decimal("1000.00"),
    )
    db_session.add(bad_quote)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_quotation_item_cross_request_mismatch_rejected(db_session: Session) -> None:
    """A quotation item cannot link a quotation and PR item from different requests."""
    ctx = _seed_core_entities(db_session)
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    pr2_item: ProcurementRequestItem = ctx["pr2_item"]  # type: ignore[assignment]
    vendor_a: Vendor = ctx["vendor_a"]  # type: ignore[assignment]
    material: Material = ctx["material"]  # type: ignore[assignment]

    quote = Quotation(
        procurement_request_id=pr1.id,
        vendor_id=vendor_a.id,
        quotation_number="QT-MISMATCH",
        quotation_date=date(2026, 5, 1),
        valid_until=date(2026, 5, 20),
        subtotal_amount=Decimal("20000.00"),
        total_amount=Decimal("20000.00"),
    )
    db_session.add(quote)
    db_session.flush()

    bad_q_item = QuotationItem(
        quotation_id=quote.id,
        procurement_request_id=pr1.id,
        procurement_request_item_id=pr2_item.id,  # Belongs to pr2, not pr1!
        material_id=material.id,
        quantity=Decimal("50.000"),
        unit_price=Decimal("400.00"),
        line_total=Decimal("20000.00"),
    )
    db_session.add(bad_q_item)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_purchase_order_quotation_vendor_mismatch_rejected(db_session: Session) -> None:
    """A purchase order cannot reference a quotation from a different vendor."""
    ctx = _seed_core_entities(db_session)
    user: User = ctx["user"]  # type: ignore[assignment]
    project: Project = ctx["project"]  # type: ignore[assignment]
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    vendor_a: Vendor = ctx["vendor_a"]  # type: ignore[assignment]
    vendor_b: Vendor = ctx["vendor_b"]  # type: ignore[assignment]

    quote_from_a = Quotation(
        procurement_request_id=pr1.id,
        vendor_id=vendor_a.id,
        quotation_number="QT-VA-1",
        quotation_date=date(2026, 5, 1),
        valid_until=date(2026, 5, 20),
        subtotal_amount=Decimal("40000.00"),
        total_amount=Decimal("40000.00"),
    )
    db_session.add(quote_from_a)
    db_session.flush()

    bad_po = PurchaseOrder(
        po_number="PO-MISMATCH-1",
        procurement_request_id=pr1.id,
        project_id=project.id,
        vendor_id=vendor_b.id,  # Different vendor!
        quotation_id=quote_from_a.id,
        created_by_id=user.id,
        order_date=date(2026, 5, 5),
        subtotal_amount=Decimal("40000.00"),
        total_amount=Decimal("40000.00"),
    )
    db_session.add(bad_po)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_rejected_exceeding_inspected_quantity_rejected(db_session: Session) -> None:
    """Quality inspection with rejected_quantity > inspected_quantity is rejected."""
    ctx = _seed_core_entities(db_session)
    user: User = ctx["user"]  # type: ignore[assignment]
    project: Project = ctx["project"]  # type: ignore[assignment]
    pr1: ProcurementRequest = ctx["pr1"]  # type: ignore[assignment]
    vendor_a: Vendor = ctx["vendor_a"]  # type: ignore[assignment]
    material: Material = ctx["material"]  # type: ignore[assignment]

    po = PurchaseOrder(
        po_number="PO-2026-001",
        procurement_request_id=pr1.id,
        project_id=project.id,
        vendor_id=vendor_a.id,
        created_by_id=user.id,
        order_date=date(2026, 5, 5),
        subtotal_amount=Decimal("40000.00"),
        total_amount=Decimal("40000.00"),
    )
    db_session.add(po)
    db_session.flush()

    po_item = PurchaseOrderItem(
        purchase_order_id=po.id,
        material_id=material.id,
        line_number=1,
        quantity=Decimal("100.000"),
        unit_of_measure="bag",
        unit_price=Decimal("400.00"),
        line_total=Decimal("40000.00"),
    )
    db_session.add(po_item)
    db_session.flush()

    delivery = Delivery(
        delivery_number="DEL-2026-001",
        purchase_order_id=po.id,
        vendor_id=vendor_a.id,
        received_by_id=user.id,
        delivery_date=date(2026, 5, 10),
    )
    db_session.add(delivery)
    db_session.flush()

    del_item = DeliveryItem(
        delivery_id=delivery.id,
        purchase_order_item_id=po_item.id,
        received_quantity=Decimal("50.000"),
        unit_of_measure="bag",
    )
    db_session.add(del_item)
    db_session.flush()

    bad_inspection = QualityInspection(
        delivery_item_id=del_item.id,
        inspector_id=user.id,
        inspected_quantity=Decimal("10.000"),
        accepted_quantity=Decimal("0.000"),
        rejected_quantity=Decimal("12.000"),
    )
    db_session.add(bad_inspection)
    with pytest.raises(IntegrityError):
        db_session.flush()
