"""Mocked unit & integration tests for Phase 15A Jina AI embeddings."""

import math
from typing import Generator
import uuid

import httpx
import pytest
from qdrant_client.models import Distance
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings, validate_production_settings
from app.models import User
from app.schemas.policy_rag import PolicySearchRequest
from app.services.policy_rag import embeddings, ingestion, qdrant_store, retrieval


def _jina_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "app_env": "production",
        "debug": False,
        "sql_echo": False,
        "embedding_provider": "jina",
        "jina_api_key": "jina_test_secret_key_12345",
        "jina_embedding_model": "jina-embeddings-v5-text-small",
        "jina_embedding_dimensions": 512,
        "jina_qdrant_collection": "procurement_policies_jina",
        "jina_max_retries": 2,
        "auth_jwt_secret": "a-very-long-random-production-jwt-secret-key-64chars",
        "policy_ingest_api_key": "a-very-long-random-ingest-secret-key",
        "auth_cookie_secure": True,
        "auth_cookie_samesite": "none",
        "cors_origins": ["https://buildwise.pages.dev"],
        "trusted_hosts": ["buildwise-api.onrender.com"],
        "storage_backend": "supabase",
        "supabase_url": "https://example.supabase.co",
        "supabase_secret_key": "sb_secret_test_key_value",
        "supabase_storage_bucket": "buildwise-ai-quotations",
        "allow_public_registration": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


class _FakeResponse:
    def __init__(
        self,
        status_code: int,
        json_data: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._json = json_data or {}
        self.headers = headers or {}

    def json(self) -> dict[str, object]:
        return self._json


@pytest.fixture()
def isolated_jina_collection() -> Generator[str, None, None]:
    settings = get_settings()
    collection_name = f"{settings.qdrant_test_collection}_jina_{uuid.uuid4().hex[:8]}"
    client = qdrant_store.get_qdrant_client()
    try:
        yield collection_name
    finally:
        if client.collection_exists(collection_name=collection_name):
            client.delete_collection(collection_name=collection_name)


def test_jina_query_and_passage_embeddings_dimensions_and_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify retrieval.query, retrieval.passage, Bearer auth, and 512-dim L2 normalization."""
    cfg = _jina_settings()
    monkeypatch.setattr(embeddings, "get_settings", lambda: cfg)
    captured_calls: list[dict[str, object]] = []

    def fake_post(url: str, **kwargs: object) -> _FakeResponse:
        captured_calls.append({"url": url, **kwargs})
        body = kwargs["json"]
        assert isinstance(body, dict)
        texts = body["input"]
        assert isinstance(texts, list)
        # Return out-of-order indices to verify index sorting and L2 normalization
        data = [
            {
                "index": idx,
                "embedding": [3.0, 4.0] + [0.0] * 510,
            }
            for idx in reversed(range(len(texts)))
        ]
        return _FakeResponse(200, {"data": data})

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)

    passages = embeddings.embed_texts(["Passage one", "Passage two"])
    assert len(passages) == 2
    assert len(passages[0]) == 512
    norm = math.sqrt(sum(v * v for v in passages[0]))
    assert abs(norm - 1.0) < 1e-6
    assert abs(passages[0][0] - 0.6) < 1e-6
    assert abs(passages[0][1] - 0.8) < 1e-6

    q_vec = embeddings.embed_query("cement quality standards")
    assert len(q_vec) == 512

    assert captured_calls[0]["url"] == "https://api.jina.ai/v1/embeddings"
    assert captured_calls[0]["headers"]["Authorization"] == "Bearer jina_test_secret_key_12345"  # type: ignore[index]
    assert captured_calls[0]["json"]["model"] == "jina-embeddings-v5-text-small"  # type: ignore[index]
    assert captured_calls[0]["json"]["task"] == "retrieval.passage"  # type: ignore[index]
    assert captured_calls[0]["json"]["dimensions"] == 512  # type: ignore[index]
    assert captured_calls[1]["json"]["task"] == "retrieval.query"  # type: ignore[index]

    # Empty inputs
    assert embeddings.embed_texts([]) == []
    with pytest.raises(ValueError, match="Query text cannot be empty"):
        embeddings.embed_query("   ")


def test_jina_missing_key_and_production_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing JINA_API_KEY fails both production validation and runtime calls."""
    bad_prod = _jina_settings(jina_api_key=None)
    with pytest.raises(ValueError, match="JINA_API_KEY"):
        validate_production_settings(bad_prod)

    validate_production_settings(_jina_settings())

    monkeypatch.setattr(embeddings, "get_settings", lambda: bad_prod)
    with pytest.raises(RuntimeError, match="JINA_API_KEY is required"):
        embeddings.embed_texts(["test"])


@pytest.mark.parametrize("status_code", [401, 403])
def test_jina_auth_failures_do_not_expose_key_or_retry(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    """HTTP 401/403 fail immediately without retrying or leaking JINA_API_KEY."""
    cfg = _jina_settings()
    monkeypatch.setattr(embeddings, "get_settings", lambda: cfg)
    calls = 0

    def fake_post(url: str, **kwargs: object) -> _FakeResponse:
        nonlocal calls
        calls += 1
        return _FakeResponse(status_code, {"detail": "unauthorized"})

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)
    with pytest.raises(RuntimeError, match=f"HTTP {status_code}") as exc_info:
        embeddings.embed_query("test policy")
    assert calls == 1
    assert "jina_test_secret_key_12345" not in str(exc_info.value)


def test_jina_rate_limit_retry_and_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP 429 retries with bounded backoff and succeeds or fails cleanly when exhausted."""
    cfg = _jina_settings(jina_max_retries=2)
    monkeypatch.setattr(embeddings, "get_settings", lambda: cfg)
    monkeypatch.setattr(embeddings.time, "sleep", lambda _secs: None)

    attempts = 0

    def succeed_on_third(url: str, **kwargs: object) -> _FakeResponse:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return _FakeResponse(429, headers={"Retry-After": "0.1"})
        return _FakeResponse(200, {"data": [{"index": 0, "embedding": [1.0] + [0.0] * 511}]})

    monkeypatch.setattr(embeddings.httpx, "post", succeed_on_third)
    vec = embeddings.embed_query("approval threshold")
    assert attempts == 3
    assert len(vec) == 512

    # Exhausted 429
    monkeypatch.setattr(
        embeddings.httpx,
        "post",
        lambda *a, **kw: _FakeResponse(429, headers={"Retry-After": "0.1"}),
    )
    with pytest.raises(RuntimeError, match="429"):
        embeddings.embed_query("approval threshold")


def test_jina_5xx_timeout_and_invalid_dimensions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP 5xx, timeouts, and wrong vector dimensions raise explicit RuntimeErrors."""
    cfg = _jina_settings(jina_max_retries=1)
    monkeypatch.setattr(embeddings, "get_settings", lambda: cfg)
    monkeypatch.setattr(embeddings.time, "sleep", lambda _secs: None)

    monkeypatch.setattr(
        embeddings.httpx,
        "post",
        lambda *a, **kw: _FakeResponse(503),
    )
    with pytest.raises(RuntimeError, match="HTTP 503"):
        embeddings.embed_query("delivery terms")

    def raise_timeout(*args: object, **kwargs: object) -> _FakeResponse:
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(embeddings.httpx, "post", raise_timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        embeddings.embed_query("delivery terms")

    monkeypatch.setattr(
        embeddings.httpx,
        "post",
        lambda *a, **kw: _FakeResponse(
            200, {"data": [{"index": 0, "embedding": [0.5] * 384}]}
        ),
    )
    with pytest.raises(RuntimeError, match="invalid embedding dimensions"):
        embeddings.embed_query("delivery terms")


def test_jina_qdrant_512_collection_and_idempotent_ingestion(
    db_session: Session,
    isolated_jina_collection: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Create 512-dim Qdrant collection, ingest 21 chunks idempotently, and retrieve without torch."""
    if db_session.scalar(select(User.id).limit(1)) is None:
        db_session.add(
            User(
                email=f"policy-jina-{uuid.uuid4().hex[:6]}@buildwise.local",
                full_name="Policy Jina Owner",
                role="finance_approver",
                is_active=True,
            )
        )
        db_session.commit()

    cfg = _jina_settings(jina_qdrant_collection=isolated_jina_collection)
    monkeypatch.setattr(embeddings, "get_settings", lambda: cfg)
    monkeypatch.setattr(ingestion, "get_settings", lambda: cfg)
    monkeypatch.setattr(retrieval, "get_settings", lambda: cfg)
    # Use deterministic mocked 512-dim Jina responses keyed by input text
    def fake_post(url: str, **kwargs: object) -> _FakeResponse:
        body = kwargs["json"]
        assert isinstance(body, dict)
        texts = body["input"]
        assert isinstance(texts, list)
        data = []
        for idx, text in enumerate(texts):
            vec = [0.0] * 512
            if "POL-006" in text or "approval" in text.lower() or "10 lakh" in text.lower():
                vec[0] = 1.0
            else:
                vec[1] = 1.0
            data.append({"index": idx, "embedding": vec})
        return _FakeResponse(200, {"data": data})

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)
    monkeypatch.setattr(
        embeddings,
        "get_embedding_model",
        lambda: pytest.fail("Local SentenceTransformer must not be called when EMBEDDING_PROVIDER=jina"),
    )

    client = qdrant_store.get_qdrant_client()
    first = ingestion.ingest_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_jina_collection,
    )
    assert first.policies_processed == 10
    assert first.chunks_upserted == 21
    assert first.vector_dimension == 512
    assert first.embedding_model == "jina-embeddings-v5-text-small"

    info = client.get_collection(collection_name=isolated_jina_collection)
    assert info.points_count == 21
    assert info.config.params.vectors.size == 512  # type: ignore[union-attr]
    assert info.config.params.vectors.distance == Distance.COSINE  # type: ignore[union-attr]
    assert "is_active" in (info.payload_schema or {})

    # Re-ingest idempotently -> point count remains 21
    second = ingestion.ingest_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_jina_collection,
    )
    assert second.chunks_upserted == 21
    assert client.get_collection(collection_name=isolated_jina_collection).points_count == 21

    # Dimension mismatch guard protects existing 384-dim BGE collection
    with pytest.raises(RuntimeError, match="vector size 512, expected 384"):
        qdrant_store.ensure_policy_collection(
            client, collection_name=isolated_jina_collection, vector_size=384
        )

    # Retrieval works against 512-dim Jina collection
    search_resp = retrieval.retrieve_policies(
        session=db_session,
        qdrant_client=client,
        request=PolicySearchRequest(query="Who can approve 10 lakh PO?", top_k=3),
        collection_name=isolated_jina_collection,
    )
    assert search_resp.has_relevant_evidence is True
    assert len(search_resp.results) >= 1
