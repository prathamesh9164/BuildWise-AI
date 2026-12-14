"""Local Sentence Transformers embedding service (BAAI/bge-small-en-v1.5, 384-dim)."""

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.core.config import get_settings


@lru_cache(maxsize=1)
def get_embedding_model() -> SentenceTransformer:
    """Load and cache the local SentenceTransformer embedding model."""
    settings = get_settings()
    return SentenceTransformer(settings.embedding_model_name)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate normalized 384-dimensional embeddings locally."""
    if not texts:
        return []
    model = get_embedding_model()
    vectors = model.encode(texts, normalize_embeddings=True)
    return [vec.tolist() for vec in vectors]


def embed_query(query: str) -> list[float]:
    """Generate a normalized 384-dimensional query embedding."""
    return embed_texts([query])[0]
