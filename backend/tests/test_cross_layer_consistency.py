"""Cross-layer consistency verification across Tools, LangGraph, and MCP."""

from datetime import date
from decimal import Decimal
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.schemas import ProcurementAnalyzeRequest
from app.agents.workflow import run_procurement_workflow
from app.mcp_server.schemas import (
    CheckProcurementPolicyInput,
    CompareVendorQuotesInput,
    EvaluateVendorInput,
    ValidateSpecificationsInput,
)
from app.mcp_server.server import create_mcp_server
from app.mcp_server.tools import BuildWiseMCPToolset
from app.models import ProcurementRequest, Quotation
from app.services.policy_rag.qdrant_store import get_qdrant_client
from app.tools.comparison_tools import compare_vendor_quotes
from app.tools.cost_calculator import calculate_total_cost
from app.tools.policy_tools import check_procurement_policy
from app.tools.schemas import CostCalculationInput, CostLineItemInput
from app.tools.specification_tools import validate_specifications
from app.tools.vendor_tools import evaluate_vendor


class _NonClosingProxy:
    def __init__(self, session: Session) -> None:
        self._session = session

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)

    def close(self) -> None:
        return None


def test_cross_layer_consistency_across_tools_langgraph_and_mcp(
    db_session: Session,
) -> None:
    """Verify identical outputs across Phase 5 tools, LangGraph, and MCP on PR #1."""
    # Use the actual synthetic dataset seeded in local dev DB if available, or skip gracefully
    # Here we test against the isolated test DB by seeding 1 PR + 1 quote
    from tests.test_mcp_server import _seed_mcp_procurement_data

    ids = _seed_mcp_procurement_data(db_session)
    pr_id = ids["pr_id"]
    quote_id = ids["quote_id"]
    vendor_id = ids["vendor_id"]
    eval_date = date(2026, 6, 15)

    # 1. Phase 5 direct tools
    cmp_direct = compare_vendor_quotes(
        CompareVendorQuotesInput(procurement_request_id=pr_id, as_of_date=eval_date),
        session=db_session,
    )
    spec_direct = validate_specifications(
        ValidateSpecificationsInput(quotation_id=quote_id),
        session=db_session,
    )
    ev_direct = evaluate_vendor(
        EvaluateVendorInput(
            vendor_id=vendor_id,
            procurement_request_id=pr_id,
            quotation_id=quote_id,
            as_of_date=eval_date,
        ),
        session=db_session,
    )
    cost_direct = calculate_total_cost(
        CostCalculationInput(
            line_items=[
                CostLineItemInput(
                    line_number=1,
                    quantity=Decimal("100.000"),
                    unit_price=Decimal("410.00"),
                )
            ]
        )
    )

    # 2. MCP toolset
    mcp_toolset = BuildWiseMCPToolset(
        session_factory=lambda: _NonClosingProxy(db_session),  # type: ignore[return-value]
        qdrant_factory=get_qdrant_client,
    )
    cmp_mcp = mcp_toolset.compare_vendor_quotes(
        CompareVendorQuotesInput(procurement_request_id=pr_id, as_of_date=eval_date)
    )
    spec_mcp = mcp_toolset.validate_specifications(
        ValidateSpecificationsInput(quotation_id=quote_id)
    )
    ev_mcp = mcp_toolset.evaluate_vendor(
        EvaluateVendorInput(
            vendor_id=vendor_id,
            procurement_request_id=pr_id,
            quotation_id=quote_id,
            as_of_date=eval_date,
        )
    )

    assert cmp_mcp["eligible_count"] == cmp_direct.eligible_count
    assert cmp_mcp["quotations"][0]["total_landed_cost"] == str(
        cmp_direct.quotations[0].total_landed_cost
    )
    assert spec_mcp["overall_status"] == spec_direct.overall_status
    assert ev_mcp["final_weighted_score"] == str(ev_direct.final_weighted_score)
    assert cost_direct.grand_total == Decimal("41000.00")

    # 3. LangGraph workflow
    wf_res = run_procurement_workflow(
        ProcurementAnalyzeRequest(
            natural_language_request="Analyze procurement request",
            procurement_request_id=pr_id,
            as_of_date=eval_date,
        ),
        session=db_session,
        qdrant_client=get_qdrant_client(),
    )
    assert wf_res.vendor_scores[0].evaluation.final_weighted_score == ev_direct.final_weighted_score
    assert wf_res.recommendation is not None
    assert wf_res.recommendation.auto_po_created is False
