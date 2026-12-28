"""Qdrant client, idempotent collection setup, and deterministic point IDs."""

import logging
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def get_qdrant_client(timeout: float = 10.0) -> QdrantClient:
    """Create a QdrantClient from application settings (local host/port or Qdrant Cloud URL)."""
    settings = get_settings()
    if settings.qdrant_url:
        return QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
            timeout=timeout,
        )
    return QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=timeout)


def stable_point_id(policy_code: str, version: int, chunk_index: int) -> str:
    """Generate a deterministic UUIDv5 Qdrant point ID for idempotent upserts."""
    key = f"buildwise:policy:{policy_code}:v{version}:chunk:{chunk_index}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def ensure_policy_collection(
    client: QdrantClient,
    collection_name: str,
    vector_size: int = 384,
) -> None:
    """Create the Qdrant policy collection and required payload indexes idempotently."""
    if not client.collection_exists(collection_name=collection_name):
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )
    info = client.get_collection(collection_name=collection_name)
    vectors_cfg = getattr(getattr(info, "config", None), "params", None)
    vectors_param = getattr(vectors_cfg, "vectors", None)
    existing_size = getattr(vectors_param, "size", None)
    if existing_size is not None and int(existing_size) != vector_size:
        raise RuntimeError(
            f"Qdrant collection '{collection_name}' has vector size {existing_size}, expected {vector_size}."
        )
    payload_schema = getattr(info, "payload_schema", None) or {}
    if "is_active" not in payload_schema:
        client.create_payload_index(
            collection_name=collection_name,
            field_name="is_active",
            field_schema=PayloadSchemaType.BOOL,
        )


def check_qdrant_health(
    client: QdrantClient,
    collection_name: str,
) -> tuple[bool, bool, int | None]:
    """Check Qdrant connectivity and collection existence without exposing credentials."""
    try:
        exists = client.collection_exists(collection_name=collection_name)
        points_count: int | None = None
        if exists:
            info = client.get_collection(collection_name=collection_name)
            points_count = info.points_count
        return True, exists, points_count
    except Exception as exc:  # noqa: BLE001
        logger.warning("Qdrant health check failed: %s", type(exc).__name__)
        return False, False, None
