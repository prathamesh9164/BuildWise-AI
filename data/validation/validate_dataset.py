"""Automated validation and data-quality reporting for the synthetic dataset."""

from dataclasses import dataclass, field
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Delivery,
    DeliveryItem,
    Material,
    MaterialCategory,
    MaterialPriceHistory,
    PolicyChunk,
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
from data.generators.config import DatasetTargets, SMALL_TARGETS


@dataclass
class ValidationReport:
    """Structured result of automated dataset validation."""

    passed: bool
    counts: dict[str, int] = field(default_factory=dict)
    scenarios: dict[str, int] = field(default_factory=dict)
    checks: dict[str, bool] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        """Serialize report to JSON-compatible dictionary."""
        return {
            "passed": self.passed,
            "counts": self.counts,
            "scenarios": self.scenarios,
            "checks": self.checks,
            "errors": self.errors,
        }


def validate_dataset(
    session: Session,
    targets: DatasetTargets = SMALL_TARGETS,
) -> ValidationReport:
    """Run all integrity, count, financial, date, and scenario distribution checks."""
    errors: list[str] = []
    checks: dict[str, bool] = {}

    counts = {
        "users": session.scalar(select(func.count(User.id))) or 0,
        "vendors": session.scalar(select(func.count(Vendor.id))) or 0,
        "vendor_documents": session.scalar(select(func.count(VendorDocument.id))) or 0,
        "material_categories": session.scalar(select(func.count(MaterialCategory.id))) or 0,
        "materials": session.scalar(select(func.count(Material.id))) or 0,
        "projects": session.scalar(select(func.count(Project.id))) or 0,
        "procurement_requests": session.scalar(select(func.count(ProcurementRequest.id))) or 0,
        "procurement_request_items": session.scalar(select(func.count(ProcurementRequestItem.id))) or 0,
        "quotations": session.scalar(select(func.count(Quotation.id))) or 0,
        "quotation_items": session.scalar(select(func.count(QuotationItem.id))) or 0,
        "purchase_orders": session.scalar(select(func.count(PurchaseOrder.id))) or 0,
        "purchase_order_items": session.scalar(select(func.count(PurchaseOrderItem.id))) or 0,
        "deliveries": session.scalar(select(func.count(Delivery.id))) or 0,
        "delivery_items": session.scalar(select(func.count(DeliveryItem.id))) or 0,
        "quality_inspections": session.scalar(select(func.count(QualityInspection.id))) or 0,
        "material_price_history": session.scalar(select(func.count(MaterialPriceHistory.id))) or 0,
        "vendor_performance_snapshots": session.scalar(select(func.count(VendorPerformanceSnapshot.id))) or 0,
        "procurement_policies": session.scalar(select(func.count(ProcurementPolicy.id))) or 0,
        "policy_chunks": session.scalar(select(func.count(PolicyChunk.id))) or 0,
    }

    # 1. Expected record counts
    expected_map = {
        "vendors": targets.vendors,
        "materials": targets.materials,
        "projects": targets.projects,
        "procurement_requests": targets.procurement_requests,
        "quotations": targets.quotations,
        "purchase_orders": targets.purchase_orders,
        "deliveries": targets.deliveries,
        "quality_inspections": targets.quality_inspections,
        "material_price_history": targets.price_history,
        "procurement_policies": targets.policies,
    }
    counts_ok = True
    for table, expected in expected_map.items():
        if counts[table] != expected:
            counts_ok = False
            errors.append(f"Count mismatch for {table}: expected {expected}, got {counts[table]}")
    if counts["material_categories"] != 10:
        counts_ok = False
        errors.append(f"Expected 10 material_categories, got {counts['material_categories']}")
    checks["expected_record_counts"] = counts_ok

    # 2. Quotation-to-request integrity
    bad_q_items = session.scalar(
        select(func.count(QuotationItem.id))
        .join(Quotation, QuotationItem.quotation_id == Quotation.id)
        .join(
            ProcurementRequestItem,
            QuotationItem.procurement_request_item_id == ProcurementRequestItem.id,
        )
        .where(
            (QuotationItem.procurement_request_id != Quotation.procurement_request_id)
            | (
                QuotationItem.procurement_request_id
                != ProcurementRequestItem.procurement_request_id
            )
        )
    ) or 0
    checks["quotation_to_request_integrity"] = bad_q_items == 0
    if bad_q_items:
        errors.append(f"Found {bad_q_items} quotation items with mismatched procurement_request_id.")

    # 3. Purchase-order-to-quotation vendor integrity
    bad_pos = session.scalar(
        select(func.count(PurchaseOrder.id))
        .join(Quotation, PurchaseOrder.quotation_id == Quotation.id)
        .where(PurchaseOrder.vendor_id != Quotation.vendor_id)
    ) or 0
    checks["po_to_quotation_vendor_integrity"] = bad_pos == 0
    if bad_pos:
        errors.append(f"Found {bad_pos} purchase orders with vendor mismatch vs quotation.")

    # 4. Delivery-to-PO integrity & cumulative received <= ordered
    bad_del_vendors = session.scalar(
        select(func.count(Delivery.id))
        .join(PurchaseOrder, Delivery.purchase_order_id == PurchaseOrder.id)
        .where(Delivery.vendor_id != PurchaseOrder.vendor_id)
    ) or 0
    over_delivered = session.execute(
        select(
            PurchaseOrderItem.id,
            PurchaseOrderItem.quantity,
            func.coalesce(func.sum(DeliveryItem.received_quantity), 0).label("recv"),
        )
        .join(DeliveryItem, DeliveryItem.purchase_order_item_id == PurchaseOrderItem.id)
        .group_by(PurchaseOrderItem.id, PurchaseOrderItem.quantity)
        .having(func.sum(DeliveryItem.received_quantity) > PurchaseOrderItem.quantity)
    ).all()
    checks["delivery_to_po_integrity"] = bad_del_vendors == 0 and len(over_delivered) == 0
    if bad_del_vendors:
        errors.append(f"Found {bad_del_vendors} deliveries with vendor mismatch vs PO.")
    if over_delivered:
        errors.append(f"Found {len(over_delivered)} PO items where received quantity exceeds ordered.")

    # 5. Non-negative financial values
    neg_quotes = session.scalar(
        select(func.count(Quotation.id)).where(
            (Quotation.subtotal_amount < 0)
            | (Quotation.tax_amount < 0)
            | (Quotation.shipping_amount < 0)
            | (Quotation.total_amount < 0)
        )
    ) or 0
    neg_prices = session.scalar(
        select(func.count(MaterialPriceHistory.id)).where(MaterialPriceHistory.unit_price < 0)
    ) or 0
    checks["non_negative_financials"] = (neg_quotes == 0) and (neg_prices == 0)
    if neg_quotes or neg_prices:
        errors.append(f"Found negative financials: quotes={neg_quotes}, price_history={neg_prices}.")

    # 6. Valid quantities
    bad_inspections = session.scalar(
        select(func.count(QualityInspection.id)).where(
            (QualityInspection.inspected_quantity <= 0)
            | (QualityInspection.rejected_quantity > QualityInspection.inspected_quantity)
            | (
                QualityInspection.accepted_quantity + QualityInspection.rejected_quantity
                > QualityInspection.inspected_quantity
            )
        )
    ) or 0
    checks["valid_quantities"] = bad_inspections == 0
    if bad_inspections:
        errors.append(f"Found {bad_inspections} invalid quality inspection quantities.")

    # 7. Valid date sequences
    bad_quote_dates = session.scalar(
        select(func.count(Quotation.id)).where(Quotation.valid_until < Quotation.quotation_date)
    ) or 0
    bad_del_dates = session.scalar(
        select(func.count(Delivery.id))
        .join(PurchaseOrder, Delivery.purchase_order_id == PurchaseOrder.id)
        .where(Delivery.delivery_date < PurchaseOrder.order_date)
    ) or 0
    checks["valid_date_sequences"] = (bad_quote_dates == 0) and (bad_del_dates == 0)
    if bad_quote_dates or bad_del_dates:
        errors.append(
            f"Found invalid date sequences: quote_dates={bad_quote_dates}, delivery_dates={bad_del_dates}."
        )

    # 8. Challenging scenario coverage
    all_quotes = session.scalars(select(Quotation)).all()
    scenario_counts = {
        "expired_quotation": 0,
        "incomplete_quotation": 0,
        "partial_quantity": 0,
        "missing_specifications": 0,
        "specification_mismatch": 0,
        "exceeds_budget": 0,
    }
    for q in all_quotes:
        tags = (q.terms_and_conditions or {}).get("scenario_tags", [])
        for tag in tags:
            if tag in scenario_counts:
                scenario_counts[tag] += 1

    expired_vendor_docs = session.scalar(
        select(func.count(VendorDocument.id)).where(
            VendorDocument.verification_status == "expired"
        )
    ) or 0
    failed_inspections = session.scalar(
        select(func.count(QualityInspection.id)).where(
            QualityInspection.inspection_status == "failed"
        )
    ) or 0
    delayed_deliveries = session.scalar(
        select(func.count(Delivery.id)).where(Delivery.status == "received_delayed")
    ) or 0

    scenario_counts["expired_vendor_documents"] = expired_vendor_docs
    scenario_counts["failed_quality_inspections"] = failed_inspections
    scenario_counts["delayed_deliveries"] = delayed_deliveries

    missing_scenarios = [k for k, v in scenario_counts.items() if v == 0]
    checks["challenging_scenarios_present"] = len(missing_scenarios) == 0
    if missing_scenarios:
        errors.append(f"Missing expected challenging scenarios: {missing_scenarios}")

    passed = all(checks.values()) and not errors
    return ValidationReport(
        passed=passed,
        counts=counts,
        scenarios=scenario_counts,
        checks=checks,
        errors=errors,
    )


def write_validation_report(report: ValidationReport, output_path: Path) -> None:
    """Persist validation report JSON to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
