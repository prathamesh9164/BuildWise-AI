"""Automated tests for Phase 8 BuildWise AI MCP Server and protocol interaction."""

import asyncio
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Any, Generator
import uuid

from mcp import ClientSession, StdioServerParameters, stdio_client
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.core.config import get_settings
from app.mcp_server.errors import MCPToolError
from app.mcp_server.server import (
    create_authenticated_streamable_http_app,
    create_mcp_server,
)
from app.mcp_server.tools import BuildWiseMCPToolset
from app.models import (
    Material,
    MaterialCategory,
    ProcurementRequest,
    ProcurementRequestItem,
    Project,
    PurchaseOrder,
    Quotation,
    QuotationItem,
    User,
    Vendor,
    VendorDocument,
    VendorPerformanceSnapshot,
)
from app.services.policy_rag.ingestion import ingest_policies
from app.services.policy_rag.qdrant_store import get_qdrant_client

EXPECTED_TOOLS = {
    "calculate_total_cost",
    "compare_vendor_quotes",
    "validate_specifications",
    "check_procurement_policy",
    "evaluate_vendor",
    "search_procurement_policies",
    "analyze_procurement_request",
}


class _NonClosingSessionProxy:
    """Forwards calls to db_session while ignoring close() inside MCP tool calls."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)

    def close(self) -> None:
        return None


@pytest.fixture()
def mcp_qdrant_collection(db_session: Session) -> Generator[str, None, None]:
    """Provision an isolated Qdrant collection with ingested policies."""
    settings = get_settings()
    col_name = f"{settings.qdrant_test_collection}_mcp_{uuid.uuid4().hex[:8]}"
    client = get_qdrant_client()

    if db_session.scalar(select(func.count(User.id))) == 0:
        db_session.add(
            User(
                email="mcp.policy.owner@buildwise-synthetic.local",
                full_name="MCP Policy Owner",
                role="finance_approver",
            )
        )
        db_session.flush()

    ingest_policies(session=db_session, qdrant_client=client, collection_name=col_name)
    try:
        yield col_name
    finally:
        if client.collection_exists(collection_name=col_name):
            client.delete_collection(collection_name=col_name)


def _seed_mcp_procurement_data(session: Session) -> dict[str, int]:
    user = User(
        email=f"mcp.buyer.{uuid.uuid4().hex[:6]}@buildwise-synthetic.local",
        full_name="MCP Buyer",
        role="procurement_officer",
    )
    session.add(user)
    session.flush()

    project = Project(
        project_code=f"PRJ-MCP-{uuid.uuid4().hex[:4]}",
        name="MCP Metro Project",
        location="Pune, Maharashtra",
        project_type="infrastructure",
        manager_id=user.id,
    )
    cat = MaterialCategory(
        code=f"CAT-M-{uuid.uuid4().hex[:4]}", name=f"Cat-M-{uuid.uuid4().hex[:4]}"
    )
    vendor = Vendor(
        vendor_code=f"VND-M-{uuid.uuid4().hex[:4]}",
        legal_name="MCP Synthetic Suppliers Pvt Ltd",
        status="active",
        payment_terms_days=45,
    )
    session.add_all([project, cat, vendor])
    session.flush()

    session.add(
        VendorDocument(
            vendor_id=vendor.id,
            document_type="TRADE_LICENSE",
            document_number=f"TRD-M-{uuid.uuid4().hex[:4]}",
            issue_date=date(2025, 1, 1),
            expiry_date=date(2027, 12, 31),
            verification_status="verified",
        )
    )
    session.add(
        VendorPerformanceSnapshot(
            vendor_id=vendor.id,
            snapshot_date=date(2026, 6, 1),
            on_time_delivery_rate=Decimal("96.00"),
            quality_acceptance_rate=Decimal("97.00"),
            price_competitiveness_score=Decimal("90.00"),
            overall_score=Decimal("94.50"),
            total_orders_evaluated=8,
        )
    )
    mat = Material(
        sku=f"MAT-M-{uuid.uuid4().hex[:4]}",
        name="OPC 53 Grade Cement",
        category_id=cat.id,
        unit_of_measure="bag",
        standard_unit_price=Decimal("410.00"),
        specifications={"grade": "OPC-53", "weight_kg": 50},
    )
    session.add(mat)
    session.flush()

    pr = ProcurementRequest(
        request_number=f"PR-MCP-{uuid.uuid4().hex[:6]}",
        project_id=project.id,
        requester_id=user.id,
        title="MCP Cement Batch",
        required_by_date=date(2026, 7, 15),
        estimated_budget=Decimal("100000.00"),
    )
    session.add(pr)
    session.flush()

    pr_item = ProcurementRequestItem(
        procurement_request_id=pr.id,
        material_id=mat.id,
        line_number=1,
        quantity=Decimal("100.000"),
        unit_of_measure="bag",
        estimated_unit_price=Decimal("410.00"),
        specifications={"grade": "OPC-53", "weight_kg": 50},
    )
    session.add(pr_item)
    session.flush()

    quote = Quotation(
        procurement_request_id=pr.id,
        vendor_id=vendor.id,
        quotation_number=f"QT-MCP-{uuid.uuid4().hex[:6]}",
        quotation_date=date(2026, 6, 1),
        valid_until=date(2026, 6, 30),
        status="submitted",
        subtotal_amount=Decimal("41000.00"),
        total_amount=Decimal("41000.00"),
        delivery_lead_days=5,
        payment_terms="Net 45 days",
    )
    session.add(quote)
    session.flush()

    session.add(
        QuotationItem(
            quotation_id=quote.id,
            procurement_request_id=pr.id,
            procurement_request_item_id=pr_item.id,
            material_id=mat.id,
            quantity=Decimal("100.000"),
            unit_price=Decimal("410.00"),
            line_total=Decimal("41000.00"),
            specifications={"grade": "OPC-53", "weight_kg": 50},
        )
    )
    session.flush()
    return {"pr_id": pr.id, "quote_id": quote.id, "vendor_id": vendor.id}


def test_mcp_server_registers_all_seven_tools() -> None:
    """MCPServer initializes and registers all 7 required procurement tools."""
    server = create_mcp_server()
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert names == EXPECTED_TOOLS


def test_mcp_stdio_protocol_discovery_and_invocation() -> None:
    """Real STDIO MCP client-server handshake discovers tools and invokes calculate_total_cost."""
    backend_dir = str(Path(__file__).resolve().parents[1])

    async def _run_stdio_client() -> tuple[set[str], dict[str, Any]]:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp_server.server", "--transport", "stdio"],
            cwd=backend_dir,
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools_result = await session.list_tools()
                tool_names = {t.name for t in tools_result.tools}

                call_res = await session.call_tool(
                    "calculate_total_cost",
                    arguments={
                        "payload": {
                            "tax_mode": "exclusive",
                            "freight": "1500.00",
                            "currency": "INR",
                            "line_items": [
                                {
                                    "line_number": 1,
                                    "material_name": "OPC 53 Cement",
                                    "quantity": "100",
                                    "unit_price": "410.00",
                                    "gst_rate": "18",
                                }
                            ],
                        }
                    },
                )
                assert not call_res.is_error
                raw_text = call_res.content[0].text  # type: ignore[union-attr]
                return tool_names, json.loads(raw_text)

    tool_names, parsed = asyncio.run(_run_stdio_client())
    assert tool_names == EXPECTED_TOOLS
    assert parsed["grand_total"] == "49880.00"
    assert parsed["total_gst"] == "7380.00"


def test_mcp_tools_reuse_services_and_prevent_auto_po(
    db_session: Session, mcp_qdrant_collection: str
) -> None:
    """All 7 MCP tools execute against isolated DB/Qdrant without creating POs."""
    ids = _seed_mcp_procurement_data(db_session)
    toolset = BuildWiseMCPToolset(
        session_factory=lambda: _NonClosingSessionProxy(db_session),  # type: ignore[return-value]
        qdrant_factory=get_qdrant_client,
        qdrant_collection=mcp_qdrant_collection,
    )
    server = create_mcp_server(toolset)

    # compare_vendor_quotes
    cmp_res = asyncio.run(
        server.call_tool(
            "compare_vendor_quotes",
            {"payload": {"procurement_request_id": ids["pr_id"], "as_of_date": "2026-06-15"}},
        )
    )
    cmp_json = json.loads(cmp_res.content[0].text)  # type: ignore[union-attr]
    assert cmp_json["eligible_count"] == 1

    # validate_specifications
    spec_res = asyncio.run(
        server.call_tool(
            "validate_specifications",
            {"payload": {"quotation_id": ids["quote_id"]}},
        )
    )
    spec_json = json.loads(spec_res.content[0].text)  # type: ignore[union-attr]
    assert spec_json["overall_status"] == "MATCH"

    # check_procurement_policy
    pol_res = asyncio.run(
        server.call_tool(
            "check_procurement_policy",
            {
                "payload": {
                    "procurement_request_id": ids["pr_id"],
                    "quotation_id": ids["quote_id"],
                    "as_of_date": "2026-06-15",
                }
            },
        )
    )
    pol_json = json.loads(pol_res.content[0].text)  # type: ignore[union-attr]
    assert pol_json["evaluation_mode"] == "deterministic_rule_check"

    # evaluate_vendor
    ev_res = asyncio.run(
        server.call_tool(
            "evaluate_vendor",
            {
                "payload": {
                    "vendor_id": ids["vendor_id"],
                    "procurement_request_id": ids["pr_id"],
                    "quotation_id": ids["quote_id"],
                    "as_of_date": "2026-06-15",
                }
            },
        )
    )
    ev_json = json.loads(ev_res.content[0].text)  # type: ignore[union-attr]
    assert ev_json["is_eligible"] is True

    # search_procurement_policies
    rag_res = asyncio.run(
        server.call_tool(
            "search_procurement_policies",
            {
                "payload": {
                    "query": "How many independent quotations are required above 1 lakh INR?",
                    "top_k": 3,
                    "mode": "current",
                    "as_of_date": "2026-06-15",
                }
            },
        )
    )
    rag_json = json.loads(rag_res.content[0].text)  # type: ignore[union-attr]
    assert rag_json["has_relevant_evidence"] is True
    assert any(r["policy_code"] == "POL-001" for r in rag_json["results"])

    # analyze_procurement_request (must NOT create POs)
    po_before = db_session.scalar(select(func.count(PurchaseOrder.id))) or 0
    wf_res = asyncio.run(
        server.call_tool(
            "analyze_procurement_request",
            {
                "payload": {
                    "natural_language_request": "Analyze cement procurement request",
                    "procurement_request_id": ids["pr_id"],
                    "as_of_date": "2026-06-15",
                }
            },
        )
    )
    wf_json = json.loads(wf_res.content[0].text)  # type: ignore[union-attr]
    po_after = db_session.scalar(select(func.count(PurchaseOrder.id))) or 0
    assert wf_json["recommendation"]["auto_po_created"] is False
    assert po_after == po_before


def test_mcp_error_handling_for_invalid_inputs_missing_records_and_outages(
    db_session: Session,
) -> None:
    """Invalid inputs, missing IDs, DB failures, and Qdrant outages return clean errors."""
    toolset = BuildWiseMCPToolset(
        session_factory=lambda: _NonClosingSessionProxy(db_session),  # type: ignore[return-value]
        qdrant_factory=get_qdrant_client,
    )

    # Missing DB record
    with pytest.raises(MCPToolError, match=r"\[NOT_FOUND\]"):
        toolset.evaluate_vendor(
            __import__("app.mcp_server.schemas", fromlist=["EvaluateVendorInput"]).EvaluateVendorInput(
                vendor_id=99999999
            )
        )

    # Invalid policy mode
    with pytest.raises(MCPToolError, match=r"\[INVALID_INPUT\]"):
        toolset.search_procurement_policies(
            __import__("app.mcp_server.schemas", fromlist=["MCPSearchPoliciesInput"]).MCPSearchPoliciesInput(
                query="vendor selection",
                mode="invalid_mode",
            )
        )

    # Simulated DB failure (must not leak credentials)
    def _failing_db() -> Session:
        raise OperationalError("SELECT 1", {}, Exception("postgresql://user:secret@localhost/db"))

    bad_db_toolset = BuildWiseMCPToolset(session_factory=_failing_db)
    with pytest.raises(MCPToolError, match=r"\[DATABASE_ERROR\]") as exc_info:
        bad_db_toolset.evaluate_vendor(
            __import__("app.mcp_server.schemas", fromlist=["EvaluateVendorInput"]).EvaluateVendorInput(
                vendor_id=1
            )
        )
    assert "secret" not in str(exc_info.value)

    # Simulated Qdrant unavailability
    def _failing_qdrant() -> Any:
        raise ConnectionError("Qdrant unreachable")

    bad_qdrant_toolset = BuildWiseMCPToolset(
        session_factory=lambda: _NonClosingSessionProxy(db_session),  # type: ignore[return-value]
        qdrant_factory=_failing_qdrant,
    )
    with pytest.raises(MCPToolError, match=r"\[QDRANT_UNAVAILABLE\]"):
        bad_qdrant_toolset.search_procurement_policies(
            __import__("app.mcp_server.schemas", fromlist=["MCPSearchPoliciesInput"]).MCPSearchPoliciesInput(
                query="vendor selection"
            )
        )


def test_streamable_http_auth_middleware_blocks_anonymous_clients() -> None:
    """Remote Streamable HTTP MCP endpoint rejects unauthenticated requests."""
    asgi_app = create_authenticated_streamable_http_app(
        auth_token="test-strong-bearer-token-123456"
    )
    client = TestClient(asgi_app)
    anon = client.post("/mcp", json={})
    assert anon.status_code == 401

    wrong = client.post(
        "/mcp",
        headers={"Authorization": "Bearer wrong-token"},
        json={},
    )
    assert wrong.status_code == 401
