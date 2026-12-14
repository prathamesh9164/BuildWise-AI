"""FastAPI endpoints for the multi-agent procurement workflow and LLM health."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agents.schemas import (
    LLMHealthResponse,
    ProcurementAnalyzeRequest,
    ProcurementWorkflowResponse,
)
from app.agents.workflow import run_procurement_workflow
from app.core.config import get_settings
from app.database.session import get_db
from app.llm.provider import LLMConfigurationError, get_chat_model, validate_provider_config
from app.services.policy_rag.qdrant_store import get_qdrant_client

router = APIRouter(prefix="/api/v1/procurement", tags=["procurement-workflow"])


@router.post("/analyze", response_model=ProcurementWorkflowResponse)
def api_analyze_procurement(
    payload: ProcurementAnalyzeRequest,
    db: Session = Depends(get_db),
) -> ProcurementWorkflowResponse:
    """Run the LangGraph multi-agent procurement intelligence workflow (no auto-PO)."""
    settings = get_settings()
    qdrant = get_qdrant_client()

    # Lazily instantiate LLM only if an API key is configured; otherwise deterministic fallback
    llm = None
    try:
        _, _, _, api_key_ok = validate_provider_config(settings)
        if api_key_ok:
            llm = get_chat_model(settings)
    except LLMConfigurationError:
        llm = None

    return run_procurement_workflow(
        request=payload,
        session=db,
        qdrant_client=qdrant,
        llm=llm,
    )


@router.get("/llm-health", response_model=LLMHealthResponse)
def api_llm_health() -> LLMHealthResponse:
    """Report configured LLM provider/model validity without live calls or exposing keys."""
    settings = get_settings()
    try:
        provider, model_id, model_supported, api_key_ok = validate_provider_config(settings)
        return LLMHealthResponse(
            status="ok" if (model_supported and api_key_ok) else "misconfigured",
            provider=provider,
            model=model_id,
            model_supported=model_supported,
            api_key_configured=api_key_ok,
            detail=(
                None
                if api_key_ok
                else f"No API key configured for '{provider}'; deterministic fallback active."
            ),
        )
    except LLMConfigurationError as exc:
        return LLMHealthResponse(
            status="misconfigured",
            provider=settings.llm_provider,
            model=(
                settings.groq_model
                if settings.llm_provider.lower() == "groq"
                else settings.openai_model
            ),
            model_supported=False,
            api_key_configured=False,
            detail=str(exc),
        )
