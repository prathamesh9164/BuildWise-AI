"""FastAPI endpoints for procurement policy RAG ingestion, search, and health."""

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.rbac import require_permission
from app.core.config import get_settings
from app.database.session import get_db
from app.models.users import User
from app.schemas.policy_rag import (
    PolicyHealthResponse,
    PolicyIngestRequest,
    PolicyIngestResponse,
    PolicySearchRequest,
    PolicySearchResponse,
)
from app.services.policy_rag.ingestion import ingest_policies
from app.services.policy_rag.qdrant_store import check_qdrant_health, get_qdrant_client
from app.services.policy_rag.retrieval import retrieve_policies

router = APIRouter(prefix="/api/v1/policies", tags=["policies-rag"])


def _require_ingest_key(x_ingest_key: str | None = Header(default=None)) -> None:
    """Protect ingestion endpoint from accidental public access."""
    expected = get_settings().policy_ingest_api_key
    if not x_ingest_key or not hmac.compare_digest(x_ingest_key, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid X-Ingest-Key header is required for policy ingestion.",
        )


@router.post(
    "/ingest",
    response_model=PolicyIngestResponse,
    dependencies=[Depends(_require_ingest_key)],
)
def api_ingest_policies(
    payload: PolicyIngestRequest | None = None,
    db: Session = Depends(get_db),
) -> PolicyIngestResponse:
    """Ingest Markdown policy documents idempotently into PostgreSQL and Qdrant."""
    client = get_qdrant_client()
    req = payload or PolicyIngestRequest()
    return ingest_policies(
        session=db,
        qdrant_client=client,
        chunk_size_tokens=req.chunk_size_tokens,
        chunk_overlap_tokens=req.chunk_overlap_tokens,
    )


@router.post("/search", response_model=PolicySearchResponse)
def api_search_policies(
    payload: PolicySearchRequest,
    _user: User = Depends(require_permission("policies:read")),
    db: Session = Depends(get_db),
) -> PolicySearchResponse:
    """Semantically search procurement policies verified against PostgreSQL."""
    client = get_qdrant_client()
    return retrieve_policies(session=db, qdrant_client=client, request=payload)


@router.get("/health", response_model=PolicyHealthResponse)
def api_policies_health() -> PolicyHealthResponse:
    """Return Qdrant connectivity and policy collection status without credentials."""
    settings = get_settings()
    target_collection = settings.resolved_qdrant_collection()
    client = get_qdrant_client()
    connected, exists, points_count = check_qdrant_health(
        client, collection_name=target_collection
    )
    return PolicyHealthResponse(
        status="ok" if connected else "degraded",
        qdrant_connected=connected,
        collection_exists=exists,
        collection_name=target_collection,
        points_count=points_count,
    )
