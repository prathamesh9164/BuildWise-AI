"""Pydantic schemas for Policy RAG ingestion, retrieval, context assembly, and health."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class PolicyIngestRequest(BaseModel):
    """Optional overrides for policy Markdown ingestion."""

    chunk_size_tokens: int | None = Field(default=None, ge=50, le=2000)
    chunk_overlap_tokens: int | None = Field(default=None, ge=0, le=500)


class PolicyIngestResponse(BaseModel):
    """Summary returned after idempotent policy ingestion."""

    policies_processed: int
    chunks_upserted: int
    collection_name: str
    embedding_model: str
    vector_dimension: int


class PolicySearchRequest(BaseModel):
    """Input for semantic procurement policy retrieval."""

    query: str = Field(min_length=2)
    procurement_context: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["current", "historical"] = "current"
    min_score: float | None = Field(default=None, ge=0.0, le=1.0)


class RetrievedPolicyChunk(BaseModel):
    """Authoritatively verified policy chunk returned from retrieval."""

    policy_code: str
    policy_title: str
    version: int
    section_heading: str | None = None
    chunk_index: int
    chunk_text: str
    relevance_score: float
    effective_from: date
    effective_to: date | None = None
    is_active: bool
    source_reference: str
    qdrant_point_id: str


class PolicySearchResponse(BaseModel):
    """Structured semantic policy search result with assembled context."""

    query: str
    mode: Literal["current", "historical"]
    has_relevant_evidence: bool
    results: list[RetrievedPolicyChunk] = Field(default_factory=list)
    assembled_context: str
    message: str


class PolicyHealthResponse(BaseModel):
    """Health check response for Qdrant vector store."""

    status: Literal["ok", "degraded"]
    qdrant_connected: bool
    collection_exists: bool
    collection_name: str
    points_count: int | None = None
