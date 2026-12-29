"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import AliasChoices, Field, computed_field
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

    database_url_override: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DATABASE_URL_OVERRIDE", "DATABASE_URL"),
    )
    test_database_url: str | None = None
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_ssl_mode: str | None = None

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
    qdrant_url: str | None = None
    qdrant_api_key: str | None = None
    qdrant_collection: str = "procurement_policies"
    qdrant_test_collection: str = "procurement_policies_test"
    embedding_provider: str = "local"  # "local" | "jina" | "cloudflare" | "disabled"
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    jina_api_key: str | None = None
    jina_embedding_model: str = "jina-embeddings-v5-text-small"
    jina_embedding_dimensions: int = 512
    jina_qdrant_collection: str = "procurement_policies_jina"
    jina_timeout_seconds: float = 15.0
    jina_max_retries: int = 2
    cloudflare_account_id: str | None = None
    cloudflare_api_token: str | None = None
    cloudflare_embedding_model: str = "@cf/baai/bge-small-en-v1.5"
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

    # CORS & Host security settings
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]

    # Document storage backend ("local", "supabase", or "s3")
    storage_backend: str = Field(
        default="local",
        validation_alias=AliasChoices("STORAGE_PROVIDER", "STORAGE_BACKEND"),
    )
    allow_ephemeral_uploads: bool = True
    s3_bucket: str | None = None
    s3_region: str = "ap-south-1"
    s3_endpoint_url: str | None = None
    s3_prefix: str = "quotations"

    # Supabase Storage settings
    supabase_url: str | None = None
    supabase_secret_key: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = "buildwise-ai-quotations"

    # Logging settings
    log_level: str = "INFO"
    log_format: str = "text"

    # Authentication, JWT & RBAC settings
    auth_jwt_secret: str = ""
    auth_jwt_issuer: str = "buildwise-ai"
    auth_jwt_audience: str = "buildwise-ai-api"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    auth_cookie_secure: bool = False
    auth_cookie_samesite: str = "lax"
    auth_rate_limit_max_attempts: int = 10
    auth_rate_limit_window_seconds: int = 300
    allow_public_registration: bool = False
    allow_public_demo_registration: bool = False
    allow_admin_bootstrap: bool = False
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    bootstrap_admin_name: str = "System Administrator"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Build the synchronous PostgreSQL psycopg3 SQLAlchemy URL."""
        if self.database_url_override:
            raw = self.database_url_override.strip()
            if raw.startswith("postgres://"):
                return "postgresql+psycopg://" + raw[len("postgres://") :]
            if raw.startswith("postgresql://"):
                return "postgresql+psycopg://" + raw[len("postgresql://") :]
            return raw
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password)
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    def resolved_embedding_dimension(self) -> int:
        """Return active embedding vector dimension for the configured provider."""
        if self.embedding_provider.strip().lower() == "jina":
            return self.jina_embedding_dimensions
        return self.embedding_dimension

    def resolved_embedding_model_name(self) -> str:
        """Return active embedding model name for the configured provider."""
        provider = self.embedding_provider.strip().lower()
        if provider == "jina":
            return self.jina_embedding_model
        if provider == "cloudflare":
            return self.cloudflare_embedding_model
        return self.embedding_model_name

    def resolved_qdrant_collection(self) -> str:
        """Return active Qdrant policy collection matching the embedding provider."""
        if (
            self.embedding_provider.strip().lower() == "jina"
            and self.qdrant_collection == "procurement_policies"
        ):
            return self.jina_qdrant_collection
        return self.qdrant_collection

    @property
    def is_production(self) -> bool:
        """Return True when running in production mode."""
        return self.app_env.strip().lower() == "production"


_PLACEHOLDER_MARKERS = (
    "change_me",
    "replace-with",
    "dev-fallback",
    "placeholder",
    "changeme",
)


def validate_production_settings(settings: Settings) -> None:
    """Enforce strict security and configuration invariants in production.

    Raises ValueError with all detected issues if any requirement is violated.
    """
    if not settings.is_production:
        return

    errors: list[str] = []

    if settings.debug:
        errors.append("DEBUG must be false in production.")
    if settings.sql_echo:
        errors.append("SQL_ECHO must be false in production.")

    if not settings.database_url_override:
        if not settings.postgres_password or any(
            marker in settings.postgres_password.lower()
            for marker in _PLACEHOLDER_MARKERS
        ):
            errors.append(
                "POSTGRES_PASSWORD must be set to a strong non-default secret."
            )
    else:
        url_lower = settings.database_url.lower()
        if any(marker in url_lower for marker in _PLACEHOLDER_MARKERS):
            errors.append("DATABASE_URL must not contain placeholder credentials.")
        if (
            "supabase" in url_lower
            and "sslmode=" not in url_lower
            and not settings.db_ssl_mode
        ):
            errors.append(
                "Supabase connections require SSL (sslmode=require or DB_SSL_MODE=require)."
            )

    emb_provider = settings.embedding_provider.strip().lower()
    if emb_provider not in {"local", "jina", "cloudflare", "disabled"}:
        errors.append(
            "EMBEDDING_PROVIDER must be one of: local, jina, cloudflare, disabled."
        )
    if emb_provider == "jina":
        jina_key = (settings.jina_api_key or "").strip()
        if not jina_key or any(
            marker in jina_key.lower() for marker in _PLACEHOLDER_MARKERS
        ):
            errors.append(
                "JINA_API_KEY must be set to a non-placeholder key when EMBEDDING_PROVIDER=jina."
            )
        if settings.jina_embedding_dimensions <= 0:
            errors.append(
                "JINA_EMBEDDING_DIMENSIONS must be a positive integer when EMBEDDING_PROVIDER=jina."
            )
    if emb_provider == "cloudflare" and (
        not settings.cloudflare_account_id or not settings.cloudflare_api_token
    ):
        errors.append(
            "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are required when EMBEDDING_PROVIDER=cloudflare."
        )

    jwt_secret = settings.auth_jwt_secret.strip()
    if len(jwt_secret) < 32 or any(
        marker in jwt_secret.lower() for marker in _PLACEHOLDER_MARKERS
    ):
        errors.append("AUTH_JWT_SECRET must be at least 32 chars and non-placeholder.")

    ingest_key = settings.policy_ingest_api_key.strip()
    if len(ingest_key) < 16 or any(
        marker in ingest_key.lower() for marker in _PLACEHOLDER_MARKERS
    ):
        errors.append(
            "POLICY_INGEST_API_KEY must be at least 16 chars and non-placeholder."
        )

    if not settings.auth_cookie_secure:
        errors.append("AUTH_COOKIE_SECURE must be true in production (HTTPS required).")

    if not settings.cors_origins or any("*" in o for o in settings.cors_origins):
        errors.append("CORS_ORIGINS must list explicit origins without wildcards.")

    if not settings.trusted_hosts or any("*" in h for h in settings.trusted_hosts):
        errors.append("TRUSTED_HOSTS must list explicit hostnames without wildcards.")

    storage_kind = settings.storage_backend.strip().lower()
    if storage_kind == "s3" and not settings.s3_bucket:
        errors.append("S3_BUCKET must be configured when STORAGE_PROVIDER=s3.")
    if storage_kind == "supabase":
        supa_url = (settings.supabase_url or "").strip()
        supa_key = (
            settings.supabase_secret_key or settings.supabase_service_role_key or ""
        ).strip()
        if not supa_url.startswith("https://"):
            errors.append(
                "SUPABASE_URL must be an https:// URL when STORAGE_PROVIDER=supabase."
            )
        if not supa_key or any(
            marker in supa_key.lower() for marker in _PLACEHOLDER_MARKERS
        ):
            errors.append(
                "SUPABASE_SECRET_KEY (or legacy SUPABASE_SERVICE_ROLE_KEY) must be set to a non-placeholder key when STORAGE_PROVIDER=supabase."
            )
        if not (settings.supabase_storage_bucket or "").strip():
            errors.append(
                "SUPABASE_STORAGE_BUCKET must be configured when STORAGE_PROVIDER=supabase."
            )

    if settings.allow_public_registration:
        errors.append("ALLOW_PUBLIC_REGISTRATION must be false in production.")

    if errors:
        raise ValueError(
            "Invalid production configuration: " + " | ".join(errors)
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
