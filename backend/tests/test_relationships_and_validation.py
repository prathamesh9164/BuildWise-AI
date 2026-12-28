"""Tests for ORM relationships and service-layer business validations."""

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    DecisionVendorEvaluation,
    Delivery,
    DeliveryItem,
    Material,
    MaterialCategory,
    MaterialPriceHistory,
    PolicyChunk,
    ProcurementDecision,
    ProcurementPolicy,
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
    VendorDocument,
    VendorPerformanceSnapshot,
)
from app.services.validation import (
    DomainValidationError,
    get_effective_policies,
    validate_delivery_quantity_within_ordered,
    validate_purchase_order_quotation_vendor,
    validate_quotation_item_request_match,
)


def test_full_procurement_relationships(db_session: Session) -> None:
    """Verify relationships across all 22 tables work cleanly end-to-end."""
    officer = User(
        email="officer@buildwise-synthetic.example",
        full_name="Priya Nair",
        role="procurement_officer",
    )
    db_session.add(officer)
    db_session.flush()

    project = Project(
        project_code="PRJ-REL-01",
        name="Skyline Tower",
        location="Bengaluru, India",
        project_type="commercial",
        manager_id=officer.id,
        budget_amount=Decimal("5000000.00"),
    )
    category = MaterialCategory(code="CAT-STL", name="Structural Steel")
    vendor = Vendor(
        vendor_code="VND-REL-01",
        legal_name="Apex Synthetic Steels Ltd",
        tax_id="29SYNTH1234C1Z2",
    )
    db_session.add_all([project, category, vendor])
    db_session.flush()

    vendor_doc = VendorDocument(
        vendor_id=vendor.id,
        document_type="ISO_9001",
        document_number="ISO-SYN-991",
        issue_date=date(2025, 1, 1),
        expiry_date=date(2028, 1, 1),
        verification_status="verified",
    )
    material = Material(
        sku="MAT-TMT-16",
        name="TMT Rebar 16mm",
        category_id=category.id,
        unit_of_measure="mt",
        standard_unit_price=Decimal("58000.00"),
        specifications={"grade": "Fe-550D", "diameter_mm": 16},
    )
    db_session.add_all([vendor_doc, material])
    db_session.flush()

    pr = ProcurementRequest(
        request_number="PR-REL-001",
        project_id=project.id,
        requester_id=officer.id,
        title="Rebar Supply Lot A",
        required_by_date=date(2026, 8, 1),
    )
    db_session.add(pr)
    db_session.flush()

    pr_item = ProcurementRequestItem(
        procurement_request_id=pr.id,
        material_id=material.id,
        line_number=1,
        quantity=Decimal("20.000"),
        unit_of_measure="mt",
    )
    db_session.add(pr_item)
    db_session.flush()

    quotation = Quotation(
        procurement_request_id=pr.id,
        vendor_id=vendor.id,
        quotation_number="QT-REL-001",
        quotation_date=date(2026, 6, 1),
        valid_until=date(2026, 6, 30),
        subtotal_amount=Decimal("1140000.00"),
        total_amount=Decimal("1140000.00"),
    )
    db_session.add(quotation)
    db_session.flush()

    validate_quotation_item_request_match(db_session, quotation.id, pr_item.id)
    q_item = QuotationItem(
        quotation_id=quotation.id,
        procurement_request_id=pr.id,
        procurement_request_item_id=pr_item.id,
        material_id=material.id,
        quantity=Decimal("20.000"),
        unit_price=Decimal("57000.00"),
        line_total=Decimal("1140000.00"),
    )
    db_session.add(q_item)
    db_session.flush()

    validate_purchase_order_quotation_vendor(db_session, vendor.id, quotation.id)
    po = PurchaseOrder(
        po_number="PO-REL-001",
        procurement_request_id=pr.id,
        project_id=project.id,
        vendor_id=vendor.id,
        quotation_id=quotation.id,
        created_by_id=officer.id,
        order_date=date(2026, 6, 5),
        subtotal_amount=Decimal("1140000.00"),
        total_amount=Decimal("1140000.00"),
    )
    db_session.add(po)
    db_session.flush()

    po_item = PurchaseOrderItem(
        purchase_order_id=po.id,
        quotation_item_id=q_item.id,
        material_id=material.id,
        line_number=1,
        quantity=Decimal("20.000"),
        unit_of_measure="mt",
        unit_price=Decimal("57000.00"),
        line_total=Decimal("1140000.00"),
    )
    db_session.add(po_item)
    db_session.flush()

    delivery = Delivery(
        delivery_number="DEL-REL-001",
        purchase_order_id=po.id,
        vendor_id=vendor.id,
        received_by_id=officer.id,
        delivery_date=date(2026, 6, 15),
    )
    db_session.add(delivery)
    db_session.flush()

    validate_delivery_quantity_within_ordered(db_session, po_item.id, Decimal("12.000"))
    del_item = DeliveryItem(
        delivery_id=delivery.id,
        purchase_order_item_id=po_item.id,
        received_quantity=Decimal("12.000"),
        unit_of_measure="mt",
    )
    db_session.add(del_item)
    db_session.flush()

    inspection = QualityInspection(
        delivery_item_id=del_item.id,
        inspector_id=officer.id,
        inspected_quantity=Decimal("12.000"),
        accepted_quantity=Decimal("11.500"),
        rejected_quantity=Decimal("0.500"),
    )
    price_hist = MaterialPriceHistory(
        material_id=material.id,
        vendor_id=vendor.id,
        effective_date=date(2026, 6, 5),
        unit_price=Decimal("57000.00"),
        source_type="purchase_order",
        source_reference_id=po.id,
    )
    snapshot = VendorPerformanceSnapshot(
        vendor_id=vendor.id,
        snapshot_date=date(2026, 6, 30),
        on_time_delivery_rate=Decimal("96.50"),
        quality_acceptance_rate=Decimal("95.83"),
        price_competitiveness_score=Decimal("92.00"),
        overall_score=Decimal("94.80"),
        total_orders_evaluated=1,
    )
    policy = ProcurementPolicy(
        policy_code="POL-001",
        title="Three-Quote Requirement",
        category="sourcing",
        effective_from=date(2026, 1, 1),
        content="Purchases above 500,000 INR require at least three vendor quotes.",
        owner_id=officer.id,
    )
    db_session.add_all([inspection, price_hist, snapshot, policy])
    db_session.flush()

    chunk = PolicyChunk(
        policy_id=policy.id,
        chunk_index=0,
        section_heading="Threshold",
        chunk_text="Purchases above 500,000 INR require at least three vendor quotes.",
        token_count=12,
    )
    decision = ProcurementDecision(
        procurement_request_id=pr.id,
        recommended_vendor_id=vendor.id,
        recommended_quotation_id=quotation.id,
        approved_by_id=officer.id,
        created_by_id=officer.id,
        decision_status="approved",
        recommended_total_amount=Decimal("1140000.00"),
        decided_at=datetime.now(timezone.utc),
    )
    db_session.add_all([chunk, decision])
    db_session.flush()

    eval_row = DecisionVendorEvaluation(
        procurement_decision_id=decision.id,
        vendor_id=vendor.id,
        quotation_id=quotation.id,
        quoted_total_amount=Decimal("1140000.00"),
        price_score=Decimal("92.00"),
        delivery_score=Decimal("96.50"),
        quality_score=Decimal("95.83"),
        compliance_score=Decimal("100.00"),
        composite_score=Decimal("95.50"),
        rank=1,
        is_selected=True,
    )
    audit = AuditLog(
        actor_user_id=officer.id,
        entity_type="purchase_order",
        entity_id=str(po.id),
        action="created",
        new_state={"po_number": po.po_number, "status": po.status},
    )
    db_session.add_all([eval_row, audit])
    db_session.flush()

    assert project.manager.id == officer.id
    assert len(pr.items) == 1
    assert quotation.items[0].procurement_request_item.id == pr_item.id
    assert po.quotation is not None and po.quotation.vendor_id == vendor.id
    assert del_item.quality_inspections[0].rejected_quantity == Decimal("0.500")
    assert len(policy.chunks) == 1
    assert len(decision.vendor_evaluations) == 1


def test_delivery_quantity_cannot_exceed_ordered(db_session: Session) -> None:
    """Cumulative deliveries exceeding PO item quantity are rejected by validation."""
    user = User(email="rec@buildwise-synthetic.example", full_name="R", role="site_engineer")
    db_session.add(user)
    db_session.flush()

    project = Project(
        project_code="PRJ-DEL",
        name="Bridge",
        location="Mumbai",
        project_type="civil",
        manager_id=user.id,
    )
    cat = MaterialCategory(code="CAT-AGG", name="Aggregates")
    vendor = Vendor(vendor_code="VND-DEL", legal_name="Synthetic Aggregates")
    db_session.add_all([project, cat, vendor])
    db_session.flush()

    mat = Material(
        sku="MAT-AGG-20",
        name="20mm Aggregate",
        category_id=cat.id,
        unit_of_measure="mt",
    )
    db_session.add(mat)
    db_session.flush()

    pr = ProcurementRequest(
        request_number="PR-DEL-1",
        project_id=project.id,
        requester_id=user.id,
        title="Aggregate",
        required_by_date=date(2026, 7, 1),
    )
    db_session.add(pr)
    db_session.flush()

    po = PurchaseOrder(
        po_number="PO-DEL-1",
        procurement_request_id=pr.id,
        project_id=project.id,
        vendor_id=vendor.id,
        created_by_id=user.id,
        order_date=date(2026, 6, 1),
        subtotal_amount=Decimal("10000.00"),
        total_amount=Decimal("10000.00"),
    )
    db_session.add(po)
    db_session.flush()

    po_item = PurchaseOrderItem(
        purchase_order_id=po.id,
        material_id=mat.id,
        line_number=1,
        quantity=Decimal("10.000"),
        unit_of_measure="mt",
        unit_price=Decimal("1000.00"),
        line_total=Decimal("10000.00"),
    )
    db_session.add(po_item)
    db_session.flush()

    d1 = Delivery(
        delivery_number="DEL-1",
        purchase_order_id=po.id,
        vendor_id=vendor.id,
        received_by_id=user.id,
        delivery_date=date(2026, 6, 5),
    )
    db_session.add(d1)
    db_session.flush()

    validate_delivery_quantity_within_ordered(db_session, po_item.id, Decimal("7.000"))
    db_session.add(
        DeliveryItem(
            delivery_id=d1.id,
            purchase_order_item_id=po_item.id,
            received_quantity=Decimal("7.000"),
            unit_of_measure="mt",
        )
    )
    db_session.flush()

    with pytest.raises(DomainValidationError, match="exceeds ordered quantity"):
        validate_delivery_quantity_within_ordered(db_session, po_item.id, Decimal("4.000"))


def test_effective_policies_filtering(db_session: Session) -> None:
    """Only active policies within their effective date window are returned."""
    owner = User(email="pol@buildwise-synthetic.example", full_name="P", role="admin")
    db_session.add(owner)
    db_session.flush()

    active_current = ProcurementPolicy(
        policy_code="POL-CUR",
        title="Current Policy",
        category="compliance",
        is_active=True,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        content="Active current policy",
        owner_id=owner.id,
    )
    inactive = ProcurementPolicy(
        policy_code="POL-INACT",
        title="Inactive Policy",
        category="compliance",
        is_active=False,
        effective_from=date(2026, 1, 1),
        content="Inactive policy",
        owner_id=owner.id,
    )
    expired = ProcurementPolicy(
        policy_code="POL-EXP",
        title="Expired Policy",
        category="compliance",
        is_active=True,
        effective_from=date(2025, 1, 1),
        effective_to=date(2025, 12, 31),
        content="Expired policy",
        owner_id=owner.id,
    )
    future = ProcurementPolicy(
        policy_code="POL-FUT",
        title="Future Policy",
        category="compliance",
        is_active=True,
        effective_from=date(2027, 1, 1),
        content="Future policy",
        owner_id=owner.id,
    )
    db_session.add_all([active_current, inactive, expired, future])
    db_session.flush()

    results = get_effective_policies(db_session, as_of_date=date(2026, 6, 15))
    codes = [p.policy_code for p in results]
    assert codes == ["POL-CUR"]
