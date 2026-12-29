"""Reusable MCP tool implementations delegating directly to BuildWise services."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.workflow import run_procurement_workflow
from app.auth.rbac import assert_owner_or_permission
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.llm.provider import LLMConfigurationError, get_chat_model, validate_provider_config
from app.mcp_server.errors import MCPToolError, map_exception_to_mcp_error
from app.models.auth import StagedQuotationDocument, WorkflowThread
from app.models.procurement import ProcurementRequest
from app.models.quotations import Quotation
from app.models.users import User
from app.mcp_server.schemas import (
    CheckProcurementPolicyInput,
    CompareVendorQuotesInput,
    CostCalculationInput,
    EvaluateVendorInput,
    MCPSearchPoliciesInput,
    PolicySearchRequest,
    ProcurementAnalyzeRequest,
    ValidateSpecificationsInput,
)
from app.services.policy_rag.qdrant_store import get_qdrant_client
from app.services.policy_rag.retrieval import retrieve_policies
from app.tools.comparison_tools import compare_vendor_quotes
from app.tools.cost_calculator import calculate_total_cost
from app.tools.policy_tools import check_procurement_policy
from app.tools.specification_tools import validate_specifications
from app.tools.vendor_tools import evaluate_vendor


@dataclass(frozen=True)
class MCPPrincipal:
    """Authenticated principal scoped to an MCP request."""

    user_id: int | None
    role: str
    is_service_token: bool = False


current_mcp_principal: ContextVar[MCPPrincipal | None] = ContextVar(
    "current_mcp_principal", default=None
)


class BuildWiseMCPToolset:
    """Binds MCP tools to configurable DB session and Qdrant client factories."""

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        qdrant_factory: Callable[[], QdrantClient] = get_qdrant_client,
        qdrant_collection: str | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._qdrant_factory = qdrant_factory
        self._qdrant_collection = qdrant_collection

    @contextmanager
    def _db_session(self) -> Generator[Session, None, None]:
        session = self._session_factory()
        try:
            yield session
        finally:
            session.close()

    def calculate_total_cost(self, payload: CostCalculationInput) -> dict[str, Any]:
        """Calculate complete landed quotation cost using Decimal arithmetic."""
        try:
            return calculate_total_cost(payload).model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "calculate_total_cost") from exc

    def _enforce_pr_access(self, session: Session, pr_id: int | None) -> None:
        principal = current_mcp_principal.get()
        if principal is not None and principal.is_service_token and pr_id is not None:
            raise MCPToolError(
                "FORBIDDEN",
                "Shared service tokens cannot bypass user-level authorization for procurement requests; use a per-user JWT.",
            )
        if principal is None or principal.user_id is None or pr_id is None:
            return
        user = session.get(User, principal.user_id)
        if user is None or not user.is_active:
            raise MCPToolError("UNAUTHORIZED", "Authenticated MCP user is inactive.")
        pr = session.get(ProcurementRequest, pr_id)
        if pr is not None:
            assert_owner_or_permission(
                user=user,
                owner_user_id=pr.requester_id,
                read_all_permission="procurement:read_all",
                db=session,
                resource_type="procurement_request",
                resource_id=str(pr.id),
            )

    def _enforce_staged_docs_access(
        self, session: Session, document_ids: list[str]
    ) -> None:
        if not document_ids:
            return
        principal = current_mcp_principal.get()
        if principal is not None and principal.is_service_token:
            raise MCPToolError(
                "FORBIDDEN",
                "Shared service tokens cannot bypass user-level authorization for staged quotation documents; use a per-user JWT.",
            )
        if principal is None or principal.user_id is None:
            return
        user = session.get(User, principal.user_id)
        if user is None or not user.is_active:
            raise MCPToolError("UNAUTHORIZED", "Authenticated MCP user is inactive.")
        for doc_id in document_ids:
            doc_row = session.scalar(
                select(StagedQuotationDocument).where(
                    StagedQuotationDocument.document_id == doc_id
                )
            )
            if doc_row is None:
                raise MCPToolError(
                    "NOT_FOUND", f"Quotation document '{doc_id}' not found."
                )
            assert_owner_or_permission(
                user=user,
                owner_user_id=doc_row.owner_user_id,
                read_all_permission="quotations:read_all",
                db=session,
                resource_type="staged_quotation_document",
                resource_id=doc_id,
            )

    def compare_vendor_quotes(self, payload: CompareVendorQuotesInput) -> dict[str, Any]:
        """Compare vendor quotations for a procurement request with safeguards."""
        try:
            with self._db_session() as session:
                self._enforce_pr_access(session, payload.procurement_request_id)
                return compare_vendor_quotes(payload, session=session).model_dump(
                    mode="json"
                )
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "compare_vendor_quotes") from exc

    def validate_specifications(
        self, payload: ValidateSpecificationsInput
    ) -> dict[str, Any]:
        """Validate requested material specifications against vendor quotations."""
        try:
            if payload.quotation_id is not None:
                with self._db_session() as session:
                    principal = current_mcp_principal.get()
                    if principal is not None and principal.is_service_token:
                        raise MCPToolError(
                            "FORBIDDEN",
                            "Shared service tokens cannot bypass user-level authorization for quotations; use a per-user JWT.",
                        )
                    quotation = session.get(Quotation, payload.quotation_id)
                    if quotation is not None:
                        self._enforce_pr_access(
                            session, quotation.procurement_request_id
                        )
                    return validate_specifications(payload, session=session).model_dump(
                        mode="json"
                    )
            return validate_specifications(payload, session=None).model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "validate_specifications") from exc

    def check_procurement_policy(
        self, payload: CheckProcurementPolicyInput
    ) -> dict[str, Any]:
        """Run deterministic procurement policy rule checks (separate from RAG)."""
        try:
            with self._db_session() as session:
                self._enforce_pr_access(session, payload.procurement_request_id)
                return check_procurement_policy(payload, session=session).model_dump(
                    mode="json"
                )
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "check_procurement_policy") from exc

    def evaluate_vendor(self, payload: EvaluateVendorInput) -> dict[str, Any]:
        """Evaluate vendor historical performance and separate hard eligibility."""
        try:
            with self._db_session() as session:
                self._enforce_pr_access(session, payload.procurement_request_id)
                if payload.quotation_id is not None:
                    principal = current_mcp_principal.get()
                    if principal is not None and principal.is_service_token:
                        raise MCPToolError(
                            "FORBIDDEN",
                            "Shared service tokens cannot bypass user-level authorization for quotations; use a per-user JWT.",
                        )
                    quotation = session.get(Quotation, payload.quotation_id)
                    if quotation is not None:
                        self._enforce_pr_access(
                            session, quotation.procurement_request_id
                        )
                return evaluate_vendor(payload, session=session).model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "evaluate_vendor") from exc

    def search_procurement_policies(
        self, payload: MCPSearchPoliciesInput
    ) -> dict[str, Any]:
        """Search Qdrant policy chunks and verify status/dates in PostgreSQL."""
        if payload.mode not in {"current", "historical"}:
            raise MCPToolError(
                "INVALID_INPUT",
                "mode must be 'current' or 'historical'.",
            )
        try:
            qdrant = self._qdrant_factory()
            req = PolicySearchRequest(
                query=payload.query,
                procurement_context=payload.procurement_context,
                top_k=payload.top_k,
                mode=payload.mode,  # type: ignore[arg-type]
            )
            with self._db_session() as session:
                resp = retrieve_policies(
                    session=session,
                    qdrant_client=qdrant,
                    request=req,
                    collection_name=self._qdrant_collection,
                    as_of_date=payload.as_of_date,
                )
                return resp.model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            if "Connection" in type(exc).__name__ or "Qdrant" in type(exc).__name__:
                raise MCPToolError(
                    "QDRANT_UNAVAILABLE",
                    "Policy vector store (Qdrant) is currently unavailable.",
                ) from exc
            raise map_exception_to_mcp_error(exc, "search_procurement_policies") from exc

    def analyze_procurement_request(
        self, payload: ProcurementAnalyzeRequest
    ) -> dict[str, Any]:
        """Execute the LangGraph multi-agent procurement workflow (no auto-PO)."""
        try:
            settings = get_settings()
            qdrant = self._qdrant_factory()

            llm = None
            try:
                _, _, _, api_key_ok = validate_provider_config(settings)
                if api_key_ok:
                    llm = get_chat_model(settings)
            except LLMConfigurationError:
                llm = None

            with self._db_session() as session:
                principal = current_mcp_principal.get()
                if principal is not None and principal.is_service_token:
                    raise MCPToolError(
                        "FORBIDDEN",
                        "Shared service tokens cannot run user-scoped procurement analysis; use a per-user JWT.",
                    )
                self._enforce_pr_access(session, payload.procurement_request_id)
                self._enforce_staged_docs_access(session, payload.quotation_document_ids)
                if (
                    principal is not None
                    and principal.user_id is not None
                    and payload.thread_id
                ):
                    wt = session.scalar(
                        select(WorkflowThread).where(
                            WorkflowThread.thread_id == payload.thread_id
                        )
                    )
                    if wt is not None:
                        user = session.get(User, principal.user_id)
                        if user is None:
                            raise MCPToolError("UNAUTHORIZED", "User not found.")
                        assert_owner_or_permission(
                            user=user,
                            owner_user_id=wt.owner_user_id,
                            read_all_permission="procurement:read_all",
                            db=session,
                            resource_type="workflow_thread",
                            resource_id=payload.thread_id,
                        )
                resp = run_procurement_workflow(
                    request=payload,
                    session=session,
                    qdrant_client=qdrant,
                    llm=llm,
                    qdrant_collection=self._qdrant_collection,
                )
                return resp.model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "analyze_procurement_request") from exc
