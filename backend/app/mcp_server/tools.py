"""Reusable MCP tool implementations delegating directly to BuildWise services."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.agents.workflow import run_procurement_workflow
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.llm.provider import LLMConfigurationError, get_chat_model, validate_provider_config
from app.mcp_server.errors import MCPToolError, map_exception_to_mcp_error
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

    def compare_vendor_quotes(self, payload: CompareVendorQuotesInput) -> dict[str, Any]:
        """Compare vendor quotations for a procurement request with safeguards."""
        try:
            with self._db_session() as session:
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
                return check_procurement_policy(payload, session=session).model_dump(
                    mode="json"
                )
        except Exception as exc:  # noqa: BLE001
            raise map_exception_to_mcp_error(exc, "check_procurement_policy") from exc

    def evaluate_vendor(self, payload: EvaluateVendorInput) -> dict[str, Any]:
        """Evaluate vendor historical performance and separate hard eligibility."""
        try:
            with self._db_session() as session:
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
