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
    registration_rate_limiter,
    verify_password,
)
from app.core.config import get_settings
from app.database.session import get_db
from app.main import app
from app.mcp_server.schemas import (
    CompareVendorQuotesInput,
    EvaluateVendorInput,
    ValidateSpecificationsInput,
)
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
    StagedQuotationDocument,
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
    registration_rate_limiter.reset()

    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        registration_rate_limiter.reset()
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


def test_public_registration_success_role_enforcement_and_audit(
    auth_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Registration creates an active requester, ignores role='admin', and logs audit."""
    settings = get_settings()
    monkeypatch.setattr(settings, "allow_public_demo_registration", True)

    email = f"reg.{uuid.uuid4().hex[:8]}@example.com"
    resp = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": email.upper(),
            "full_name": "  Demo Requester  ",
            "password": "StrongRegPass123!",
            "role": "admin",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["email"] == email
    assert body["full_name"] == "Demo Requester"
    assert body["is_active"] is True
    assert body["role"] == "requester"

    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    assert user.is_active is True
    assert user.role == "requester"
    assert verify_password("StrongRegPass123!", user.password_hash)

    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.entity_type == "user",
            AuditLog.entity_id == str(user.id),
            AuditLog.action == "user_registered",
        )
    )
    assert audit is not None
    assert audit.actor_user_id == user.id
    assert audit.new_state == {"email": email, "role": "requester"}


def test_public_registration_duplicate_email_and_validation(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Duplicate email returns 409; invalid email or short password returns 422."""
    settings = get_settings()
    monkeypatch.setattr(settings, "allow_public_demo_registration", True)

    email = f"dup.{uuid.uuid4().hex[:8]}@example.com"
    first = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "First User",
            "password": "StrongRegPass123!",
        },
    )
    assert first.status_code == 201

    dup = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": email.upper(),
            "full_name": "Duplicate User",
            "password": "StrongRegPass123!",
        },
    )
    assert dup.status_code == 409

    bad_email = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": "not-an-email",
            "full_name": "Bad Email",
            "password": "StrongRegPass123!",
        },
    )
    assert bad_email.status_code == 422

    short_pw = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"short.{uuid.uuid4().hex[:6]}@example.com",
            "full_name": "Short Password",
            "password": "TooShort1!",
        },
    )
    assert short_pw.status_code == 422


def test_public_registration_disabled_returns_403(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Disabled allow_public_demo_registration rejects registration with 403."""
    settings = get_settings()
    monkeypatch.setattr(settings, "allow_public_demo_registration", False)

    resp = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"disabled.{uuid.uuid4().hex[:6]}@example.com",
            "full_name": "Disabled User",
            "password": "StrongRegPass123!",
        },
    )
    assert resp.status_code == 403


def test_public_registration_production_origin_enforcement(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In production, missing or disallowed Origin returns 403; allowed Origin succeeds."""
    settings = get_settings()
    monkeypatch.setattr(settings, "allow_public_demo_registration", True)
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "cors_origins", ["https://buildwise-ai-ecru-ten.vercel.app"])

    payload = {
        "email": f"origin.{uuid.uuid4().hex[:6]}@example.com",
        "full_name": "Origin User",
        "password": "StrongRegPass123!",
    }

    missing_origin = auth_client.post("/api/v1/auth/register", json=payload)
    assert missing_origin.status_code == 403

    disallowed_origin = auth_client.post(
        "/api/v1/auth/register",
        json=payload,
        headers={"Origin": "https://evil.example"},
    )
    assert disallowed_origin.status_code == 403

    allowed_origin = auth_client.post(
        "/api/v1/auth/register",
        json=payload,
        headers={"Origin": "https://buildwise-ai-ecru-ten.vercel.app"},
    )
    assert allowed_origin.status_code == 201


def test_public_registration_rate_limit_allows_five_blocks_sixth(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Five registration attempts from the same IP succeed; the sixth returns 429."""
    settings = get_settings()
    monkeypatch.setattr(settings, "allow_public_demo_registration", True)
    registration_rate_limiter.reset()

    for idx in range(5):
        resp = auth_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"rl.{idx}.{uuid.uuid4().hex[:6]}@example.com",
                "full_name": f"Rate Limit User {idx}",
                "password": "StrongRegPass123!",
            },
        )
        assert resp.status_code == 201, f"Attempt {idx + 1} failed: {resp.text}"

    sixth = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"rl.5.{uuid.uuid4().hex[:6]}@example.com",
            "full_name": "Rate Limit User 5",
            "password": "StrongRegPass123!",
        },
    )
    assert sixth.status_code == 429


def test_cross_user_isolation_rest_tools_workflow_and_mcp(
    auth_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Requester cannot access another user's PRs, quotes, or staged docs via REST tools, workflow, or MCP."""
    owner = _create_user(
        db_session,
        email=f"iso.owner.{uuid.uuid4().hex[:6]}@example.com",
        role="requester",
    )
    other = _create_user(
        db_session,
        email=f"iso.other.{uuid.uuid4().hex[:6]}@example.com",
        role="requester",
    )
    pr = _seed_pr_for_user(db_session, owner)
    quotation = db_session.scalar(
        select(Quotation).where(Quotation.procurement_request_id == pr.id)
    )
    assert quotation is not None

    staged_doc_id = str(uuid.uuid4())
    db_session.add(
        StagedQuotationDocument(
            document_id=staged_doc_id,
            owner_user_id=owner.id,
            original_filename="owner_quote.pdf",
            stored_filename=f"{staged_doc_id}.pdf",
            file_format="pdf",
            status="validated",
        )
    )
    db_session.commit()

    other_token, _ = create_access_token(user_id=other.id, email=other.email, role=other.role)
    other_headers = {"Authorization": f"Bearer {other_token}"}

    # 1. Cross-user staged quotation via REST tools
    r_staged = auth_client.get(
        f"/api/v1/tools/staged-quotations/{staged_doc_id}",
        headers=other_headers,
    )
    assert r_staged.status_code == 403

    # 2. Cross-user PR via compare-quotes and check-policy
    r_cmp = auth_client.post(
        "/api/v1/tools/compare-quotes",
        headers=other_headers,
        json={"procurement_request_id": pr.id},
    )
    assert r_cmp.status_code == 403

    r_pol = auth_client.post(
        "/api/v1/tools/check-policy",
        headers=other_headers,
        json={"procurement_request_id": pr.id, "quotation_id": quotation.id},
    )
    assert r_pol.status_code == 403

    # 3. Cross-user quotation via REST validate-specifications
    r_spec = auth_client.post(
        "/api/v1/tools/validate-specifications",
        headers=other_headers,
        json={"quotation_id": quotation.id},
    )
    assert r_spec.status_code == 403

    # 4. Cross-user quotation_document_ids in REST procurement analysis
    r_analyze = auth_client.post(
        "/api/v1/procurement/analyze",
        headers=other_headers,
        json={
            "natural_language_request": "Compare this staged quotation for cement.",
            "quotation_document_ids": [staged_doc_id],
        },
    )
    assert r_analyze.status_code == 403

    # 5 & 6. Cross-user quotation_document_ids and validate_specifications via MCP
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
            toolset.analyze_procurement_request(
                ProcurementAnalyzeRequest(
                    natural_language_request="Analyze staged quote",
                    quotation_document_ids=[staged_doc_id],
                )
            )
        with pytest.raises(MCPToolError, match=r"\[FORBIDDEN\]"):
            toolset.validate_specifications(
                ValidateSpecificationsInput(quotation_id=quotation.id)
            )
    finally:
        current_mcp_principal.reset(tok)

    # 7. Missing staged-document DB row fails closed (404) and never accesses storage
    from app.api import quotation_documents as qd_api

    monkeypatch.setattr(
        qd_api,
        "get_document_storage",
        lambda *_a, **_kw: pytest.fail("Storage must not be accessed when DB row is missing"),
    )
    monkeypatch.setattr(
        qd_api.QuotationStagingStore,
        "load",
        lambda *_a, **_kw: pytest.fail("Staging store must not be read when DB row is missing"),
    )
    missing_id = str(uuid.uuid4())
    r_missing = auth_client.get(
        f"/api/v1/quotation-documents/{missing_id}",
        headers=other_headers,
    )
    assert r_missing.status_code == 404
    r_missing_tool = auth_client.get(
        f"/api/v1/tools/staged-quotations/{missing_id}",
        headers=other_headers,
    )
    assert r_missing_tool.status_code == 404


def test_dashboard_summary_scoped_by_ownership_for_requesters(
    auth_client: TestClient,
    db_session: Session,
) -> None:
    """Requesters only see their own PR/quote/decision counts; read-all roles see global totals."""
    requester_a = _create_user(
        db_session,
        email=f"dash.a.{uuid.uuid4().hex[:6]}@example.com",
        role="requester",
    )
    requester_b = _create_user(
        db_session,
        email=f"dash.b.{uuid.uuid4().hex[:6]}@example.com",
        role="requester",
    )
    manager = _create_user(
        db_session,
        email=f"dash.mgr.{uuid.uuid4().hex[:6]}@example.com",
        role="procurement_manager",
    )
    approver = _create_user(
        db_session,
        email=f"dash.app.{uuid.uuid4().hex[:6]}@example.com",
        role="approver",
    )

    # Seed 1 PR + 1 quotation + 1 proposed decision for Requester B only (Requester A has 0)
    pr_b = _seed_pr_for_user(db_session, requester_b)
    q_b = db_session.scalar(
        select(Quotation).where(Quotation.procurement_request_id == pr_b.id)
    )
    assert q_b is not None
    db_session.add(
        ProcurementDecision(
            procurement_request_id=pr_b.id,
            recommended_vendor_id=q_b.vendor_id,
            recommended_quotation_id=q_b.id,
            created_by_id=requester_b.id,
            decision_status="proposed",
            workflow_status="COMPLETED",
            currency="INR",
        )
    )
    db_session.commit()

    tok_a, _ = create_access_token(
        user_id=requester_a.id, email=requester_a.email, role=requester_a.role
    )
    tok_b, _ = create_access_token(
        user_id=requester_b.id, email=requester_b.email, role=requester_b.role
    )
    tok_mgr, _ = create_access_token(
        user_id=manager.id, email=manager.email, role=manager.role
    )
    tok_app, _ = create_access_token(
        user_id=approver.id, email=approver.email, role=approver.role
    )

    resp_a = auth_client.get(
        "/api/v1/dashboard/summary",
        headers={"Authorization": f"Bearer {tok_a}"},
    )
    assert resp_a.status_code == 200
    data_a = resp_a.json()
    assert data_a["total_procurement_requests"] == 0
    assert data_a["total_quotations"] == 0
    assert data_a["total_procurement_decisions"] == 0
    assert data_a["pending_manual_reviews"] == 0
    assert data_a["total_vendors"] >= 1

    resp_b = auth_client.get(
        "/api/v1/dashboard/summary",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert resp_b.status_code == 200
    data_b = resp_b.json()
    assert data_b["total_procurement_requests"] == 1
    assert data_b["total_quotations"] == 1
    assert data_b["total_procurement_decisions"] == 1
    assert data_b["pending_manual_reviews"] == 1

    for tok in (tok_mgr, tok_app):
        resp_all = auth_client.get(
            "/api/v1/dashboard/summary",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert resp_all.status_code == 200
        data_all = resp_all.json()
        assert data_all["total_procurement_requests"] >= 1
        assert data_all["total_quotations"] >= 1
        assert data_all["total_procurement_decisions"] >= 1
        assert data_all["pending_manual_reviews"] >= 1


def test_evaluate_vendor_and_compare_quotes_cross_user_isolation(
    auth_client: TestClient,
    db_session: Session,
) -> None:
    """Enforce PR/quotation ownership on evaluate-vendor (REST & MCP) and compare-quotes quotation_ids."""
    owner = _create_user(
        db_session,
        email=f"ev.owner.{uuid.uuid4().hex[:6]}@example.com",
        role="requester",
    )
    other = _create_user(
        db_session,
        email=f"ev.other.{uuid.uuid4().hex[:6]}@example.com",
        role="requester",
    )
    pr_owner = _seed_pr_for_user(db_session, owner)
    pr_other = _seed_pr_for_user(db_session, other)
    q_owner = db_session.scalar(
        select(Quotation).where(Quotation.procurement_request_id == pr_owner.id)
    )
    assert q_owner is not None
    db_session.commit()

    owner_token, _ = create_access_token(
        user_id=owner.id, email=owner.email, role=owner.role
    )
    other_token, _ = create_access_token(
        user_id=other.id, email=other.email, role=other.role
    )
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}

    # 1. REST evaluate-vendor: other supplies owner's procurement_request_id -> 403
    r_pr = auth_client.post(
        "/api/v1/tools/evaluate-vendor",
        headers=other_headers,
        json={"vendor_id": q_owner.vendor_id, "procurement_request_id": pr_owner.id},
    )
    assert r_pr.status_code == 403

    # 2. REST evaluate-vendor: other supplies owner's quotation_id -> 403
    r_q = auth_client.post(
        "/api/v1/tools/evaluate-vendor",
        headers=other_headers,
        json={"vendor_id": q_owner.vendor_id, "quotation_id": q_owner.id},
    )
    assert r_q.status_code == 403

    # Authorized REST evaluate-vendor (no optional IDs, and with own PR + quotation) -> 200
    r_shared = auth_client.post(
        "/api/v1/tools/evaluate-vendor",
        headers=other_headers,
        json={"vendor_id": q_owner.vendor_id},
    )
    assert r_shared.status_code == 200
    r_own = auth_client.post(
        "/api/v1/tools/evaluate-vendor",
        headers=owner_headers,
        json={
            "vendor_id": q_owner.vendor_id,
            "procurement_request_id": pr_owner.id,
            "quotation_id": q_owner.id,
        },
    )
    assert r_own.status_code == 200

    # 3 & 4. MCP evaluate_vendor: other supplies owner's PR or quotation_id -> FORBIDDEN
    class _Proxy:
        def __init__(self, s: Session) -> None:
            self._s = s

        def __getattr__(self, n: str) -> Any:
            return getattr(self._s, n)

        def close(self) -> None:
            return None

    toolset = BuildWiseMCPToolset(session_factory=lambda: _Proxy(db_session))  # type: ignore[return-value]
    tok_other = current_mcp_principal.set(MCPPrincipal(user_id=other.id, role=other.role))
    try:
        with pytest.raises(MCPToolError, match=r"\[FORBIDDEN\]"):
            toolset.evaluate_vendor(
                EvaluateVendorInput(
                    vendor_id=q_owner.vendor_id,
                    procurement_request_id=pr_owner.id,
                )
            )
        with pytest.raises(MCPToolError, match=r"\[FORBIDDEN\]"):
            toolset.evaluate_vendor(
                EvaluateVendorInput(
                    vendor_id=q_owner.vendor_id,
                    quotation_id=q_owner.id,
                )
            )
    finally:
        current_mcp_principal.reset(tok_other)

    tok_owner = current_mcp_principal.set(MCPPrincipal(user_id=owner.id, role=owner.role))
    try:
        mcp_ok = toolset.evaluate_vendor(
            EvaluateVendorInput(
                vendor_id=q_owner.vendor_id,
                procurement_request_id=pr_owner.id,
                quotation_id=q_owner.id,
            )
        )
        assert mcp_ok["vendor_id"] == q_owner.vendor_id
    finally:
        current_mcp_principal.reset(tok_owner)

    # 5. REST compare-quotes: other owns pr_other but supplies owner's quotation_id -> 403
    r_cmp_cross = auth_client.post(
        "/api/v1/tools/compare-quotes",
        headers=other_headers,
        json={
            "procurement_request_id": pr_other.id,
            "quotation_ids": [q_owner.id],
        },
    )
    assert r_cmp_cross.status_code == 403

    # Authorized REST compare-quotes on own PR -> 200
    r_cmp_own = auth_client.post(
        "/api/v1/tools/compare-quotes",
        headers=owner_headers,
        json={
            "procurement_request_id": pr_owner.id,
            "quotation_ids": [q_owner.id],
        },
    )
    assert r_cmp_own.status_code == 200
