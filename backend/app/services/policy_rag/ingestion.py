"""Idempotent policy Markdown ingestion into PostgreSQL and Qdrant."""

from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.knowledge import PolicyChunk, ProcurementPolicy
from app.models.users import User
from app.schemas.policy_rag import PolicyIngestResponse
from app.services.policy_rag.chunker import (
    ParsedPolicyDocument,
    PolicyTextChunk,
    chunk_policy_document,
    parse_policy_markdown,
)
from app.services.policy_rag.embeddings import embed_texts
from app.services.policy_rag.qdrant_store import ensure_policy_collection, stable_point_id

DEFAULT_POLICIES_DIR = Path(__file__).resolve().parents[4] / "data" / "policies"


def _resolve_policy_owner_id(session: Session) -> int:
    """Resolve an existing user ID to own ingested policies."""
    owner_id = session.scalar(
        select(User.id).where(User.role == "finance_approver").order_by(User.id.asc())
    )
    if owner_id is None:
        owner_id = session.scalar(select(User.id).order_by(User.id.asc()))
    if owner_id is None:
        raise RuntimeError(
            "Cannot ingest policies into PostgreSQL: no users exist in users table."
        )
    return owner_id


def _upsert_policy_and_chunks_pg(
    session: Session,
    doc: ParsedPolicyDocument,
    chunks: list[PolicyTextChunk],
    owner_id: int,
) -> None:
    """Idempotently upsert ProcurementPolicy and PolicyChunk rows in PostgreSQL."""
    existing_policy = session.scalar(
        select(ProcurementPolicy).where(ProcurementPolicy.policy_code == doc.policy_code)
    )
    if existing_policy is None:
        policy_row = ProcurementPolicy(
            policy_code=doc.policy_code,
            title=doc.title,
            category=doc.category,
            version=doc.version,
            is_active=doc.is_active,
            effective_from=doc.effective_from,
            effective_to=doc.effective_to,
            content=doc.content,
            owner_id=owner_id,
        )
        session.add(policy_row)
        session.flush()
    else:
        existing_policy.title = doc.title
        existing_policy.category = doc.category
        existing_policy.version = doc.version
        existing_policy.is_active = doc.is_active
        existing_policy.effective_from = doc.effective_from
        existing_policy.effective_to = doc.effective_to
        existing_policy.content = doc.content
        policy_row = existing_policy
        session.flush()

    existing_chunks = {
        c.chunk_index: c
        for c in session.scalars(
            select(PolicyChunk).where(PolicyChunk.policy_id == policy_row.id)
        ).all()
    }

    for chunk in chunks:
        point_id = stable_point_id(chunk.policy_code, chunk.version, chunk.chunk_index)
        meta = {
            "source_file": chunk.source_reference,
            "qdrant_point_id": point_id,
            "policy_code": chunk.policy_code,
            "version": chunk.version,
        }
        if chunk.chunk_index in existing_chunks:
            row = existing_chunks[chunk.chunk_index]
            row.section_heading = chunk.section_heading
            row.chunk_text = chunk.chunk_text
            row.token_count = chunk.token_count
            row.metadata_json = meta
        else:
            session.add(
                PolicyChunk(
                    policy_id=policy_row.id,
                    chunk_index=chunk.chunk_index,
                    section_heading=chunk.section_heading,
                    chunk_text=chunk.chunk_text,
                    token_count=chunk.token_count,
                    metadata_json=meta,
                )
            )
    session.flush()


def ingest_policies(
    session: Session,
    qdrant_client: QdrantClient,
    collection_name: str | None = None,
    policies_dir: Path | None = None,
    chunk_size_tokens: int | None = None,
    chunk_overlap_tokens: int | None = None,
) -> PolicyIngestResponse:
    """Ingest policy Markdown files idempotently into PostgreSQL and Qdrant."""
    settings = get_settings()
    target_collection = collection_name or settings.resolved_qdrant_collection()
    target_dir = policies_dir or DEFAULT_POLICIES_DIR
    c_size = chunk_size_tokens or settings.policy_chunk_size_tokens
    c_overlap = (
        chunk_overlap_tokens
        if chunk_overlap_tokens is not None
        else settings.policy_chunk_overlap_tokens
    )

    files = sorted(target_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No policy Markdown files found in {target_dir}")

    vector_dim = settings.resolved_embedding_dimension()
    ensure_policy_collection(
        qdrant_client,
        collection_name=target_collection,
        vector_size=vector_dim,
    )

    owner_id = _resolve_policy_owner_id(session)
    all_chunks: list[PolicyTextChunk] = []

    for path in files:
        doc = parse_policy_markdown(path)
        doc_chunks = chunk_policy_document(
            doc, chunk_size_tokens=c_size, chunk_overlap_tokens=c_overlap
        )
        _upsert_policy_and_chunks_pg(session, doc, doc_chunks, owner_id)
        all_chunks.extend(doc_chunks)

    session.commit()

    # Embed with section context prefix for stronger semantic retrieval
    texts_to_embed = [
        f"{c.policy_title} | {c.section_heading}\n{c.chunk_text}" for c in all_chunks
    ]
    vectors = embed_texts(texts_to_embed, task="retrieval.passage")

    points: list[PointStruct] = []
    for chunk, vector in zip(all_chunks, vectors, strict=True):
        point_id = stable_point_id(chunk.policy_code, chunk.version, chunk.chunk_index)
        points.append(
            PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "policy_code": chunk.policy_code,
                    "policy_title": chunk.policy_title,
                    "category": chunk.category,
                    "version": chunk.version,
                    "section_heading": chunk.section_heading,
                    "effective_from": chunk.effective_from.isoformat(),
                    "effective_to": (
                        chunk.effective_to.isoformat() if chunk.effective_to else None
                    ),
                    "is_active": chunk.is_active,
                    "chunk_index": chunk.chunk_index,
                    "source_reference": chunk.source_reference,
                    "chunk_text": chunk.chunk_text,
                },
            )
        )

    if points:
        qdrant_client.upsert(collection_name=target_collection, points=points)

    return PolicyIngestResponse(
        policies_processed=len(files),
        chunks_upserted=len(points),
        collection_name=target_collection,
        embedding_model=settings.resolved_embedding_model_name(),
        vector_dimension=vector_dim,
    )
