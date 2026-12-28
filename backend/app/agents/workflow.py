"""LangGraph StateGraph assembly and execution for the procurement workflow."""

from datetime import date
import logging
from typing import Any
import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.agents.nodes import ProcurementAgentNodes
from app.agents.schemas import (
    ProcurementAnalyzeRequest,
    ProcurementWorkflowResponse,
)
from app.agents.state import ProcurementGraphState
from app.core.config import get_settings
from app.services.quotation_ingestion.staging_store import QuotationStagingStore

logger = logging.getLogger(__name__)


def _route_from_supervisor(state: ProcurementGraphState) -> str:
    return state.get("next_node") or "__end__"


def build_procurement_graph(
    nodes: ProcurementAgentNodes,
    checkpointer: Any | None = None,
):
    """Compile the explicit supervisor-based LangGraph StateGraph."""
    graph = StateGraph(ProcurementGraphState)

    graph.add_node("supervisor", nodes.supervisor_node)
    graph.add_node("requirement_agent", nodes.requirement_agent_node)
    graph.add_node("quotation_agent", nodes.quotation_agent_node)
    graph.add_node("compliance_agent", nodes.compliance_agent_node)
    graph.add_node("vendor_evaluation_agent", nodes.vendor_evaluation_agent_node)
    graph.add_node("decision_agent", nodes.decision_agent_node)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "requirement_agent": "requirement_agent",
            "quotation_agent": "quotation_agent",
            "compliance_agent": "compliance_agent",
            "vendor_evaluation_agent": "vendor_evaluation_agent",
            "decision_agent": "decision_agent",
            "__end__": END,
        },
    )

    for agent_name in (
        "requirement_agent",
        "quotation_agent",
        "compliance_agent",
        "vendor_evaluation_agent",
        "decision_agent",
    ):
        graph.add_edge(agent_name, "supervisor")

    return graph.compile(checkpointer=checkpointer or MemorySaver())


def run_procurement_workflow(
    request: ProcurementAnalyzeRequest,
    session: Session,
    qdrant_client: QdrantClient,
    staging_store: QuotationStagingStore | None = None,
    llm: BaseChatModel | None = None,
    qdrant_collection: str | None = None,
    max_iterations: int | None = None,
    checkpointer: Any | None = None,
) -> ProcurementWorkflowResponse:
    """Execute the multi-agent procurement intelligence workflow end-to-end."""
    settings = get_settings()
    thread_id = request.thread_id or str(uuid.uuid4())
    recursion_limit = settings.workflow_recursion_limit

    nodes = ProcurementAgentNodes(
        session=session,
        qdrant_client=qdrant_client,
        staging_store=staging_store,
        llm=llm,
        qdrant_collection=qdrant_collection,
        max_llm_retries=settings.llm_max_retries,
    )
    compiled = build_procurement_graph(nodes, checkpointer=checkpointer)

    initial_state: ProcurementGraphState = {
        "thread_id": thread_id,
        "user_request": request.natural_language_request,
        "procurement_request_id": request.procurement_request_id,
        "quotation_document_ids": list(request.quotation_document_ids),
        "project_context": request.project_context,
        "as_of_date": request.as_of_date or date.today(),
        "warnings": [],
        "errors": [],
        "agent_trace": [],
        "iteration_count": 0,
        "retry_count": 0,
        "max_iterations": max_iterations or 12,
    }

    final_state: ProcurementGraphState = compiled.invoke(
        initial_state,
        config={
            "configurable": {"thread_id": thread_id},
            "recursion_limit": recursion_limit,
        },
    )

    v_cmp = final_state.get("vendor_comparison")
    eligibility_summary = {
        "eligible_vendor_ids": v_cmp.eligible_vendor_ids if v_cmp else [],
        "disqualified_vendor_ids": v_cmp.disqualified_vendor_ids if v_cmp else [],
        "manual_review_vendor_ids": v_cmp.manual_review_vendor_ids if v_cmp else [],
    }

    logger.info(
        "Procurement workflow finished thread_id=%s status=%s steps=%d",
        thread_id,
        final_state.get("workflow_status"),
        len(final_state.get("agent_trace") or []),
    )

    return ProcurementWorkflowResponse(
        thread_id=thread_id,
        workflow_status=final_state.get("workflow_status") or "FAILED",
        parsed_requirements=final_state.get("parsed_requirements"),
        vendor_comparison=v_cmp,
        cost_breakdown=final_state.get("cost_breakdown") or [],
        policy_evidence=final_state.get("policy_evidence"),
        vendor_scores=final_state.get("vendor_evaluations") or [],
        eligibility_results=eligibility_summary,
        recommendation=final_state.get("decision"),
        explanation=final_state.get("explanation") or "",
        warnings=final_state.get("warnings") or [],
        agent_execution_summary=final_state.get("agent_trace") or [],
    )
