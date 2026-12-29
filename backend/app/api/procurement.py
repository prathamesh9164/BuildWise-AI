"""Authenticated procurement workflow, persistent history, and decision review endpoints."""

from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.checkpointer import get_postgres_checkpointer
from app.agents.schemas import (
    LLMHealthResponse,
    ProcurementAnalyzeRequest,
    ProcurementWorkflowResponse,
)
from app.agents.workflow import run_procurement_workflow
from app.api.quotation_documents import authorize_staged_doc
from app.auth.audit import record_audit_event
from app.auth.rbac import (
    assert_owner_or_permission,
    get_current_user,
    has_permission,
    require_permission,
)
from app.auth.schemas import DecisionReviewRequest
from app.core.config import get_settings
from app.database.session import get_db
from app.llm.provider import LLMConfigurationError, get_chat_model, validate_provider_config
from app.models.auth import WorkflowThread
from app.models.decisions import ProcurementDecision
from app.models.procurement import ProcurementRequest
from app.models.users import User
from app.services.policy_rag.qdrant_store import get_qdrant_client

router = APIRouter(prefix="/api/v1/procurement", tags=["procurement-workflow"])


class ProcurementHistoryItem(BaseModel):
    """Summary row for persisted procurement analysis history."""

    id: int
    procurement_request_id: int
    thread_id: str | None = None
    created_by_id: int
    approved_by_id: int | None = None
    decision_status: str
    workflow_status: str | None = None
    recommended_vendor_id: int | None = None
    recommended_quotation_id: int | None = None
    recommended_total_amount: str | None = None
    currency: str
    rationale: str | None = None
    decided_at: datetime | None = None
    created_at: datetime
    workflow_payload: dict[str, Any] | None = None


class ProcurementHistoryListResponse(BaseModel):
    """Paginated persistent analysis history response."""

    total: int
    limit: int
    offset: int
    items: list[ProcurementHistoryItem]


def _to_history_item(dec: ProcurementDecision) -> ProcurementHistoryItem:
    return ProcurementHistoryItem(
        id=dec.id,
        procurement_request_id=dec.procurement_request_id,
        thread_id=dec.thread_id,
        created_by_id=dec.created_by_id,
        approved_by_id=dec.approved_by_id,
        decision_status=dec.decision_status,
        workflow_status=dec.workflow_status,
        recommended_vendor_id=dec.recommended_vendor_id,
        recommended_quotation_id=dec.recommended_quotation_id,
        recommended_total_amount=(
            str(dec.recommended_total_amount)
            if dec.recommended_total_amount is not None
            else None
        ),
        currency=dec.currency,
        rationale=dec.rationale,
        decided_at=dec.decided_at,
        created_at=dec.created_at,
        workflow_payload=dec.workflow_payload,
    )


@router.post("/analyze", response_model=ProcurementWorkflowResponse)
def api_analyze_procurement(
    payload: ProcurementAnalyzeRequest,
    current_user: User = Depends(require_permission("procurement:analyze")),
    db: Session = Depends(get_db),
) -> ProcurementWorkflowResponse:
    """Run the LangGraph multi-agent workflow with authenticated ownership & Postgres checkpointing."""
    settings = get_settings()
    qdrant = get_qdrant_client()

    if payload.procurement_request_id is not None:
        pr = db.get(ProcurementRequest, payload.procurement_request_id)
        if pr is not None:
            assert_owner_or_permission(
                user=current_user,
                owner_user_id=pr.requester_id,
                read_all_permission="procurement:read_all",
                db=db,
                resource_type="procurement_request",
                resource_id=str(pr.id),
            )

    for doc_id in payload.quotation_document_ids:
        authorize_staged_doc(db, doc_id, current_user)

    thread_id = payload.thread_id or str(uuid.uuid4())
    existing_thread = db.scalar(
        select(WorkflowThread).where(WorkflowThread.thread_id == thread_id)
    )
    if existing_thread is not None:
        assert_owner_or_permission(
            user=current_user,
            owner_user_id=existing_thread.owner_user_id,
            read_all_permission="procurement:read_all",
            db=db,
            resource_type="workflow_thread",
            resource_id=thread_id,
        )
    else:
        db.add(
            WorkflowThread(
                thread_id=thread_id,
                owner_user_id=current_user.id,
                procurement_request_id=payload.procurement_request_id,
            )
        )
        db.flush()

    llm = None
    try:
        _, _, _, api_key_ok = validate_provider_config(settings)
        if api_key_ok:
            llm = get_chat_model(settings)
    except LLMConfigurationError:
        llm = None

    scoped_request = payload.model_copy(update={"thread_id": thread_id})
    with get_postgres_checkpointer() as checkpointer:
        result = run_procurement_workflow(
            request=scoped_request,
            session=db,
            qdrant_client=qdrant,
            llm=llm,
            checkpointer=checkpointer,
        )

    thread_row = db.scalar(
        select(WorkflowThread).where(WorkflowThread.thread_id == thread_id)
    )
    if thread_row is not None:
        thread_row.workflow_status = result.workflow_status

    if payload.procurement_request_id is not None and db.get(
        ProcurementRequest, payload.procurement_request_id
    ) is not None:
        rec = result.recommendation
        dec_status = (
            "needs_manual_review"
            if result.workflow_status == "NEEDS_MANUAL_REVIEW"
            else "proposed"
        )
        decision = ProcurementDecision(
            procurement_request_id=payload.procurement_request_id,
            recommended_vendor_id=rec.recommended_vendor_id if rec else None,
            recommended_quotation_id=rec.recommended_quotation_id if rec else None,
            created_by_id=current_user.id,
            thread_id=thread_id,
            decision_status=dec_status,
            workflow_status=result.workflow_status,
            recommended_total_amount=rec.recommended_total_cost if rec else None,
            currency=rec.currency if rec else "INR",
            rationale=result.explanation,
            decision_factors={
                "eligibility_results": result.eligibility_results,
                "warnings": result.warnings,
            },
            workflow_payload=result.model_dump(mode="json"),
        )
        db.add(decision)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="procurement_decision",
            entity_id=str(decision.id),
            action="procurement_analysis_created",
            new_state={
                "workflow_status": result.workflow_status,
                "thread_id": thread_id,
                "procurement_request_id": payload.procurement_request_id,
            },
        )
    else:
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="workflow_thread",
            entity_id=thread_id,
            action="procurement_analysis_created",
            new_state={"workflow_status": result.workflow_status, "mode": "exploratory_nl"},
        )

    db.commit()
    return result


@router.get("/history", response_model=ProcurementHistoryListResponse)
def get_procurement_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    sort: str = Query(default="desc", pattern="^(asc|desc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcurementHistoryListResponse:
    """Return paginated, ownership-scoped persistent procurement analysis history."""
    can_read_all = has_permission(current_user, "procurement:read_all")
    if not can_read_all and not has_permission(current_user, "procurement:read_own"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view procurement history.",
        )

    base_stmt = select(ProcurementDecision)
    count_stmt = select(func.count(ProcurementDecision.id))
    if not can_read_all:
        base_stmt = base_stmt.where(
            ProcurementDecision.created_by_id == current_user.id
        )
        count_stmt = count_stmt.where(
            ProcurementDecision.created_by_id == current_user.id
        )

    order_col = (
        ProcurementDecision.created_at.desc()
        if sort == "desc"
        else ProcurementDecision.created_at.asc()
    )
    total = db.scalar(count_stmt) or 0
    rows = db.scalars(
        base_stmt.order_by(order_col, ProcurementDecision.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return ProcurementHistoryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[_to_history_item(r) for r in rows],
    )


@router.get("/history/{decision_id}", response_model=ProcurementHistoryItem)
def get_procurement_history_detail(
    decision_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcurementHistoryItem:
    """Return a single persisted procurement decision after verifying ownership."""
    decision = db.get(ProcurementDecision, decision_id)
    if decision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Procurement decision {decision_id} not found.",
        )

    assert_owner_or_permission(
        user=current_user,
        owner_user_id=decision.created_by_id,
        read_all_permission="procurement:read_all",
        db=db,
        resource_type="procurement_decision",
        resource_id=str(decision_id),
    )
    record_audit_event(
        db,
        actor_user_id=current_user.id,
        entity_type="procurement_decision",
        entity_id=str(decision.id),
        action="history_accessed",
    )
    db.commit()
    return _to_history_item(decision)


@router.post("/decisions/{decision_id}/review", response_model=ProcurementHistoryItem)
def review_procurement_decision(
    decision_id: int,
    payload: DecisionReviewRequest,
    approver: User = Depends(require_permission("decisions:review")),
    db: Session = Depends(get_db),
) -> ProcurementHistoryItem:
    """Approver-only: approve or reject a procurement recommendation (no auto-PO)."""
    decision = db.get(ProcurementDecision, decision_id)
    if decision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Procurement decision {decision_id} not found.",
        )

    prev = {"decision_status": decision.decision_status}
    decision.decision_status = payload.decision_status
    decision.approved_by_id = approver.id
    decision.decided_at = datetime.now(timezone.utc)
    factors = dict(decision.decision_factors or {})
    factors["review_notes"] = payload.review_notes
    decision.decision_factors = factors

    record_audit_event(
        db,
        actor_user_id=approver.id,
        entity_type="procurement_decision",
        entity_id=str(decision.id),
        action=f"decision_{payload.decision_status}",
        previous_state=prev,
        new_state={"decision_status": decision.decision_status},
    )
    db.commit()
    db.refresh(decision)
    return _to_history_item(decision)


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
