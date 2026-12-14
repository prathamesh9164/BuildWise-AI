"""FastAPI application entrypoint."""

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Ingest-Key"],
)
app.include_router(quotation_documents_router)
app.include_router(tools_router)
app.include_router(policies_router)
app.include_router(procurement_router)
app.include_router(dashboard_router)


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
