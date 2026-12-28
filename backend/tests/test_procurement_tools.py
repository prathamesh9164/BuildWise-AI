"""Unit and integration tests for Phase 5 deterministic procurement tools."""

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import shutil
from typing import Generator
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy.orm import Session

from app.auth.rbac import get_current_user
from app.database.session import get_db
from app.main import app
from app.models import (
    Delivery,
    DeliveryItem,
    Material,
    MaterialCategory,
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
from app.schemas.quotation_documents import (
    ExtractedVendorInfo,
    QuotationExtractionResult,
)
from app.services.quotation_ingestion.staging_store import QuotationStagingStore
from app.tools import (
    calculate_total_cost,
    check_procurement_policy,
    compare_vendor_quotes,
    evaluate_vendor,
    extract_quotation_data,
    validate_specifications,
)
from app.tools.exceptions import ToolInputError, ToolNotFoundError
from app.tools.schemas import (
    CheckProcurementPolicyInput,
    CompareVendorQuotesInput,
    CostCalculationInput,
    CostLineItemInput,
    EvaluateVendorInput,
    ExtractQuotationDataInput,
    SpecPairInput,
    ValidateSpecificationsInput,
)


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to the transaction-isolated db_session."""
    test_user = User(
        email=f"tools.api.{uuid.uuid4().hex[:6]}@buildwise-synthetic.local",
        full_name="Tools API User",
        role="procurement_manager",
        is_active=True,
    )
    db_session.add(test_user)
    db_session.flush()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: test_user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Tool 1: calculate_total_cost
# ---------------------------------------------------------------------------


def test_calculate_total_cost_multi_item_exclusive_with_discounts_and_charges() -> None:
    """Verify multi-line GST-exclusive calculation with discounts and charges."""
    payload = CostCalculationInput(
        tax_mode="exclusive",
        freight=Decimal("4500.00"),
        packaging=Decimal("500.00"),
        additional_charges=Decimal("250.00"),
        currency="INR",
        line_items=[
            CostLineItemInput(
                line_number=1,
                material_name="TMT Rebar 12mm",
                quantity=Decimal("10"),
                unit_price=Decimal("58000.00"),
                discount_pct=Decimal("5"),
                gst_rate=Decimal("18"),
            ),
            CostLineItemInput(
                line_number=2,
                material_name="OPC 53 Cement",
                quantity=Decimal("100"),
                unit_price=Decimal("400.00"),
                discount_amount=Decimal("2000.00"),
                gst_rate=Decimal("18"),
            ),
        ],
    )
    out = calculate_total_cost(payload)
    # Line 1: 580000 - 29000 = 551000; GST 18% = 99180; total = 650180
    # Line 2: 40000 - 2000 = 38000; GST 18% = 6840; total = 44840
    assert out.subtotal_pretax == Decimal("589000.00")
    assert out.total_discount == Decimal("31000.00")
    assert out.total_gst == Decimal("106020.00")
    assert out.grand_total == Decimal("700270.00")


def test_calculate_total_cost_gst_inclusive() -> None:
    """Verify GST-inclusive pricing backs out taxable value and GST cleanly."""
    payload = CostCalculationInput(
        tax_mode="inclusive",
        freight=Decimal("1000.00"),
        line_items=[
            CostLineItemInput(
                line_number=1,
                material_name="Cement",
                quantity=Decimal("100"),
                unit_price=Decimal("472.00"),  # 400 + 18% GST
                gst_rate=Decimal("18"),
            )
        ],
    )
    out = calculate_total_cost(payload)
    assert out.subtotal_pretax == Decimal("40000.00")
    assert out.total_gst == Decimal("7200.00")
    assert out.line_items[0].line_total == Decimal("47200.00")
    assert out.grand_total == Decimal("48200.00")


def test_calculate_total_cost_rejects_invalid_financials() -> None:
    """Negative prices, zero quantities, and excessive discounts are rejected."""
    with pytest.raises(ValidationError):
        CostCalculationInput(
            line_items=[
                CostLineItemInput(
                    line_number=1,
                    quantity=Decimal("0"),
                    unit_price=Decimal("100"),
                )
            ]
        )

    with pytest.raises(ToolInputError):
        calculate_total_cost(
            CostCalculationInput(
                line_items=[
                    CostLineItemInput(
                        line_number=1,
                        quantity=Decimal("2"),
                        unit_price=Decimal("100.00"),
                        discount_amount=Decimal("250.00"),
                    )
                ]
            )
        )


# ---------------------------------------------------------------------------
# Tool 2: extract_quotation_data
# ---------------------------------------------------------------------------


def test_extract_quotation_data_from_staging() -> None:
    """Staged quotation data is retrieved with is_approved_official_quotation=False."""
    base = Path(__file__).resolve().parents[1] / ".pytest_tmp" / str(uuid.uuid4())
    store = QuotationStagingStore(base)
    try:
        doc_id = str(uuid.uuid4())
        store.save(
            QuotationExtractionResult(
                document_id=doc_id,
                stored_filename=f"{doc_id}.pdf",
                file_format="pdf",
                status="needs_review",
                vendor=ExtractedVendorInfo(vendor_name="Synthetic Vendor"),
                missing_fields=["header.quotation_number"],
                created_at=datetime.now(timezone.utc),
            )
        )
        out = extract_quotation_data(
            ExtractQuotationDataInput(document_id=doc_id), staging_store=store
        )
        assert out.is_approved_official_quotation is False
        assert out.requires_manual_review is True
        assert out.vendor.vendor_name == "Synthetic Vendor"

        with pytest.raises(ToolNotFoundError):
            extract_quotation_data(
                ExtractQuotationDataInput(document_id=str(uuid.uuid4())),
                staging_store=store,
            )
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ---------------------------------------------------------------------------
# Tool 4: validate_specifications
# ---------------------------------------------------------------------------


def test_validate_specifications_match_mismatch_and_unknown() -> None:
    """Verify MATCH, MISMATCH, PARTIAL_MATCH, and UNKNOWN classification."""
    res_match = validate_specifications(
        ValidateSpecificationsInput(
            items=[
                SpecPairInput(
                    item_label="Rebar",
                    requested_unit="mt",
                    quoted_unit="MT",
                    requested_specs={"grade": "Fe-550D", "diameter_mm": 16},
                    quoted_specs={"grade": "Fe-550D", "diameter_mm": 16},
                )
            ]
        )
    )
    assert res_match.overall_status == "MATCH"

    res_mismatch = validate_specifications(
        ValidateSpecificationsInput(
            items=[
                SpecPairInput(
                    item_label="Rebar",
                    requested_unit="mt",
                    quoted_unit="mt",
                    requested_specs={"grade": "Fe-550D"},
                    quoted_specs={"grade": "Fe-415"},
                )
            ]
        )
    )
    assert res_mismatch.overall_status == "MISMATCH"

    res_partial = validate_specifications(
        ValidateSpecificationsInput(
            items=[
                SpecPairInput(
                    item_label="Cement",
                    requested_unit="bag",
                    quoted_unit="bag",
                    requested_specs={"grade": "OPC-53", "weight_kg": 50},
                    quoted_specs={"grade": "OPC-53"},
                )
            ]
        )
    )
    assert res_partial.overall_status == "PARTIAL_MATCH"

    res_unknown = validate_specifications(
        ValidateSpecificationsInput(
            items=[
                SpecPairInput(
                    item_label="Cement",
                    requested_specs={"grade": "OPC-53"},
                    quoted_specs={},
                )
            ]
        )
    )
    assert res_unknown.overall_status == "UNKNOWN"


# ---------------------------------------------------------------------------
# Tools 3, 5, 6: DB-backed comparison, policy checks, and vendor evaluation
# ---------------------------------------------------------------------------


def _seed_tool_scenario(session: Session) -> dict[str, int]:
    user = User(
        email="tools.test@buildwise-synthetic.local",
        full_name="Tool Tester",
        role="procurement_officer",
    )
    session.add(user)
    session.flush()

    project = Project(
        project_code="PRJ-TOOL-1",
        name="Tool Verification Site",
        location="Pune, Maharashtra",
        project_type="commercial",
        manager_id=user.id,
    )
    cat = MaterialCategory(code="CAT-TOOL", name="Tool Test Category")
    v_good = Vendor(
        vendor_code="VND-GOOD",
        legal_name="Good Synthetic Vendor",
        status="active",
        payment_terms_days=45,
    )
    v_expired_doc = Vendor(
        vendor_code="VND-EXP",
        legal_name="Expired Doc Vendor",
        status="active",
        payment_terms_days=30,
    )
    v_no_history = Vendor(
        vendor_code="VND-NEW",
        legal_name="New No-History Vendor",
        status="active",
        payment_terms_days=30,
    )
    session.add_all([project, cat, v_good, v_expired_doc, v_no_history])
    session.flush()

    session.add_all(
        [
            VendorDocument(
                vendor_id=v_good.id,
                document_type="TRADE_LICENSE",
                document_number="TRD-GOOD-1",
                issue_date=date(2025, 1, 1),
                expiry_date=date(2027, 1, 1),
                verification_status="verified",
            ),
            VendorDocument(
                vendor_id=v_expired_doc.id,
                document_type="TRADE_LICENSE",
                document_number="TRD-EXP-1",
                issue_date=date(2024, 1, 1),
                expiry_date=date(2025, 1, 1),
                verification_status="expired",
            ),
            VendorDocument(
                vendor_id=v_no_history.id,
                document_type="TRADE_LICENSE",
                document_number="TRD-NEW-1",
                issue_date=date(2026, 1, 1),
                expiry_date=date(2027, 1, 1),
                verification_status="verified",
            ),
        ]
    )

    mat = Material(
        sku="MAT-TOOL-1",
        name="OPC 53 Cement",
        category_id=cat.id,
        unit_of_measure="bag",
        standard_unit_price=Decimal("400.00"),
        specifications={"grade": "OPC-53", "weight_kg": 50},
    )
    session.add(mat)
    session.flush()

    pr = ProcurementRequest(
        request_number="PR-TOOL-001",
        project_id=project.id,
        requester_id=user.id,
        title="Tool Test Requisition",
        required_by_date=date(2026, 7, 1),
        estimated_budget=Decimal("120000.00"),
    )
    session.add(pr)
    session.flush()

    pr_item = ProcurementRequestItem(
        procurement_request_id=pr.id,
        material_id=mat.id,
        line_number=1,
        quantity=Decimal("200.000"),
        unit_of_measure="bag",
        estimated_unit_price=Decimal("400.00"),
        specifications={"grade": "OPC-53", "weight_kg": 50},
    )
    session.add(pr_item)
    session.flush()

    # Quote 1: Eligible
    q_eligible = Quotation(
        procurement_request_id=pr.id,
        vendor_id=v_good.id,
        quotation_number="QT-TOOL-ELIG",
        quotation_date=date(2026, 6, 1),
        valid_until=date(2026, 6, 30),
        status="submitted",
        subtotal_amount=Decimal("80000.00"),
        tax_amount=Decimal("14400.00"),
        total_amount=Decimal("94400.00"),
        delivery_lead_days=5,
        payment_terms="Net 45 days",
    )
    # Quote 2: Expired
    q_expired = Quotation(
        procurement_request_id=pr.id,
        vendor_id=v_expired_doc.id,
        quotation_number="QT-TOOL-EXP",
        quotation_date=date(2026, 4, 1),
        valid_until=date(2026, 5, 1),
        status="expired",
        subtotal_amount=Decimal("70000.00"),
        tax_amount=Decimal("12600.00"),
        total_amount=Decimal("82600.00"),
        delivery_lead_days=7,
    )
    # Quote 3: Over budget + spec mismatch
    q_over_budget = Quotation(
        procurement_request_id=pr.id,
        vendor_id=v_no_history.id,
        quotation_number="QT-TOOL-OVER",
        quotation_date=date(2026, 6, 1),
        valid_until=date(2026, 6, 30),
        status="submitted",
        subtotal_amount=Decimal("130000.00"),
        tax_amount=Decimal("23400.00"),
        total_amount=Decimal("153400.00"),
        delivery_lead_days=5,
    )
    session.add_all([q_eligible, q_expired, q_over_budget])
    session.flush()

    session.add_all(
        [
            QuotationItem(
                quotation_id=q_eligible.id,
                procurement_request_id=pr.id,
                procurement_request_item_id=pr_item.id,
                material_id=mat.id,
                quantity=Decimal("200.000"),
                unit_price=Decimal("400.00"),
                line_total=Decimal("80000.00"),
                specifications={"grade": "OPC-53", "weight_kg": 50},
            ),
            QuotationItem(
                quotation_id=q_expired.id,
                procurement_request_id=pr.id,
                procurement_request_item_id=pr_item.id,
                material_id=mat.id,
                quantity=Decimal("200.000"),
                unit_price=Decimal("350.00"),
                line_total=Decimal("70000.00"),
                specifications={"grade": "OPC-53", "weight_kg": 50},
            ),
            QuotationItem(
                quotation_id=q_over_budget.id,
                procurement_request_id=pr.id,
                procurement_request_item_id=pr_item.id,
                material_id=mat.id,
                quantity=Decimal("150.000"),  # Insufficient qty too
                unit_price=Decimal("866.67"),
                line_total=Decimal("130000.00"),
                specifications={"grade": "PPC", "weight_kg": 50},
            ),
        ]
    )

    # Historical snapshot & inspection for v_good
    session.add(
        VendorPerformanceSnapshot(
            vendor_id=v_good.id,
            snapshot_date=date(2026, 6, 1),
            on_time_delivery_rate=Decimal("95.00"),
            quality_acceptance_rate=Decimal("98.00"),
            price_competitiveness_score=Decimal("88.00"),
            overall_score=Decimal("93.50"),
            total_orders_evaluated=5,
        )
    )
    # Policies
    session.add_all(
        [
            ProcurementPolicy(
                policy_code="POL-001",
                title="Vendor Selection",
                category="vendor_selection",
                version=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
                content="3 quotes required > 100k",
                owner_id=user.id,
            ),
            ProcurementPolicy(
                policy_code="POL-002",
                title="Budget Control",
                category="budget_approval",
                version=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
                content=">10% variance blocked",
                owner_id=user.id,
            ),
            ProcurementPolicy(
                policy_code="POL-007",
                title="Vendor Docs",
                category="vendor_documentation",
                version=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
                content="Docs must not be expired",
                owner_id=user.id,
            ),
            ProcurementPolicy(
                policy_code="POL-010",
                title="Quote Validity",
                category="quotation_validity",
                version=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
                content="Must be valid",
                owner_id=user.id,
            ),
        ]
    )
    session.flush()

    return {
        "pr_id": pr.id,
        "q_eligible_id": q_eligible.id,
        "q_expired_id": q_expired.id,
        "q_over_budget_id": q_over_budget.id,
        "v_good_id": v_good.id,
        "v_expired_doc_id": v_expired_doc.id,
        "v_no_history_id": v_no_history.id,
    }


def test_compare_vendor_quotes_and_no_suitable_vendor(db_session: Session) -> None:
    """Compare quotes safeguards expired, over-budget, and no-suitable-vendor outcomes."""
    ids = _seed_tool_scenario(db_session)

    res = compare_vendor_quotes(
        CompareVendorQuotesInput(
            procurement_request_id=ids["pr_id"],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert res.eligible_count == 1
    assert res.ineligible_count == 2
    assert res.no_suitable_vendor is False
    assert res.quotations[0].quotation_id == ids["q_eligible_id"]

    # Comparing only the two bad quotes yields no_suitable_vendor=True
    res_none = compare_vendor_quotes(
        CompareVendorQuotesInput(
            procurement_request_id=ids["pr_id"],
            quotation_ids=[ids["q_expired_id"], ids["q_over_budget_id"]],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert res_none.eligible_count == 0
    assert res_none.no_suitable_vendor is True


def test_check_procurement_policy_rules(db_session: Session) -> None:
    """Policy checker flags expired docs, expired quotes, and budget violations."""
    ids = _seed_tool_scenario(db_session)

    pass_res = check_procurement_policy(
        CheckProcurementPolicyInput(
            procurement_request_id=ids["pr_id"],
            quotation_id=ids["q_eligible_id"],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert pass_res.overall_result == "PASS"

    fail_res = check_procurement_policy(
        CheckProcurementPolicyInput(
            procurement_request_id=ids["pr_id"],
            quotation_id=ids["q_expired_id"],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert fail_res.overall_result == "FAIL"


def test_evaluate_vendor_scoring_and_missing_history(db_session: Session) -> None:
    """Vendor evaluation separates hard eligibility and penalizes missing history."""
    ids = _seed_tool_scenario(db_session)

    good_eval = evaluate_vendor(
        EvaluateVendorInput(
            vendor_id=ids["v_good_id"],
            procurement_request_id=ids["pr_id"],
            quotation_id=ids["q_eligible_id"],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert good_eval.is_eligible is True
    assert good_eval.final_weighted_score > Decimal("80.00")
    assert good_eval.missing_historical_data == []

    # Vendor with no history must NOT receive a high/perfect score
    new_eval = evaluate_vendor(
        EvaluateVendorInput(
            vendor_id=ids["v_no_history_id"],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert len(new_eval.missing_historical_data) >= 4
    assert new_eval.final_weighted_score < Decimal("20.00")

    # Vendor with expired docs is ineligible even if quotation exists
    exp_eval = evaluate_vendor(
        EvaluateVendorInput(
            vendor_id=ids["v_expired_doc_id"],
            quotation_id=ids["q_expired_id"],
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
    )
    assert exp_eval.is_eligible is False
    assert len(exp_eval.disqualification_reasons) >= 1


def test_tools_invalid_ids_and_api_endpoints(
    db_session: Session, api_client: TestClient
) -> None:
    """Invalid IDs return 404 and valid tool API endpoints return 200."""
    ids = _seed_tool_scenario(db_session)

    # API 200 checks
    cost_resp = api_client.post(
        "/api/v1/tools/calculate-cost",
        json={
            "tax_mode": "exclusive",
            "line_items": [
                {"line_number": 1, "quantity": "10", "unit_price": "100", "gst_rate": "18"}
            ],
        },
    )
    assert cost_resp.status_code == 200
    assert cost_resp.json()["grand_total"] == "1180.00"

    cmp_resp = api_client.post(
        "/api/v1/tools/compare-quotes",
        json={"procurement_request_id": ids["pr_id"], "as_of_date": "2026-06-15"},
    )
    assert cmp_resp.status_code == 200
    assert cmp_resp.json()["eligible_count"] == 1

    # Invalid ID -> 404
    not_found_resp = api_client.post(
        "/api/v1/tools/evaluate-vendor",
        json={"vendor_id": 99999999},
    )
    assert not_found_resp.status_code == 404
