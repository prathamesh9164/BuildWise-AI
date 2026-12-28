"""Phase 12 security, production configuration, storage, and reliability tests."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.auth.security import (
    PostgresLoginRateLimiter,
    hash_password,
    login_rate_limiter,
)
from app.core.config import Settings, validate_production_settings
from app.core.logging import RedactingJsonFormatter, redact_sensitive_text
from app.database.session import get_db
from app.main import app
from app.models.users import User
from app.services.quotation_ingestion.storage import (
    LocalDocumentStorage,
    S3DocumentStorage,
    get_document_storage,
)


def _valid_prod_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "app_env": "production",
        "debug": False,
        "sql_echo": False,
        "database_url_override": None,
        "postgres_password": "Str0ng_Prod_DB_Password_987!",
        "auth_jwt_secret": "a-very-strong-random-32plus-char-jwt-signing-secret-key",
        "policy_ingest_api_key": "strong-prod-ingest-api-key-1234",
        "auth_cookie_secure": True,
        "cors_origins": ["https://buildwise.example.com"],
        "trusted_hosts": ["buildwise.example.com"],
        "storage_backend": "local",
        "allow_public_registration": False,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_production_settings_validation_accepts_secure_config() -> None:
    settings = _valid_prod_settings()
    validate_production_settings(settings)


@pytest.mark.parametrize(
    "overrides",
    [
        {"debug": True},
        {"sql_echo": True},
        {"postgres_password": "change_me_local_dev_password"},
        {"auth_jwt_secret": "short-secret"},
        {"auth_jwt_secret": "replace-with-32-plus-char-random-jwt-secret"},
        {"policy_ingest_api_key": "change_me_local_ingest_key"},
        {"auth_cookie_secure": False},
        {"cors_origins": ["*"]},
        {"trusted_hosts": ["*"]},
        {"storage_backend": "s3", "s3_bucket": None},
        {"allow_public_registration": True},
    ],
)
def test_production_settings_rejects_insecure_config(overrides: dict[str, object]) -> None:
    settings = _valid_prod_settings(**overrides)
    with pytest.raises(ValueError, match="Invalid production configuration"):
        validate_production_settings(settings)


def test_logging_redacts_secrets_tokens_and_db_passwords() -> None:
    raw = (
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.xyz "
        "db=postgresql+psycopg://user:SuperSecret123@localhost:5432/db "
        "groq=gsk_1234567890abcdef openai=sk-proj-1234567890abcdef"
    )
    cleaned = redact_sensitive_text(raw)
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "SuperSecret123" not in cleaned
    assert "gsk_1234567890abcdef" not in cleaned
    assert "sk-proj-1234567890abcdef" not in cleaned
    assert "***REDACTED***" in cleaned

    formatter = RedactingJsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=raw,
        args=(),
        exc_info=None,
    )
    parsed = json.loads(formatter.format(record))
    assert parsed["level"] == "INFO"
    assert "SuperSecret123" not in parsed["message"]


def test_postgres_shared_rate_limiter_across_workers(db_session: Session) -> None:
    user = User(
        full_name="Rate Limit User",
        email="ratelimit_p12@buildwise-synthetic.example",
        password_hash=hash_password("CorrectPassword123!"),
        role="requester",
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    login_rate_limiter.reset()
    try:
        with TestClient(app) as client:
            for _ in range(10):
                # Simulate distinct worker processes by clearing process-local memory
                login_rate_limiter.reset()
                resp = client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": "ratelimit_p12@buildwise-synthetic.example",
                        "password": "WrongPassword!",
                    },
                )
                assert resp.status_code == 401

            # 11th attempt must still be blocked by PostgreSQL-backed rate limiter
            login_rate_limiter.reset()
            blocked = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "ratelimit_p12@buildwise-synthetic.example",
                    "password": "WrongPassword!",
                },
            )
            assert blocked.status_code == 429

            # Reset via PostgresLoginRateLimiter allows subsequent valid login
            PostgresLoginRateLimiter().reset(
                db_session,
                rate_key="testclient:ratelimit_p12@buildwise-synthetic.example",
                actor_user_id=user.id,
            )
            db_session.flush()
            ok = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "ratelimit_p12@buildwise-synthetic.example",
                    "password": "CorrectPassword123!",
                },
            )
            assert ok.status_code == 200
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()


def test_local_and_s3_document_storage_abstraction() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="buildwise_p12_storage_"))
    try:
        local = LocalDocumentStorage(tmp_dir / "uploads", tmp_dir / "staging")
        local.save_upload("doc1.pdf", b"%PDF-1.4 sample")
        assert local.upload_exists("doc1.pdf")
        assert local.read_upload("doc1.pdf") == b"%PDF-1.4 sample"
        local.save_staging_json("doc1", '{"status":"uploaded"}')
        assert local.load_staging_json("doc1") == '{"status":"uploaded"}'

        with pytest.raises(Exception):
            local.save_upload("../escape.pdf", b"bad")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Mock S3 client
    objects: dict[str, bytes] = {}

    class FakeS3Client:
        def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs: object) -> None:
            assert kwargs.get("ServerSideEncryption") == "AES256"
            objects[f"{Bucket}/{Key}"] = Body

        def get_object(self, Bucket: str, Key: str) -> dict[str, object]:
            return {"Body": io.BytesIO(objects[f"{Bucket}/{Key}"])}

        def head_object(self, Bucket: str, Key: str) -> dict[str, object]:
            if f"{Bucket}/{Key}" not in objects:
                raise KeyError(Key)
            return {}

        def delete_object(self, Bucket: str, Key: str) -> dict[str, object]:
            objects.pop(f"{Bucket}/{Key}", None)
            return {}

    s3 = S3DocumentStorage(
        bucket="buildwise-test-bucket",
        prefix="quotations",
        client=FakeS3Client(),
    )
    uri = s3.save_upload("abc.pdf", b"%PDF-1.4 s3-content")
    assert uri == "s3://buildwise-test-bucket/quotations/uploads/abc.pdf"
    assert s3.upload_exists("abc.pdf")
    assert s3.read_upload("abc.pdf") == b"%PDF-1.4 s3-content"
    materialized = s3.materialize_local_path("abc.pdf")
    try:
        assert materialized.read_bytes() == b"%PDF-1.4 s3-content"
    finally:
        materialized.unlink(missing_ok=True)

    with pytest.raises(ValueError, match="Invalid storage object name"):
        s3.save_upload("../evil.pdf", b"x")

    factory_s3 = get_document_storage(
        SimpleNamespace(  # type: ignore[arg-type]
            storage_backend="s3",
            s3_bucket="my-bucket",
            s3_region="ap-south-1",
            s3_prefix="q",
            s3_endpoint_url=None,
        )
    )
    assert isinstance(factory_s3, S3DocumentStorage)


def test_health_live_and_ready_endpoints_do_not_leak_secrets() -> None:
    with TestClient(app) as client:
        live = client.get("/health/live")
        assert live.status_code == 200
        assert live.json() == {"status": "alive"}

        ready = client.get("/health/ready")
        assert ready.status_code in {200, 503}
        body = ready.json()
        assert "checks" in body
        for key in ("database", "qdrant", "llm_provider", "checkpointer", "mcp", "storage"):
            assert key in body["checks"]
        serialized = json.dumps(body).lower()
        assert "password" not in serialized
        assert "secret" not in serialized
        assert "gsk_" not in serialized


def test_checkpointer_health_states_and_reconnection() -> None:
    from app.agents.checkpointer import (
        get_checkpointer_status,
        get_postgres_checkpointer,
        reset_checkpointer_status,
    )

    reset_checkpointer_status()
    assert get_checkpointer_status()["status"] == "not_initialized"

    # /health/ready reports not_initialized (and ready overall) without opening extra pools
    with TestClient(app) as client:
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["checks"]["checkpointer"] == "not_initialized"

    # Initialize against live PostgreSQL -> ready
    with get_postgres_checkpointer():
        assert get_checkpointer_status()["status"] == "ready"

    with TestClient(app) as client:
        ready2 = client.get("/health/ready")
        assert ready2.status_code == 200
        assert ready2.json()["checks"]["checkpointer"] == "ready"

    # Simulate PostgreSQL disconnection -> unavailable
    bad_status = get_checkpointer_status(
        verify_connection=True,
        conninfo="postgresql://invalid:invalid@127.0.0.1:59999/nonexistent",
    )
    assert bad_status["status"] == "unavailable"
    assert get_checkpointer_status()["status"] == "unavailable"

    # Reconnect against live PostgreSQL -> ready again
    reconnected = get_checkpointer_status(verify_connection=True)
    assert reconnected["status"] == "ready"
    reset_checkpointer_status()


def test_s3_storage_deletion_and_missing_boto3_error() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="buildwise_p121_del_"))
    try:
        local = LocalDocumentStorage(tmp_dir / "uploads", tmp_dir / "staging")
        local.save_upload("d1.pdf", b"%PDF-1.4")
        local.save_staging_json("d1", "{}")
        assert local.delete_upload("d1.pdf") is True
        assert local.delete_upload("d1.pdf") is False
        assert local.delete_staging_json("d1") is True
        assert local.delete_staging_json("d1") is False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    objects: dict[str, bytes] = {}

    class DeleteS3Client:
        def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs: object) -> None:
            objects[f"{Bucket}/{Key}"] = Body

        def head_object(self, Bucket: str, Key: str) -> dict[str, object]:
            if f"{Bucket}/{Key}" not in objects:
                raise KeyError(Key)
            return {}

        def delete_object(self, Bucket: str, Key: str) -> dict[str, object]:
            objects.pop(f"{Bucket}/{Key}", None)
            return {}

    s3 = S3DocumentStorage(bucket="b", prefix="p", client=DeleteS3Client())
    s3.save_upload("doc.pdf", b"data")
    assert s3.upload_exists("doc.pdf") is True
    assert s3.delete_upload("doc.pdf") is True
    assert s3.upload_exists("doc.pdf") is False

    # Without boto3 installed (or when mocked missing), S3 operations raise clear config error
    s3_no_client = S3DocumentStorage(bucket="b", prefix="p", client=None)
    import builtins

    real_import = builtins.__import__

    def mock_import(name: str, *args: object, **kwargs: object):
        if name == "boto3":
            raise ImportError("No module named 'boto3'")
        return real_import(name, *args, **kwargs)

    orig = builtins.__import__
    builtins.__import__ = mock_import  # type: ignore[assignment]
    try:
        with pytest.raises(RuntimeError, match="boto3 is required when STORAGE_PROVIDER"):
            s3_no_client.save_upload("doc.pdf", b"data")
    finally:
        builtins.__import__ = orig


def test_mcp_remote_requires_jwt_in_production_and_blocks_service_token_bypass(
    db_session: Session,
) -> None:
    from datetime import timedelta
    from app.auth.security import create_access_token
    from app.core.config import get_settings
    from app.mcp_server.errors import MCPToolError
    from app.mcp_server.schemas import CompareVendorQuotesInput, ProcurementAnalyzeRequest
    from app.mcp_server.server import create_authenticated_streamable_http_app
    from app.mcp_server.tools import BuildWiseMCPToolset, MCPPrincipal, current_mcp_principal

    # 1. Production mode (require_jwt_only=True) rejects shared MCP_AUTH_TOKEN
    prod_mcp_app = create_authenticated_streamable_http_app(
        auth_token="shared-service-token-123456",
        require_jwt_only=True,
    )
    client = TestClient(prod_mcp_app)
    rejected_service = client.post(
        "/mcp",
        headers={"Authorization": "Bearer shared-service-token-123456"},
        json={},
    )
    assert rejected_service.status_code == 401

    # 2. Expired JWT is rejected
    user = User(
        full_name="MCP JWT User",
        email="mcp_jwt_p121@buildwise-synthetic.example",
        password_hash=hash_password("StrongPassword123!"),
        role="requester",
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    settings = get_settings()
    expired_token, _ = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        settings=settings,
        expires_delta=timedelta(seconds=-10),
    )
    rejected_expired = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {expired_token}"},
        json={},
    )
    assert rejected_expired.status_code == 401

    # 3. Shared service token cannot silently bypass user-level authorization in toolset
    toolset = BuildWiseMCPToolset(
        session_factory=lambda: SimpleNamespace(close=lambda: None)  # type: ignore[arg-type,return-value]
    )
    token_ctx = current_mcp_principal.set(
        MCPPrincipal(user_id=None, role="service", is_service_token=True)
    )
    try:
        with pytest.raises(MCPToolError, match="Shared service tokens cannot bypass"):
            toolset.compare_vendor_quotes(CompareVendorQuotesInput(procurement_request_id=1))
        with pytest.raises(MCPToolError, match="Shared service tokens cannot run"):
            toolset.analyze_procurement_request(
                ProcurementAnalyzeRequest(
                    natural_language_request="Procure 100 bags cement"
                )
            )
    finally:
        current_mcp_principal.reset(token_ctx)


def test_supabase_database_url_and_ssl_validation() -> None:
    s = _valid_prod_settings(
        database_url_override="postgres://postgres.ref:Str0ngPass!@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=require",
        postgres_password="",
    )
    assert s.database_url.startswith("postgresql+psycopg://")
    validate_production_settings(s)

    no_ssl = _valid_prod_settings(
        database_url_override="postgresql://postgres.ref:Str0ngPass!@aws-0-ap-south-1.pooler.supabase.com:5432/postgres",
        postgres_password="",
        db_ssl_mode=None,
    )
    with pytest.raises(ValueError, match="Supabase connections require SSL"):
        validate_production_settings(no_ssl)


def test_cloudflare_embeddings_and_qdrant_cloud_config(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.policy_rag import embeddings, qdrant_store

    # Production validation rejects cloudflare without credentials
    bad_cf = _valid_prod_settings(embedding_provider="cloudflare")
    with pytest.raises(ValueError, match="CLOUDFLARE_ACCOUNT_ID"):
        validate_production_settings(bad_cf)

    good_cf = _valid_prod_settings(
        embedding_provider="cloudflare",
        cloudflare_account_id="cf-acct-123",
        cloudflare_api_token="cf-token-xyz",
    )
    validate_production_settings(good_cf)

    # Test Cloudflare embedding call returns normalized 384-dim vectors without torch
    class FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"result": {"data": [[3.0, 4.0] + [0.0] * 382]}}

    monkeypatch.setattr(embeddings, "get_settings", lambda: good_cf)
    monkeypatch.setattr(embeddings.httpx, "post", lambda *a, **kw: FakeResp())
    vecs = embeddings.embed_texts(["cement procurement policy"])
    assert len(vecs) == 1
    assert len(vecs[0]) == 384
    assert abs(vecs[0][0] - 0.6) < 1e-6
    assert abs(vecs[0][1] - 0.8) < 1e-6

    # Qdrant Cloud URL + API key selection
    cloud_settings = _valid_prod_settings(
        qdrant_url="https://example-cluster.aws.cloud.qdrant.io:6333",
        qdrant_api_key="qdrant-test-key",
    )
    monkeypatch.setattr(qdrant_store, "get_settings", lambda: cloud_settings)
    captured: dict[str, object] = {}

    def fake_qdrant_client(**kwargs: object):
        captured.update(kwargs)
        return SimpleNamespace(**kwargs)

    monkeypatch.setattr(qdrant_store, "QdrantClient", fake_qdrant_client)
    qdrant_store.get_qdrant_client(timeout=5.0)
    assert captured["url"] == "https://example-cluster.aws.cloud.qdrant.io:6333"
    assert captured["api_key"] == "qdrant-test-key"


def test_ephemeral_uploads_disabled_returns_503_and_health_reports_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api import quotation_documents
    from app.auth.rbac import require_permission

    ephemeral_disabled_settings = Settings(
        app_env="production",
        debug=False,
        sql_echo=False,
        postgres_password="Str0ng_Prod_DB_Password_987!",
        auth_jwt_secret="a-very-strong-random-32plus-char-jwt-signing-secret-key",
        policy_ingest_api_key="strong-prod-ingest-api-key-1234",
        auth_cookie_secure=True,
        cors_origins=["https://buildwise.pages.dev"],
        trusted_hosts=["testserver", "buildwise.onrender.com"],
        storage_backend="local",
        allow_ephemeral_uploads=False,
        allow_public_registration=False,
    )
    monkeypatch.setattr(quotation_documents, "get_settings", lambda: ephemeral_disabled_settings)
    with pytest.raises(Exception) as exc_info:
        quotation_documents._ensure_persistent_upload_storage_enabled()
    assert getattr(exc_info.value, "status_code", None) == 503

    import app.main as main_mod

    monkeypatch.setattr(main_mod, "get_settings", lambda: ephemeral_disabled_settings)
    assert main_mod._check_storage_ready() == "disabled_ephemeral"
