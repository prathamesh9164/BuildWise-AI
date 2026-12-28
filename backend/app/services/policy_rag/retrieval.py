"""Semantic procurement policy retrieval verified against authoritative PostgreSQL."""

from datetime import date

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.knowledge import ProcurementPolicy
from app.schemas.policy_rag import (
    PolicySearchRequest,
    PolicySearchResponse,
    RetrievedPolicyChunk,
)
from app.services.policy_rag.context_assembly import assemble_policy_context
from app.services.policy_rag.embeddings import embed_query


def retrieve_policies(
    session: Session,
    qdrant_client: QdrantClient,
    request: PolicySearchRequest,
    collection_name: str | None = None,
    as_of_date: date | None = None,
) -> PolicySearchResponse:
    """Embed query, search Qdrant, and verify policy status/dates in PostgreSQL."""
    settings = get_settings()
    target_collection = collection_name or settings.resolved_qdrant_collection()
    target_date = as_of_date or date.today()
    min_score = (
        request.min_score
        if request.min_score is not None
        else settings.policy_min_score_threshold
    )

    if not qdrant_client.collection_exists(collection_name=target_collection):
        return PolicySearchResponse(
            query=request.query,
            mode=request.mode,
            has_relevant_evidence=False,
            results=[],
            assembled_context=assemble_policy_context([], mode=request.mode),
            message=f"Policy vector collection '{target_collection}' does not exist yet.",
        )

    query_text = (
        f"{request.query}\nContext: {request.procurement_context}"
        if request.procurement_context
        else request.query
    )
    query_vector = embed_query(query_text)

    qdrant_filter = None
    if request.mode == "current":
        qdrant_filter = Filter(
            must=[FieldCondition(key="is_active", match=MatchValue(value=True))]
        )

    # Fetch extra candidates so post-filtering against authoritative PostgreSQL still yields top_k
    candidate_limit = max(request.top_k * 3, 15)
    search_resp = qdrant_client.query_points(
        collection_name=target_collection,
        query=query_vector,
        query_filter=qdrant_filter,
        limit=candidate_limit,
        with_payload=True,
    )

    # Load authoritative policy metadata from PostgreSQL
    pg_policies = {
        (p.policy_code, p.version): p
        for p in session.scalars(select(ProcurementPolicy)).all()
    }

    verified_chunks: list[RetrievedPolicyChunk] = []
    seen_keys: set[tuple[str, int, int]] = set()

    for point in search_resp.points:
        score = float(point.score)
        if score < min_score:
            continue

        payload = point.payload or {}
        p_code = str(payload.get("policy_code", ""))
        p_ver = int(payload.get("version", 0))
        chunk_idx = int(payload.get("chunk_index", 0))

        db_policy = pg_policies.get((p_code, p_ver))
        if db_policy is None:
            # Never return vector hits that do not exist in authoritative PostgreSQL
            continue

        if request.mode == "current":
            if not db_policy.is_active:
                continue
            if db_policy.effective_from > target_date:
                continue
            if db_policy.effective_to is not None and db_policy.effective_to < target_date:
                continue

        dedup_key = (p_code, p_ver, chunk_idx)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        verified_chunks.append(
            RetrievedPolicyChunk(
                policy_code=db_policy.policy_code,
                policy_title=db_policy.title,
                version=db_policy.version,
                section_heading=payload.get("section_heading"),
                chunk_index=chunk_idx,
                chunk_text=str(payload.get("chunk_text", "")),
                relevance_score=round(score, 4),
                effective_from=db_policy.effective_from,
                effective_to=db_policy.effective_to,
                is_active=db_policy.is_active,
                source_reference=str(payload.get("source_reference", "")),
                qdrant_point_id=str(point.id),
            )
        )
        if len(verified_chunks) >= request.top_k:
            break

    has_evidence = len(verified_chunks) > 0
    assembled = assemble_policy_context(verified_chunks, mode=request.mode)
    msg = (
        f"Retrieved {len(verified_chunks)} verified policy chunk(s)."
        if has_evidence
        else "No sufficiently relevant policy evidence found for this query."
    )

    return PolicySearchResponse(
        query=request.query,
        mode=request.mode,
        has_relevant_evidence=has_evidence,
        results=verified_chunks,
        assembled_context=assembled,
        message=msg,
    )
