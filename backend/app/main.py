"""FastAPI application entrypoint."""

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.dashboard import router as dashboard_router
from app.api.policies import router as policies_router
from app.api.procurement import router as procurement_router
from app.api.quotation_documents import router as quotation_documents_router
from app.api.tools import router as tools_router
from app.core.config import get_settings
from app.database.session import check_database_connection

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Ingest-Key"],
)
app.include_router(auth_router)
app.include_router(quotation_documents_router)
app.include_router(tools_router)
app.include_router(policies_router)
app.include_router(procurement_router)
app.include_router(dashboard_router)


from pathlib import Path

from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import get_settings, validate_production_settings
from app.core.logging import configure_logging


def _initialize_runtime() -> None:
    """Configure logging and enforce production configuration invariants."""
    settings = get_settings()
    log_fmt = "json" if settings.is_production else settings.log_format
    configure_logging(log_level=settings.log_level, log_format=log_fmt)
    validate_production_settings(settings)


_initialize_runtime()
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=get_settings().trusted_hosts,
)


def _check_qdrant_ready() -> str:
    try:
        from app.services.policy_rag.qdrant_store import get_qdrant_client

        client = get_qdrant_client(timeout=2.0)
        client.get_collections()
        return "connected"
    except Exception:
        return "unreachable"


def _check_llm_config_ready() -> str:
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "groq" and settings.groq_api_key:
        return "configured"
    if provider == "openai" and settings.openai_api_key:
        return "configured"
    return "unconfigured"


def _check_storage_ready() -> str:
    settings = get_settings()
    kind = settings.storage_backend.strip().lower()
    if kind == "supabase":
        has_creds = bool(
            settings.supabase_url
            and (settings.supabase_secret_key or settings.supabase_service_role_key)
            and settings.supabase_storage_bucket
        )
        return "configured" if has_creds else "misconfigured"
    if kind == "s3":
        return "configured" if settings.s3_bucket else "misconfigured"
    if not settings.allow_ephemeral_uploads:
        return "disabled_ephemeral"
    try:
        upload_dir = Path(settings.quotation_upload_dir)
        upload_dir.mkdir(parents=True, exist_ok=True)
        return "ready"
    except Exception:
        return "unavailable"


@app.get("/health", tags=["health"])
def health_check() -> JSONResponse:
    """Return application and database connectivity status without credentials."""
    db_ok = check_database_connection()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
    }
    http_status = (
        status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(status_code=http_status, content=payload)


@app.get("/health/live", tags=["health"])
def liveness_check() -> JSONResponse:
    """Lightweight liveness probe confirming the FastAPI process is responsive."""
    return JSONResponse(status_code=status.HTTP_200_OK, content={"status": "alive"})


@app.get("/health/ready", tags=["health"])
def readiness_check() -> JSONResponse:
    """Readiness probe checking DB, Qdrant, LLM config, checkpointer, MCP, and storage."""
    db_ok = check_database_connection()
    qdrant_status = _check_qdrant_ready()
    llm_status = _check_llm_config_ready()
    storage_status = _check_storage_ready()

    try:
        from app.agents.checkpointer import get_checkpointer_status

        checkpointer_info = get_checkpointer_status()
        checkpointer_status = (
            "unavailable" if not db_ok else str(checkpointer_info["status"])
        )
    except Exception:
        checkpointer_status = "unavailable"

    try:
        import app.mcp_server.server  # noqa: F401

        mcp_status = "available"
    except Exception:
        mcp_status = "unavailable"

    core_ready = (
        db_ok
        and storage_status in {"ready", "configured", "disabled_ephemeral"}
        and checkpointer_status in {"ready", "not_initialized"}
    )
    payload = {
        "status": "ready" if core_ready else "not_ready",
        "environment": get_settings().app_env,
        "checks": {
            "database": "connected" if db_ok else "unreachable",
            "qdrant": qdrant_status,
            "llm_provider": llm_status,
            "checkpointer": checkpointer_status,
            "mcp": mcp_status,
            "storage": storage_status,
        },
    }
    http_status = (
        status.HTTP_200_OK if core_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(status_code=http_status, content=payload)
