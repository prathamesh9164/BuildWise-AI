"""End-to-end tests for Phase 7 multi-agent LangGraph procurement workflow."""

from datetime import date
from decimal import Decimal
from typing import Any, Generator
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.schemas import (
    ProcurementAnalyzeRequest,
    ProcurementRequirement,
    RequestedMaterialItem,
)
from app.agents.workflow import run_procurement_workflow
from app.auth.rbac import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.main import app
from app.models import (
    Material,
    MaterialCategory,
    ProcurementRequest,
    ProcurementRequestItem,
    Project,
    PurchaseOrder,
    Quotation,
    QuotationItem,
    User,
    Vendor,
    VendorDocument,
    VendorPerformanceSnapshot,
)
from app.services.policy_rag.ingestion import ingest_policies
from app.services.policy_rag.qdrant_store import get_qdrant_client


@pytest.fixture()
def workflow_qdrant_collection(db_session: Session) -> Generator[str, None, None]:
    """Provision an isolated Qdrant collection with ingested policies."""
    settings = get_settings()
    col_name = f"{settings.qdrant_test_collection}_wf_{uuid.uuid4().hex[:8]}"
    client = get_qdrant_client()

    # Ensure an owner user exists for policy ingestion
    if db_session.scalar(select(func.count(User.id))) == 0:
        db_session.add(
            User(
                email="wf.policy.owner@buildwise-synthetic.local",
                full_name="Policy Owner",
                role="finance_approver",
            )
        )
        db_session.flush()

    ingest_policies(session=db_session, qdrant_client=client, collection_name=col_name)
    try:
        yield col_name
    finally:
        if client.collection_exists(collection_name=col_name):
            client.delete_collection(collection_name=col_name)


@pytest.fixture()
def wf_api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to isolated db_session."""
    test_user = User(
        email=f"wf.api.{uuid.uuid4().hex[:6]}@buildwise-synthetic.local",
        full_name="Workflow API User",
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


def _create_base_pr(
    session: Session,
    *,
    budget: Decimal = Decimal("200000.00"),
    qty: Decimal = Decimal("100.000"),
) -> tuple[ProcurementRequest, ProcurementRequestItem, Material, User]:
    user = User(
        email=f"wf.buyer.{uuid.uuid4().hex[:6]}@buildwise-synthetic.local",
        full_name="Workflow Buyer",
        role="procurement_officer",
    )
    session.add(user)
    session.flush()

    project = Project(
        project_code=f"PRJ-WF-{uuid.uuid4().hex[:4]}",
        name="Workflow Tower",
        location="Pune, Maharashtra",
        project_type="commercial",
        manager_id=user.id,
    )
    cat = MaterialCategory(
        code=f"CAT-{uuid.uuid4().hex[:4]}", name=f"Cat-{uuid.uuid4().hex[:4]}"
    )
    session.add_all([project, cat])
    session.flush()

    mat = Material(
        sku=f"MAT-{uuid.uuid4().hex[:6]}",
        name="OPC 53 Grade Cement",
        category_id=cat.id,
        unit_of_measure="bag",
        standard_unit_price=Decimal("410.00"),
        specifications={"grade": "OPC-53", "weight_kg": 50},
    )
    session.add(mat)
    session.flush()

    pr = ProcurementRequest(
        request_number=f"PR-WF-{uuid.uuid4().hex[:6]}",
        project_id=project.id,
        requester_id=user.id,
        title="Workflow Cement Batch",
        required_by_date=date(2026, 7, 15),
        estimated_budget=budget,
    )
    session.add(pr)
    session.flush()

    pr_item = ProcurementRequestItem(
        procurement_request_id=pr.id,
        material_id=mat.id,
        line_number=1,
        quantity=qty,
        unit_of_measure="bag",
        estimated_unit_price=Decimal("410.00"),
        specifications={"grade": "OPC-53", "weight_kg": 50},
    )
    session.add(pr_item)
    session.flush()
    return pr, pr_item, mat, user


def _add_vendor_with_quote(
    session: Session,
    pr: ProcurementRequest,
    pr_item: ProcurementRequestItem,
    mat: Material,
    *,
    code: str,
    total_amount: Decimal,
    qty: Decimal = Decimal("100.000"),
    specs: dict[str, Any] | None = None,
    valid_until: date = date(2026, 6, 30),
    status: str = "submitted",
    lead_days: int | None = 5,
    include_item: bool = True,
    with_snapshot: bool = True,
    quality_rate: Decimal = Decimal("96.00"),
    otd_rate: Decimal = Decimal("95.00"),
    expired_doc: bool = False,
) -> tuple[Vendor, Quotation]:
    vendor = Vendor(
        vendor_code=code,
        legal_name=f"Synthetic {code} Pvt Ltd",
        status="active",
        payment_terms_days=45,
    )
    session.add(vendor)
    session.flush()

    session.add(
        VendorDocument(
            vendor_id=vendor.id,
            document_type="TRADE_LICENSE",
            document_number=f"TRD-{code}",
            issue_date=date(2025, 1, 1),
            expiry_date=date(2025, 12, 31) if expired_doc else date(2027, 12, 31),
            verification_status="expired" if expired_doc else "verified",
        )
    )
    if with_snapshot:
        session.add(
            VendorPerformanceSnapshot(
                vendor_id=vendor.id,
                snapshot_date=date(2026, 6, 1),
                on_time_delivery_rate=otd_rate,
                quality_acceptance_rate=quality_rate,
                price_competitiveness_score=Decimal("88.00"),
                overall_score=Decimal("92.00"),
                total_orders_evaluated=6,
            )
        )

    q = Quotation(
        procurement_request_id=pr.id,
        vendor_id=vendor.id,
        quotation_number=f"QT-{code}",
        quotation_date=date(2026, 6, 1),
        valid_until=valid_until,
        status=status,
        subtotal_amount=total_amount,
        total_amount=total_amount,
        delivery_lead_days=lead_days,
        payment_terms="Net 45 days",
    )
    session.add(q)
    session.flush()

    if include_item:
        session.add(
            QuotationItem(
                quotation_id=q.id,
                procurement_request_id=pr.id,
                procurement_request_item_id=pr_item.id,
                material_id=mat.id,
                quantity=qty,
                unit_price=(total_amount / qty).quantize(Decimal("0.01")),
                line_total=total_amount,
                specifications=specs if specs is not None else {"grade": "OPC-53", "weight_kg": 50},
            )
        )
    session.flush()
    return vendor, q


# ---------------------------------------------------------------------------
# 10 End-to-End Scenarios
# ---------------------------------------------------------------------------


def test_scenario_1_multiple_valid_quotations_no_auto_po(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 1: Multiple valid quotes -> COMPLETED, ranked, zero POs created."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S1-A", total_amount=Decimal("42000.00"), quality_rate=Decimal("98.00")
    )
    _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S1-B", total_amount=Decimal("45000.00"), quality_rate=Decimal("90.00")
    )
    _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S1-C", total_amount=Decimal("48000.00"), quality_rate=Decimal("88.00")
    )

    po_before = db_session.scalar(select(func.count(PurchaseOrder.id))) or 0
    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Evaluate cement quotations for Workflow Tower",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    po_after = db_session.scalar(select(func.count(PurchaseOrder.id))) or 0

    assert resp.workflow_status == "COMPLETED"
    assert resp.recommendation is not None
    assert resp.recommendation.auto_po_created is False
    assert resp.recommendation.requires_human_approval is True
    assert po_after == po_before
    assert len(resp.agent_execution_summary) >= 5
    assert resp.policy_evidence is not None and resp.policy_evidence.rag_evidence is not None


def test_scenario_2_lowest_price_fails_specifications(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 2: Lowest-price vendor fails specs and is disqualified."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    v_cheap, _ = _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S2-CHEAP",
        total_amount=Decimal("30000.00"),
        specs={"grade": "PPC-WRONG", "weight_kg": 50},
    )
    v_valid, _ = _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S2-VALID", total_amount=Decimal("42000.00")
    )
    _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S2-VALID2", total_amount=Decimal("44000.00")
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Select compliant cement supplier",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.recommendation is not None
    assert resp.recommendation.recommended_vendor_id == v_valid.id
    assert v_cheap.id in resp.eligibility_results["disqualified_vendor_ids"]


def test_scenario_3_budget_exceeded(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 3: Over-budget quotations are disqualified."""
    pr, pr_item, mat, _ = _create_base_pr(db_session, budget=Decimal("40000.00"))
    v_over, _ = _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S3-OVER", total_amount=Decimal("55000.00")
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Evaluate cement quotes within 40,000 budget",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.workflow_status == "NO_SUITABLE_VENDOR"
    assert v_over.id in resp.eligibility_results["disqualified_vendor_ids"]


def test_scenario_4_incomplete_quotation(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 4: Incomplete quotation triggers NEEDS_MANUAL_REVIEW."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S4-INC",
        total_amount=Decimal("40000.00"),
        include_item=False,
        lead_days=None,
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Review incomplete cement quotation",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.workflow_status == "NEEDS_MANUAL_REVIEW"


def test_scenario_5_expired_quotation(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 5: Expired quotation is disqualified."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    v_exp, _ = _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S5-EXP",
        total_amount=Decimal("39000.00"),
        valid_until=date(2026, 6, 5),
        status="expired",
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Check expired cement quotation",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.workflow_status == "NO_SUITABLE_VENDOR"
    assert v_exp.id in resp.eligibility_results["disqualified_vendor_ids"]


def test_scenario_6_insufficient_quantity(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 6: Quoted quantity below requested quantity routes to manual review."""
    pr, pr_item, mat, _ = _create_base_pr(db_session, qty=Decimal("100.000"))
    _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S6-QTY",
        total_amount=Decimal("25000.00"),
        qty=Decimal("60.000"),
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Check partial quantity cement quote",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.workflow_status == "NEEDS_MANUAL_REVIEW"


def test_scenario_7_poor_quality_history(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 7: Vendor with poor historical quality ranks below high-quality vendor."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    v_poor, _ = _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S7-POOR",
        total_amount=Decimal("42000.00"),
        quality_rate=Decimal("45.00"),
        otd_rate=Decimal("50.00"),
    )
    v_high, _ = _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S7-HIGH",
        total_amount=Decimal("42000.00"),
        quality_rate=Decimal("99.00"),
        otd_rate=Decimal("98.00"),
    )
    _add_vendor_with_quote(
        db_session, pr, pr_item, mat, code="V-S7-MID", total_amount=Decimal("43000.00"), quality_rate=Decimal("80.00")
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Rank cement vendors by quality and delivery",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.recommendation is not None
    assert resp.recommendation.recommended_vendor_id == v_high.id
    assert resp.recommendation.recommended_vendor_id != v_poor.id


def test_scenario_8_missing_historical_records(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 8: Missing vendor history is surfaced in warnings and scores."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S8-NEWH",
        total_amount=Decimal("41000.00"),
        with_snapshot=False,
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Evaluate new vendor with no history",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert len(resp.vendor_scores) == 1
    assert len(resp.vendor_scores[0].evaluation.missing_historical_data) >= 3
    assert any("missing historical data" in w for w in resp.warnings)


def test_scenario_9_ambiguous_requirements_needs_clarification(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 9: Ambiguous natural-language request short-circuits to NEEDS_CLARIFICATION."""
    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Please procure construction stuff soon",
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.workflow_status == "NEEDS_CLARIFICATION"
    assert resp.parsed_requirements is not None
    assert resp.parsed_requirements.is_sufficient_to_proceed is False
    # Downstream quotation/compliance/decision nodes must be skipped
    executed_agents = {a.agent_name for a in resp.agent_execution_summary}
    assert "decision_agent" not in executed_agents


def test_scenario_10_no_suitable_vendor_expired_docs(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Scenario 10: Vendor with expired compliance docs is disqualified -> NO_SUITABLE_VENDOR."""
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    v_bad, _ = _add_vendor_with_quote(
        db_session,
        pr,
        pr_item,
        mat,
        code="V-S10-DOC",
        total_amount=Decimal("40000.00"),
        expired_doc=True,
    )

    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Check vendor with expired compliance docs",
            procurement_request_id=pr.id,
            as_of_date=date(2026, 6, 15),
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
    )
    assert resp.workflow_status == "NO_SUITABLE_VENDOR"
    assert v_bad.id in resp.eligibility_results["disqualified_vendor_ids"]


# ---------------------------------------------------------------------------
# Mocked LLM structured output, retry, max_iterations, and API endpoint tests
# ---------------------------------------------------------------------------


class _FakeStructuredRunnable:
    def __init__(self, fail_times: int = 0) -> None:
        self.calls = 0
        self.fail_times = fail_times

    def invoke(self, messages: Any) -> ProcurementRequirement:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("Transient LLM timeout")
        return ProcurementRequirement(
            mode="exploratory_nl",
            procurement_request_id=None,
            items=[RequestedMaterialItem(material_name="TMT Rebar 16mm", quantity=Decimal("10"), unit="mt")],
            budget_amount=Decimal("600000.00"),
            is_sufficient_to_proceed=True,
        )


class _FakeChatModel:
    def __init__(self, fail_times: int = 0) -> None:
        self.runnable = _FakeStructuredRunnable(fail_times=fail_times)

    def with_structured_output(self, schema: Any) -> _FakeStructuredRunnable:
        return self.runnable


def test_mocked_llm_structured_output_with_retry_and_max_iterations(
    db_session: Session, workflow_qdrant_collection: str
) -> None:
    """Verify mocked LLM structured output retry and max_iterations guard."""
    fake_llm = _FakeChatModel(fail_times=1)
    resp = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Need 10 mt TMT Rebar 16mm under 600000 INR",
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
        llm=fake_llm,  # type: ignore[arg-type]
    )
    assert fake_llm.runnable.calls == 2
    assert resp.parsed_requirements is not None
    assert resp.parsed_requirements.items[0].material_name == "TMT Rebar 16mm"

    # Max iterations guard
    pr, pr_item, mat, _ = _create_base_pr(db_session)
    _add_vendor_with_quote(db_session, pr, pr_item, mat, code="V-MAX-1", total_amount=Decimal("41000.00"))
    capped = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Test max iterations",
            procurement_request_id=pr.id,
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
        qdrant_collection=workflow_qdrant_collection,
        max_iterations=2,
    )
    assert capped.workflow_status == "FAILED"
    assert "maximum iteration limit" in capped.explanation.lower()


def test_procurement_api_endpoints_and_llm_health(
    db_session: Session, wf_api_client: TestClient, workflow_qdrant_collection: str
) -> None:
    """Verify /api/v1/procurement/llm-health and /api/v1/procurement/analyze."""
    health = wf_api_client.get("/api/v1/procurement/llm-health")
    assert health.status_code == 200
    body = health.json()
    assert body["provider"] == "groq"
    assert "api_key" not in str(body).replace("api_key_configured", "")

    pr, pr_item, mat, _ = _create_base_pr(db_session)
    _add_vendor_with_quote(db_session, pr, pr_item, mat, code="V-API-1", total_amount=Decimal("41000.00"))

    analyze = wf_api_client.post(
        "/api/v1/procurement/analyze",
        json={
            "natural_language_request": "Analyze cement procurement request",
            "procurement_request_id": pr.id,
            "as_of_date": "2026-06-15",
        },
    )
    assert analyze.status_code == 200
    res = analyze.json()
    assert res["workflow_status"] in {"COMPLETED", "NEEDS_MANUAL_REVIEW"}
    assert res["recommendation"]["auto_po_created"] is False
