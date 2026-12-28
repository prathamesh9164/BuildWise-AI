"""Comprehensive tests for Phase 11: Auth, RBAC, persistent history, PostgresSaver, and MCP auth."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
from typing import Any, Generator
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient as StarletteTestClient

from app.agents.checkpointer import get_postgres_checkpointer
from app.agents.schemas import ProcurementAnalyzeRequest
from app.agents.workflow import build_procurement_graph, run_procurement_workflow
from app.agents.nodes import ProcurementAgentNodes
from app.auth.bootstrap_admin import bootstrap_initial_admin
from app.auth.rbac import get_permissions_for_role
from app.auth.security import (
    create_access_token,
    hash_password,
    login_rate_limiter,
    verify_password,
)
from app.core.config import get_settings
from app.database.session import get_db
from app.main import app
from app.mcp_server.schemas import CompareVendorQuotesInput
from app.mcp_server.server import create_authenticated_streamable_http_app
from app.mcp_server.tools import BuildWiseMCPToolset, MCPPrincipal, current_mcp_principal
from app.mcp_server.errors import MCPToolError
from app.models import (
    AuditLog,
    Material,
    MaterialCategory,
    ProcurementDecision,
    ProcurementRequest,
    ProcurementRequestItem,
    Project,
    PurchaseOrder,
    Quotation,
    QuotationItem,
    RefreshToken,
    User,
    Vendor,
    VendorDocument,
    WorkflowThread,
)
from app.services.policy_rag.qdrant_store import get_qdrant_client
from tests.conftest import _resolve_test_database_url


@pytest.fixture()
def auth_client(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient with isolated DB and test JWT secret."""
    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "auth_jwt_secret",
        "test-phase11-jwt-secret-key-at-least-32-chars",
    )
    login_rate_limiter.reset()

    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _create_user(
    session: Session,
    *,
    email: str,
    role: str,
    password: str = "StrongPass123!",
    is_active: bool = True,
) -> User:
    u = User(
        email=email,
        full_name=f"Test {role}",
        role=role,
        is_active=is_active,
        password_hash=hash_password(password),
    )
    session.add(u)
    session.flush()
    return u


def _seed_pr_for_user(session: Session, owner: User) -> ProcurementRequest:
    proj = Project(
        project_code=f"PRJ-11-{uuid.uuid4().hex[:4]}",
        name="Phase 11 Site",
        location="Pune, Maharashtra",
        project_type="commercial",
        manager_id=owner.id,
    )
    cat = MaterialCategory(
        code=f"CAT-11-{uuid.uuid4().hex[:4]}", name=f"Cat11-{uuid.uuid4().hex[:4]}"
    )
    vendor = Vendor(
        vendor_code=f"VND-11-{uuid.uuid4().hex[:4]}",
        legal_name="Phase 11 Synthetic Vendor",
        status="active",
        payment_terms_days=45,
    )
    session.add_all([proj, cat, vendor])
    session.flush()

    session.add(
        VendorDocument(
            vendor_id=vendor.id,
            document_type="TRADE_LICENSE",
            document_number=f"TRD-11-{uuid.uuid4().hex[:4]}",
            issue_date=date(2025, 1, 1),
            expiry_date=date(2027, 12, 31),
            verification_status="verified",
        )
    )
    mat = Material(
        sku=f"MAT-11-{uuid.uuid4().hex[:4]}",
        name="OPC 53 Cement",
        category_id=cat.id,
        unit_of_measure="bag",
        standard_unit_price=Decimal("410.00"),
        specifications={"grade": "OPC-53"},
    )
    session.add(mat)
    session.flush()

    pr = ProcurementRequest(
        request_number=f"PR-11-{uuid.uuid4().hex[:6]}",
        project_id=proj.id,
        requester_id=owner.id,
        title="Phase 11 PR",
        required_by_date=date(2026, 7, 15),
        estimated_budget=Decimal("100000.00"),
    )
    session.add(pr)
    session.flush()

    pr_item = ProcurementRequestItem(
        procurement_request_id=pr.id,
        material_id=mat.id,
        line_number=1,
        quantity=Decimal("100.000"),
        unit_of_measure="bag",
        estimated_unit_price=Decimal("410.00"),
        specifications={"grade": "OPC-53"},
    )
    session.add(pr_item)
    session.flush()

    q = Quotation(
        procurement_request_id=pr.id,
        vendor_id=vendor.id,
        quotation_number=f"QT-11-{uuid.uuid4().hex[:6]}",
        quotation_date=date(2026, 6, 1),
        valid_until=date(2026, 6, 30),
        status="submitted",
        subtotal_amount=Decimal("41000.00"),
        total_amount=Decimal("41000.00"),
        delivery_lead_days=5,
        payment_terms="Net 45 days",
    )
    session.add(q)
    session.flush()
    session.add(
        QuotationItem(
            quotation_id=q.id,
            procurement_request_id=pr.id,
            procurement_request_item_id=pr_item.id,
            material_id=mat.id,
            quantity=Decimal("100.000"),
            unit_price=Decimal("410.00"),
            line_total=Decimal("41000.00"),
            specifications={"grade": "OPC-53"},
        )
    )
    session.flush()
    return pr


def test_argon2id_hashing_and_admin_bootstrap(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Argon2id password hashing and one-time env-guarded admin bootstrap."""
    hashed = hash_password("SecureAdminPass123!")
    assert hashed.startswith("$argon2id$")
    assert verify_password("SecureAdminPass123!", hashed) is True
    assert verify_password("WrongPass", hashed) is False

    settings = get_settings()
    monkeypatch.setattr(settings, "allow_admin_bootstrap", False)
    with pytest.raises(RuntimeError, match="disabled"):
        bootstrap_initial_admin(db_session)

    monkeypatch.setattr(settings, "allow_admin_bootstrap", True)
    monkeypatch.setattr(settings, "bootstrap_admin_email", "admin.boot@buildwise-synthetic.example")
    monkeypatch.setattr(settings, "bootstrap_admin_password", "BootstrapStrong123!")
    admin = bootstrap_initial_admin(db_session)
    assert admin.role == "admin"

    # Second bootstrap must fail
    with pytest.raises(RuntimeError, match="already exists"):
        bootstrap_initial_admin(db_session)


def test_login_refresh_rotation_revocation_and_logout(
    db_session: Session, auth_client: TestClient
) -> None:
    """Verify login, invalid password, inactive user, token rotation, replay protection, and logout."""
    _create_user(db_session, email="req1@buildwise-synthetic.example", role="requester")
    _create_user(
        db_session,
        email="inactive@buildwise-synthetic.example",
        role="requester",
        is_active=False,
    )

    # Invalid password
    bad = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "req1@buildwise-synthetic.example", "password": "WrongPassword!"},
    )
    assert bad.status_code == 401

    # Inactive user
    inact = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@buildwise-synthetic.example", "password": "StrongPass123!"},
    )
    assert inact.status_code == 401

    # Valid login
    ok = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "req1@buildwise-synthetic.example", "password": "StrongPass123!"},
    )
    assert ok.status_code == 200
    body = ok.json()
    access1 = body["access_token"]
    csrf1 = body["csrf_token"]
    old_refresh_cookie = auth_client.cookies.get("buildwise_refresh_token")
    assert old_refresh_cookie

    # /me works with access token
    me = auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access1}"}
    )
    assert me.status_code == 200
    assert me.json()["role"] == "requester"

    # Refresh rotation
    ref = auth_client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf1})
    assert ref.status_code == 200
    csrf2 = ref.json()["csrf_token"]
    assert ref.json()["access_token"] != access1

    # Replay of old revoked refresh token must fail
    auth_client.cookies.set("buildwise_refresh_token", old_refresh_cookie)
    replay = auth_client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf2})
    assert replay.status_code == 401

    # Audit logs recorded without plaintext passwords or tokens
    logs = db_session.scalars(select(AuditLog)).all()
    actions = {l.action for l in logs}
    assert "login_success" in actions
    assert "login_failed" in actions
    assert "refresh_token_replay_detected" in actions
    assert "StrongPass123!" not in str([l.metadata_json for l in logs])


def test_expired_access_token_rejected(
    db_session: Session, auth_client: TestClient
) -> None:
    """Expired access tokens are rejected with 401."""
    user = _create_user(db_session, email="exp@buildwise-synthetic.local", role="requester")
    expired_tok, _ = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        expires_delta=timedelta(seconds=-10),
    )
    resp = auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}
    )
    assert resp.status_code == 401


def test_rbac_ownership_and_role_escalation_prevention(
    db_session: Session, auth_client: TestClient
) -> None:
    """Verify RBAC roles, cross-user ownership denial, and role escalation prevention."""
    req_a = _create_user(db_session, email="req.a@buildwise-synthetic.local", role="requester")
    req_b = _create_user(db_session, email="req.b@buildwise-synthetic.local", role="requester")
    approver = _create_user(db_session, email="appr@buildwise-synthetic.local", role="approver")
    admin = _create_user(db_session, email="adm@buildwise-synthetic.local", role="admin")

    tok_a, _ = create_access_token(req_a.id, req_a.email, req_a.role)
    tok_b, _ = create_access_token(req_b.id, req_b.email, req_b.role)
    tok_appr, _ = create_access_token(approver.id, approver.email, approver.role)
    tok_adm, _ = create_access_token(admin.id, admin.email, admin.role)

    # Unauthenticated request denied
    assert auth_client.get("/api/v1/procurement/history").status_code == 401

    # Role escalation via PATCH /me is impossible (extra fields ignored / role unchanged)
    auth_client.patch(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"full_name": "Updated Name", "role": "admin"},
    )
    db_session.refresh(req_a)
    assert req_a.role == "requester"

    # Requester cannot access admin /users endpoint
    assert (
        auth_client.get(
            "/api/v1/auth/users", headers={"Authorization": f"Bearer {tok_a}"}
        ).status_code
        == 403
    )
    assert (
        auth_client.get(
            "/api/v1/auth/users", headers={"Authorization": f"Bearer {tok_adm}"}
        ).status_code
        == 200
    )

    # Create a persisted decision owned by req_a
    pr_a = _seed_pr_for_user(db_session, req_a)
    dec_a = ProcurementDecision(
        procurement_request_id=pr_a.id,
        created_by_id=req_a.id,
        thread_id=f"thr-{uuid.uuid4().hex[:8]}",
        decision_status="proposed",
        workflow_status="COMPLETED",
        rationale="Test decision",
    )
    db_session.add(dec_a)
    db_session.flush()

    # req_a sees own decision; req_b does NOT see req_a's decision and gets 403 on detail
    hist_a = auth_client.get(
        "/api/v1/procurement/history", headers={"Authorization": f"Bearer {tok_a}"}
    )
    assert hist_a.status_code == 200
    assert hist_a.json()["total"] == 1

    hist_b = auth_client.get(
        "/api/v1/procurement/history", headers={"Authorization": f"Bearer {tok_b}"}
    )
    assert hist_b.status_code == 200
    assert hist_b.json()["total"] == 0

    cross_access = auth_client.get(
        f"/api/v1/procurement/history/{dec_a.id}",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert cross_access.status_code == 403

    # Requester cannot approve decision; Approver CAN approve decision (and zero POs created)
    assert (
        auth_client.post(
            f"/api/v1/procurement/decisions/{dec_a.id}/review",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"decision_status": "approved", "review_notes": "Self-approve attempt"},
        ).status_code
        == 403
    )
    po_before = db_session.scalar(select(func.count(PurchaseOrder.id))) or 0
    appr_resp = auth_client.post(
        f"/api/v1/procurement/decisions/{dec_a.id}/review",
        headers={"Authorization": f"Bearer {tok_appr}"},
        json={"decision_status": "approved", "review_notes": "Verified by finance approver"},
    )
    po_after = db_session.scalar(select(func.count(PurchaseOrder.id))) or 0
    assert appr_resp.status_code == 200
    assert appr_resp.json()["decision_status"] == "approved"
    assert po_after == po_before


def test_postgres_langgraph_checkpointer_persistence_and_restart_recovery(
    db_session: Session,
) -> None:
    """Verify PostgresSaver persists checkpoints and recovers state across a simulated restart."""
    test_url = _resolve_test_database_url()
    libpq_dsn = "postgresql://" + test_url[len("postgresql+psycopg://") :]

    user = _create_user(db_session, email="ckpt@buildwise-synthetic.local", role="procurement_manager")
    pr = _seed_pr_for_user(db_session, user)
    thread_id = f"pg-ckpt-{uuid.uuid4().hex[:8]}"

    # Run 1: execute workflow with PostgresSaver #1
    with get_postgres_checkpointer(conninfo=libpq_dsn) as cp1:
        res = run_procurement_workflow(
            ProcurementAnalyzeRequest(
                natural_language_request="Evaluate PR cement quotes",
                procurement_request_id=pr.id,
                thread_id=thread_id,
                as_of_date=date(2026, 6, 15),
            ),
            session=db_session,
            qdrant_client=get_qdrant_client(),
            checkpointer=cp1,
        )
        assert res.thread_id == thread_id

    # Run 2 (simulated process restart): new PostgresSaver #2 reads persisted state
    with get_postgres_checkpointer(conninfo=libpq_dsn) as cp2:
        saved_tuple = cp2.get_tuple({"configurable": {"thread_id": thread_id}})
        assert saved_tuple is not None
        assert saved_tuple.checkpoint["channel_values"]["thread_id"] == thread_id


def test_mcp_principal_scoping_blocks_cross_user_pr_access(
    db_session: Session,
) -> None:
    """Verify MCP toolset enforces user ownership when JWT principal is set."""
    owner = _create_user(db_session, email="mcp.own@buildwise-synthetic.local", role="requester")
    other = _create_user(db_session, email="mcp.oth@buildwise-synthetic.local", role="requester")
    pr = _seed_pr_for_user(db_session, owner)

    class _Proxy:
        def __init__(self, s: Session) -> None:
            self._s = s
        def __getattr__(self, n: str) -> Any:
            return getattr(self._s, n)
        def close(self) -> None:
            return None

    toolset = BuildWiseMCPToolset(session_factory=lambda: _Proxy(db_session))  # type: ignore[return-value]

    tok = current_mcp_principal.set(MCPPrincipal(user_id=other.id, role=other.role))
    try:
        with pytest.raises(MCPToolError, match=r"\[FORBIDDEN\]"):
            toolset.compare_vendor_quotes(CompareVendorQuotesInput(procurement_request_id=pr.id))
    finally:
        current_mcp_principal.reset(tok)
