"""Tests for Phase 6 Procurement Policy RAG with Qdrant and local embeddings."""

from datetime import date
from pathlib import Path
import shutil
from typing import Generator
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.main import app
from app.models import PolicyChunk, ProcurementPolicy, User
from app.schemas.policy_rag import PolicySearchRequest
from app.services.policy_rag.context_assembly import assemble_policy_context
from app.services.policy_rag.embeddings import embed_query
from app.services.policy_rag.ingestion import ingest_policies
from app.services.policy_rag.qdrant_store import (
    check_qdrant_health,
    ensure_policy_collection,
    get_qdrant_client,
)
from app.services.policy_rag.retrieval import retrieve_policies


@pytest.fixture()
def isolated_qdrant_collection() -> Generator[str, None, None]:
    """Use a dedicated test collection in Qdrant and clean it up after the test."""
    settings = get_settings()
    collection_name = f"{settings.qdrant_test_collection}_{uuid.uuid4().hex[:8]}"
    client = get_qdrant_client()
    try:
        yield collection_name
    finally:
        if client.collection_exists(collection_name=collection_name):
            client.delete_collection(collection_name=collection_name)


@pytest.fixture()
def policy_api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to isolated db_session."""
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_qdrant_connection_and_idempotent_collection(
    isolated_qdrant_collection: str,
) -> None:
    """Qdrant connects cleanly and collection creation is idempotent (384-dim)."""
    client = get_qdrant_client()
    ensure_policy_collection(client, isolated_qdrant_collection, vector_size=384)
    # Second call must not fail or recreate
    ensure_policy_collection(client, isolated_qdrant_collection, vector_size=384)

    connected, exists, points = check_qdrant_health(client, isolated_qdrant_collection)
    assert connected is True
    assert exists is True
    assert points == 0


def test_embedding_dimension_is_384() -> None:
    """Local BAAI/bge-small-en-v1.5 model produces 384-dimensional vectors."""
    vec = embed_query("How many vendor quotations are required?")
    assert len(vec) == 384


def test_idempotent_ingestion_and_duplicate_prevention(
    db_session: Session, isolated_qdrant_collection: str
) -> None:
    """Repeated ingestion upserts without duplicating PostgreSQL or Qdrant chunks."""
    db_session.add(
        User(
            email="rag.owner@buildwise-synthetic.local",
            full_name="RAG Owner",
            role="finance_approver",
        )
    )
    db_session.flush()

    client = get_qdrant_client()
    res1 = ingest_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
    )
    res2 = ingest_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
    )

    assert res1.policies_processed == 10
    assert res1.chunks_upserted == res2.chunks_upserted

    pg_policy_count = db_session.scalar(select(func.count(ProcurementPolicy.id))) or 0
    pg_chunk_count = db_session.scalar(select(func.count(PolicyChunk.id))) or 0
    assert pg_policy_count == 10
    assert pg_chunk_count == res1.chunks_upserted

    _, _, qdrant_points = check_qdrant_health(client, isolated_qdrant_collection)
    assert qdrant_points == res1.chunks_upserted

    sample_chunk = db_session.scalar(select(PolicyChunk))
    assert sample_chunk is not None
    assert "qdrant_point_id" in sample_chunk.metadata_json


def test_semantic_retrieval_authoritative_pg_filtering_and_historical_mode(
    db_session: Session, isolated_qdrant_collection: str
) -> None:
    """Verify current vs historical filtering against authoritative PostgreSQL."""
    db_session.add(
        User(
            email="rag.filter@buildwise-synthetic.local",
            full_name="Filter Tester",
            role="finance_approver",
        )
    )
    db_session.flush()

    client = get_qdrant_client()
    ingest_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
    )

    # Current-mode retrieval should find POL-001 for competitive bidding
    curr_resp = retrieve_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
        request=PolicySearchRequest(
            query="How many independent quotations are required above 1 lakh INR?",
            top_k=3,
            mode="current",
        ),
        as_of_date=date(2026, 6, 15),
    )
    assert curr_resp.has_relevant_evidence is True
    assert any(r.policy_code == "POL-001" for r in curr_resp.results)
    assert "[CURRENT AUTHORITATIVE POLICY EVIDENCE]" in curr_resp.assembled_context

    # Mark POL-001 inactive in PostgreSQL WITHOUT touching Qdrant payload
    pol1 = db_session.scalar(
        select(ProcurementPolicy).where(ProcurementPolicy.policy_code == "POL-001")
    )
    assert pol1 is not None
    pol1.is_active = False
    pol1.effective_to = date(2026, 5, 1)
    db_session.flush()

    # Current mode must exclude POL-001 because PostgreSQL is authoritative
    after_expire = retrieve_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
        request=PolicySearchRequest(
            query="How many independent quotations are required above 1 lakh INR?",
            top_k=5,
            mode="current",
        ),
        as_of_date=date(2026, 6, 15),
    )
    assert all(r.policy_code != "POL-001" for r in after_expire.results)

    # Historical mode must still be able to retrieve POL-001
    hist_resp = retrieve_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
        request=PolicySearchRequest(
            query="How many independent quotations are required above 1 lakh INR?",
            top_k=5,
            mode="historical",
        ),
        as_of_date=date(2026, 6, 15),
    )
    assert any(r.policy_code == "POL-001" for r in hist_resp.results)
    assert "[HISTORICAL / VERSIONED POLICY EVIDENCE" in hist_resp.assembled_context


def test_no_relevant_evidence_and_context_assembly(
    db_session: Session, isolated_qdrant_collection: str
) -> None:
    """Out-of-domain queries return explicit no-relevant-policy result."""
    db_session.add(
        User(
            email="rag.nodata@buildwise-synthetic.local",
            full_name="No Data Tester",
            role="finance_approver",
        )
    )
    db_session.flush()

    client = get_qdrant_client()
    ingest_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
    )

    resp = retrieve_policies(
        session=db_session,
        qdrant_client=client,
        collection_name=isolated_qdrant_collection,
        request=PolicySearchRequest(
            query="What is the corporate maternity leave and HR travel reimbursement policy?",
            top_k=3,
            mode="current",
        ),
        as_of_date=date(2026, 6, 15),
    )
    assert resp.has_relevant_evidence is False
    assert resp.results == []
    assert "NO RELEVANT POLICY EVIDENCE FOUND" in resp.assembled_context
    assert "NO RELEVANT POLICY EVIDENCE FOUND" in assemble_policy_context([])


def test_policies_api_endpoints_and_ingest_protection(
    policy_api_client: TestClient,
) -> None:
    """Health endpoint works and /ingest rejects missing/invalid X-Ingest-Key."""
    health = policy_api_client.get("/api/v1/policies/health")
    assert health.status_code == 200
    assert health.json()["qdrant_connected"] is True

    forbidden = policy_api_client.post("/api/v1/policies/ingest", json={})
    assert forbidden.status_code == 403
