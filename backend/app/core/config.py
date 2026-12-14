"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Typed environment configuration for BuildWise AI."""

    model_config = SettingsConfigDict(
        env_file=[str(_ROOT_ENV), str(_BACKEND_ENV)],
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "BuildWise AI"
    app_env: str = "development"
    debug: bool = False
    sql_echo: bool = False

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "buildwise_ai"
    postgres_user: str = "buildwise_user"
    postgres_password: str = ""

    database_url_override: str | None = None
    test_database_url: str | None = None

    # Document ingestion settings
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    allowed_quotation_extensions: tuple[str, ...] = (".pdf", ".xlsx")
    quotation_upload_dir: str = str(
        Path(__file__).resolve().parents[2] / "storage" / "quotation_uploads"
    )
    quotation_staging_dir: str = str(
        Path(__file__).resolve().parents[2] / "storage" / "quotation_staging"
    )
    enable_ocr_fallback: bool = True

    # Qdrant & Policy RAG settings
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "procurement_policies"
    qdrant_test_collection: str = "procurement_policies_test"
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    policy_chunk_size_tokens: int = 500
    policy_chunk_overlap_tokens: int = 75
    policy_min_score_threshold: float = 0.62
    policy_ingest_api_key: str = "change_me_local_ingest_key"

    # LLM Provider settings (no live calls at import/startup)
    llm_provider: str = "groq"
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.0
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 2
    allow_custom_llm_model: bool = False
    workflow_recursion_limit: int = 15

    # CORS settings for local frontend
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Build the synchronous PostgreSQL psycopg3 SQLAlchemy URL."""
        if self.database_url_override:
            return self.database_url_override
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password)
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
