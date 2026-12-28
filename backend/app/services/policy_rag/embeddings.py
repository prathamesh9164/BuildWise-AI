"""Embedding service supporting local SentenceTransformers, Jina AI, and Cloudflare Workers AI."""

from functools import lru_cache
import logging
import math
import time
from typing import TYPE_CHECKING

import httpx

from app.core.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

JINA_EMBEDDINGS_URL = "https://api.jina.ai/v1/embeddings"


@lru_cache(maxsize=1)
def get_embedding_model() -> "SentenceTransformer":
    """Lazily load and cache the local SentenceTransformer embedding model.

    Deferred import keeps PyTorch/Transformers out of memory when using remote
    embeddings on memory-constrained hosts (e.g. Render 512 MB).
    """
    from sentence_transformers import SentenceTransformer

    settings = get_settings()
    return SentenceTransformer(settings.embedding_model_name)


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return vector
    return [v / norm for v in vector]


def _embed_via_jina(texts: list[str], task: str = "retrieval.passage") -> list[list[float]]:
    """Generate normalized embeddings via Jina AI Embeddings API."""
    settings = get_settings()
    api_key = (settings.jina_api_key or "").strip()
    if not api_key:
        raise RuntimeError("JINA_API_KEY is required when EMBEDDING_PROVIDER=jina.")

    expected_dim = settings.jina_embedding_dimensions
    if expected_dim <= 0:
        raise RuntimeError("JINA_EMBEDDING_DIMENSIONS must be a positive integer.")

    max_retries = max(0, settings.jina_max_retries)
    timeout = max(1.0, settings.jina_timeout_seconds)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": settings.jina_embedding_model,
        "task": task,
        "dimensions": expected_dim,
        "normalized": True,
        "input": texts,
    }

    last_error: Exception | None = None
    resp: httpx.Response | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = httpx.post(
                JINA_EMBEDDINGS_URL,
                headers=headers,
                json=body,
                timeout=timeout,
            )
        except httpx.TimeoutException as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(min(2.0, 0.5 * (2**attempt)))
                continue
            raise RuntimeError(
                f"Jina AI embeddings request timed out after {attempt + 1} attempt(s)."
            ) from exc
        except httpx.RequestError as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(min(2.0, 0.5 * (2**attempt)))
                continue
            raise RuntimeError(
                f"Jina AI embeddings connection error: {type(exc).__name__}."
            ) from exc

        if resp.status_code in {401, 403}:
            raise RuntimeError(
                f"Jina AI authentication failed (HTTP {resp.status_code})."
            )
        if resp.status_code == 429:
            if attempt < max_retries:
                retry_after_raw = resp.headers.get("Retry-After", "")
                try:
                    delay = min(5.0, max(0.1, float(retry_after_raw)))
                except ValueError:
                    delay = min(5.0, 0.5 * (2**attempt))
                time.sleep(delay)
                continue
            raise RuntimeError("Jina AI rate limit exceeded (HTTP 429).")
        if resp.status_code >= 500:
            if attempt < max_retries:
                time.sleep(min(2.0, 0.5 * (2**attempt)))
                continue
            raise RuntimeError(
                f"Jina AI service error (HTTP {resp.status_code})."
            )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Jina AI request rejected (HTTP {resp.status_code})."
            )
        break

    if resp is None:
        raise RuntimeError(
            f"Jina AI embeddings request failed: {type(last_error).__name__}"
        )

    payload = resp.json()
    data = payload.get("data")
    if not isinstance(data, list) or len(data) != len(texts):
        raise RuntimeError("Jina AI returned unexpected embedding count.")

    ordered = sorted(
        data,
        key=lambda item: int(item.get("index", 0)) if isinstance(item, dict) else 0,
    )
    normalized_vectors: list[list[float]] = []
    for item in ordered:
        vec = item.get("embedding") if isinstance(item, dict) else None
        if not isinstance(vec, list) or len(vec) != expected_dim:
            actual_len = len(vec) if isinstance(vec, list) else None
            raise RuntimeError(
                f"Jina AI returned invalid embedding dimensions: expected {expected_dim}, got {actual_len}."
            )
        normalized_vectors.append(_l2_normalize([float(x) for x in vec]))
    return normalized_vectors


def _embed_via_cloudflare(texts: list[str]) -> list[list[float]]:
    """Generate 384-dim embeddings via Cloudflare Workers AI (@cf/baai/bge-small-en-v1.5)."""
    settings = get_settings()
    if not settings.cloudflare_account_id or not settings.cloudflare_api_token:
        raise RuntimeError(
            "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are required when EMBEDDING_PROVIDER=cloudflare."
        )
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/"
        f"{settings.cloudflare_account_id}/ai/run/{settings.cloudflare_embedding_model}"
    )
    resp = httpx.post(
        url,
        headers={"Authorization": f"Bearer {settings.cloudflare_api_token}"},
        json={"text": texts},
        timeout=15.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    vectors = payload.get("result", {}).get("data", [])
    if len(vectors) != len(texts):
        raise RuntimeError("Cloudflare Workers AI returned unexpected embedding count.")
    return [_l2_normalize([float(x) for x in vec]) for vec in vectors]


def embed_texts(
    texts: list[str],
    task: str = "retrieval.passage",
) -> list[list[float]]:
    """Generate normalized embeddings via the configured provider."""
    if not texts:
        return []
    provider = get_settings().embedding_provider.strip().lower()
    if provider == "jina":
        return _embed_via_jina(texts, task=task)
    if provider == "cloudflare":
        return _embed_via_cloudflare(texts)
    if provider == "disabled":
        raise RuntimeError("Embeddings are disabled (EMBEDDING_PROVIDER=disabled).")
    if provider != "local":
        raise ValueError(f"Unsupported EMBEDDING_PROVIDER: '{provider}'.")
    model = get_embedding_model()
    vectors = model.encode(texts, normalize_embeddings=True)
    return [vec.tolist() for vec in vectors]


def embed_query(query: str) -> list[float]:
    """Generate a normalized query embedding via the configured provider."""
    if not query or not query.strip():
        raise ValueError("Query text cannot be empty.")
    return embed_texts([query], task="retrieval.query")[0]
