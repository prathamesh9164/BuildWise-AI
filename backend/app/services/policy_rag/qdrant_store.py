"""Qdrant client, idempotent collection setup, and deterministic point IDs."""

import logging
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def get_qdrant_client() -> QdrantClient:
    """Create a QdrantClient from application settings."""
    settings = get_settings()
    return QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=10.0)


def stable_point_id(policy_code: str, version: int, chunk_index: int) -> str:
    """Generate a deterministic UUIDv5 Qdrant point ID for idempotent upserts."""
    key = f"buildwise:policy:{policy_code}:v{version}:chunk:{chunk_index}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def ensure_policy_collection(
    client: QdrantClient,
    collection_name: str,
    vector_size: int = 384,
) -> None:
    """Create the Qdrant policy collection idempotently using cosine similarity."""
    if not client.collection_exists(collection_name=collection_name):
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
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
