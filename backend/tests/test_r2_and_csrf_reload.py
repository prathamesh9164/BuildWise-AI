"""Phase 14C tests: Supabase Storage lifecycle, outage handling, and CSRF reload."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy.orm import Session

from app.api import quotation_documents as qd_api
from app.auth.security import hash_password
from app.core.config import Settings, validate_production_settings
from app.database.session import get_db
from app.main import app
from app.models.auth import StagedQuotationDocument
from app.models.users import User
from app.services.quotation_ingestion.storage import (
    SupabaseDocumentStorage,
    get_document_storage,
)


class FakeSupabaseHttpClient:
    """In-memory HTTP mock for Supabase Storage REST API."""

    def __init__(self, *, fail_uploads: bool = False) -> None:
        self.objects: dict[str, bytes] = {}
        self.fail_uploads = fail_uploads

    def request(self, method: str, url: str, **kwargs: object) -> httpx.Response:
        req = httpx.Request(method, url)
        if "/storage/v1/object/sign/" in url and method == "POST":
            path = url.split("/storage/v1/object/sign/", 1)[1]
            return httpx.Response(
                200,
                request=req,
                json={"signedURL": f"/object/sign/{path}?token=signed-demo-token"},
            )

        path = url.split("/storage/v1/object/", 1)[1]
        if method == "POST":
            if self.fail_uploads:
                return httpx.Response(503, request=req, json={"error": "Storage unavailable"})
            content = kwargs.get("content", b"")
            assert isinstance(content, (bytes, bytearray))
            self.objects[path] = bytes(content)
            return httpx.Response(200, request=req, json={"Key": path})
        if method == "GET":
            if path not in self.objects:
                return httpx.Response(404, request=req, json={"error": "Not found"})
            return httpx.Response(200, request=req, content=self.objects[path])
        if method == "HEAD":
            status_code = 200 if path in self.objects else 404
            return httpx.Response(status_code, request=req)
        if method == "DELETE":
            if path not in self.objects:
                return httpx.Response(404, request=req, json={"error": "Not found"})
            self.objects.pop(path, None)
            return httpx.Response(200, request=req, json={"message": "Deleted"})
        return httpx.Response(405, request=req)


def _supabase_settings() -> Settings:
    return Settings(
        app_env="production",
        debug=False,
        sql_echo=False,
        postgres_password="Str0ng_Prod_DB_Password_987!",
        auth_jwt_secret="a-very-strong-random-32plus-char-jwt-signing-secret-key",
        policy_ingest_api_key="strong-prod-ingest-api-key-1234",
        auth_cookie_secure=True,
        auth_cookie_samesite="none",
        cors_origins=["https://buildwise-ai.pages.dev"],
        trusted_hosts=["testserver", "buildwise-api.onrender.com"],
        storage_backend="supabase",
        supabase_url="https://demo-project.supabase.co",
        supabase_secret_key="sb_secret_synthetic_key_for_unit_tests",
        supabase_storage_bucket="buildwise-ai-quotations",
        allow_public_registration=False,
    )


def _create_user(db: Session, email: str, role: str) -> User:
    u = User(
        full_name=f"{role} user",
        email=email,
        password_hash=hash_password("StrongPass123!"),
        role=role,
        is_active=True,
    )
    db.add(u)
    db.flush()
    return u


def test_supabase_storage_config_validation_and_adapter() -> None:
    cfg = _supabase_settings()
    validate_production_settings(cfg)
    storage = get_document_storage(cfg)
    assert isinstance(storage, SupabaseDocumentStorage)
    assert storage.bucket == "buildwise-ai-quotations"
    assert storage.supabase_url == "https://demo-project.supabase.co"

    bad = _supabase_settings()
    bad.supabase_url = "http://insecure.supabase.co"
    with pytest.raises(ValueError, match="SUPABASE_URL"):
        validate_production_settings(bad)

    bad_key = _supabase_settings()
    bad_key.supabase_secret_key = "change_me_key"
    with pytest.raises(ValueError, match="SUPABASE_SECRET_KEY"):
        validate_production_settings(bad_key)


def test_supabase_storage_headers_for_sb_secret_vs_legacy_jwt() -> None:
    captured_headers: list[dict[str, str]] = []

    class HeaderCaptureClient:
        def request(self, method: str, url: str, **kwargs: object) -> httpx.Response:
            captured_headers.append(dict(kwargs.get("headers", {})))  # type: ignore[arg-type]
            return httpx.Response(200, request=httpx.Request(method, url), json={"Key": "ok"})

    # New sb_secret_... key: must send apikey header and MUST NOT send Authorization: Bearer
    new_storage = SupabaseDocumentStorage(
        supabase_url="https://demo-project.supabase.co",
        service_role_key="sb_secret_demo_opaque_key_12345",
        http_client=HeaderCaptureClient(),
    )
    new_storage.save_upload("doc.pdf", b"%PDF-1.4")
    assert captured_headers[-1]["apikey"] == "sb_secret_demo_opaque_key_12345"
    assert "Authorization" not in captured_headers[-1]

    # Legacy JWT service_role key: retains Authorization: Bearer + apikey
    legacy_storage = SupabaseDocumentStorage(
        supabase_url="https://demo-project.supabase.co",
        service_role_key="eyJhbGciOiJIUzI1NiJ9.legacy.jwt",
        http_client=HeaderCaptureClient(),
    )
    legacy_storage.save_upload("doc.pdf", b"%PDF-1.4")
    assert captured_headers[-1]["apikey"] == "eyJhbGciOiJIUzI1NiJ9.legacy.jwt"
    assert captured_headers[-1]["Authorization"] == "Bearer eyJhbGciOiJIUzI1NiJ9.legacy.jwt"


def test_supabase_storage_upload_extract_download_delete_and_isolation(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = _create_user(db_session, "supa_owner@buildwise-synthetic.example", "requester")
    other = _create_user(db_session, "supa_other@buildwise-synthetic.example", "requester")

    fake_http = FakeSupabaseHttpClient()
    supa_storage = SupabaseDocumentStorage(
        supabase_url="https://demo-project.supabase.co",
        service_role_key="eyJ_synthetic_service_role_key_for_unit_tests",
        bucket="buildwise-ai-quotations",
        prefix="quotations",
        http_client=fake_http,
    )
    monkeypatch.setattr(qd_api, "get_document_storage", lambda *_a, **_kw: supa_storage)
    monkeypatch.setattr(qd_api, "get_settings", _supabase_settings)

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            sample_pdf = Path("data/sample_quotations/sample_1_standard.pdf").read_bytes()

            # 1. Unauthorized upload rejected
            unauth = client.post(
                "/api/v1/quotation-documents/upload",
                files={"file": ("quote.pdf", sample_pdf, "application/pdf")},
            )
            assert unauth.status_code == 401

            login1 = client.post(
                "/api/v1/auth/login",
                json={"email": owner.email, "password": "StrongPass123!"},
            )
            assert login1.status_code == 200
            owner_headers = {"Authorization": f"Bearer {login1.json()['access_token']}"}

            # 2. Invalid file type rejected
            bad_ext = client.post(
                "/api/v1/quotation-documents/upload",
                headers=owner_headers,
                files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
            )
            assert bad_ext.status_code == 415

            # 3. Oversized file rejected
            oversized = client.post(
                "/api/v1/quotation-documents/upload",
                headers=owner_headers,
                files={
                    "file": (
                        "big.pdf",
                        b"%PDF-" + b"0" * (10 * 1024 * 1024 + 10),
                        "application/pdf",
                    )
                },
            )
            assert oversized.status_code == 413

            # 4. Successful Supabase Storage upload + duplicate filename unique keys
            up1 = client.post(
                "/api/v1/quotation-documents/upload",
                headers=owner_headers,
                files={"file": ("quote.pdf", sample_pdf, "application/pdf")},
            )
            up2 = client.post(
                "/api/v1/quotation-documents/upload",
                headers=owner_headers,
                files={"file": ("quote.pdf", sample_pdf, "application/pdf")},
            )
            assert up1.status_code == 201
            assert up2.status_code == 201
            doc1 = up1.json()["document_id"]
            doc2 = up2.json()["document_id"]
            assert doc1 != doc2

            bin_key1 = f"buildwise-ai-quotations/quotations/uploads/{doc1}.pdf"
            stg_key1 = f"buildwise-ai-quotations/quotations/staging/{doc1}.json"
            assert bin_key1 in fake_http.objects
            assert stg_key1 in fake_http.objects

            # 5. Successful extraction + staging JSON persistence + list
            ext = client.post(
                f"/api/v1/quotation-documents/{doc1}/extract",
                headers=owner_headers,
            )
            assert ext.status_code == 200
            assert ext.json()["document_id"] == doc1
            lst = client.get("/api/v1/quotation-documents", headers=owner_headers)
            assert lst.status_code == 200
            assert any(item["document_id"] == doc1 for item in lst.json())
            persisted_json = json.loads(fake_http.objects[stg_key1].decode("utf-8"))
            assert persisted_json["status"] in {"needs_review", "validated"}

            # 6. Authorized download & signed URL helper
            dl = client.get(
                f"/api/v1/quotation-documents/{doc1}/download",
                headers=owner_headers,
            )
            assert dl.status_code == 200
            assert dl.content == sample_pdf
            assert "attachment" in dl.headers.get("content-disposition", "")
            signed = supa_storage.generate_presigned_download_url(f"{doc1}.pdf", expires_in=120)
            assert signed and "token=signed-demo-token" in signed

            # 7. Cross-user access rejection
            login2 = client.post(
                "/api/v1/auth/login",
                json={"email": other.email, "password": "StrongPass123!"},
            )
            other_headers = {"Authorization": f"Bearer {login2.json()['access_token']}"}
            assert (
                client.get(
                    f"/api/v1/quotation-documents/{doc1}", headers=other_headers
                ).status_code
                == 403
            )
            assert (
                client.get(
                    f"/api/v1/quotation-documents/{doc1}/download", headers=other_headers
                ).status_code
                == 403
            )
            assert (
                client.delete(
                    f"/api/v1/quotation-documents/{doc1}", headers=other_headers
                ).status_code
                == 403
            )

            # 8. Owner delete cleans Supabase Storage objects + DB row
            deleted = client.delete(
                f"/api/v1/quotation-documents/{doc1}",
                headers=owner_headers,
            )
            assert deleted.status_code == 200
            assert bin_key1 not in fake_http.objects
            assert stg_key1 not in fake_http.objects
            assert db_session.query(StagedQuotationDocument).filter_by(document_id=doc1).first() is None

            # 9. Outage handling returns 503 without silent local fallback
            fake_http.fail_uploads = True
            failed_up = client.post(
                "/api/v1/quotation-documents/upload",
                headers=owner_headers,
                files={"file": ("quote.pdf", sample_pdf, "application/pdf")},
            )
            assert failed_up.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_cross_origin_csrf_bootstrap_reload_and_origin_enforcement(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _create_user(db_session, "csrf_reload@buildwise-synthetic.example", "requester")

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    prod_cfg = _supabase_settings()
    prod_cfg.auth_cookie_secure = False  # allow TestClient http cookie roundtrip
    from app.api import auth as auth_api

    monkeypatch.setattr(auth_api, "get_settings", lambda: prod_cfg)
    try:
        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={"email": user.email, "password": "StrongPass123!"},
            )
            assert login.status_code == 200

            bad_origin = client.get(
                "/api/v1/auth/csrf",
                headers={"Origin": "https://evil-attacker.example"},
            )
            assert bad_origin.status_code == 403

            bad_refresh = client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": "https://evil-attacker.example",
                    "X-CSRF-Token": login.json()["csrf_token"],
                },
            )
            assert bad_refresh.status_code == 403

            invalid_csrf = client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": "https://buildwise-ai.pages.dev",
                    "X-CSRF-Token": "tampered-token",
                },
            )
            assert invalid_csrf.status_code == 403

            csrf_boot = client.get(
                "/api/v1/auth/csrf",
                headers={"Origin": "https://buildwise-ai.pages.dev"},
            )
            assert csrf_boot.status_code == 200
            boot_token = csrf_boot.json()["csrf_token"]
            refreshed = client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": "https://buildwise-ai.pages.dev",
                    "X-CSRF-Token": boot_token,
                },
            )
            assert refreshed.status_code == 200
            assert refreshed.json()["access_token"]
    finally:
        app.dependency_overrides.clear()
