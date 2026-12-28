"""BuildWise AI MCPServer (MCP SDK v2) with STDIO and auth-guarded Streamable HTTP."""

import argparse
import hmac
import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.security import AuthError, decode_access_token
from app.core.config import get_settings
from app.mcp_server.schemas import (
    CheckProcurementPolicyInput,
    CompareVendorQuotesInput,
    CostCalculationInput,
    EvaluateVendorInput,
    MCPSearchPoliciesInput,
    ProcurementAnalyzeRequest,
    ValidateSpecificationsInput,
)
from app.mcp_server.tools import (
    BuildWiseMCPToolset,
    MCPPrincipal,
    current_mcp_principal,
)


def create_mcp_server(toolset: BuildWiseMCPToolset | None = None) -> MCPServer:
    """Create and configure the BuildWise AI MCPServer with all 7 procurement tools."""
    ts = toolset or BuildWiseMCPToolset()

    mcp = MCPServer(
        name="BuildWise AI Procurement",
        instructions=(
            "Construction procurement intelligence tools backed by PostgreSQL, "
            "Qdrant policy RAG, and LangGraph multi-agent analysis. "
            "Recommendations are advisory only and never auto-create purchase orders."
        ),
        version="1.0.0",
    )

    @mcp.tool(
        name="calculate_total_cost",
        description=(
            "Calculate deterministic landed quotation cost breakdown using Decimal "
            "arithmetic across line items, discounts, GST inclusive/exclusive modes, "
            "freight, packaging, and additional charges."
        ),
    )
    def calculate_total_cost(payload: CostCalculationInput) -> dict[str, Any]:
        return ts.calculate_total_cost(payload)

    @mcp.tool(
        name="compare_vendor_quotes",
        description=(
            "Compare vendor quotations for a procurement request on landed cost, "
            "quantity sufficiency, specifications, validity, delivery timeline, "
            "and budget compliance."
        ),
    )
    def compare_vendor_quotes(payload: CompareVendorQuotesInput) -> dict[str, Any]:
        return ts.compare_vendor_quotes(payload)

    @mcp.tool(
        name="validate_specifications",
        description=(
            "Validate requested material specifications against vendor quotation "
            "attributes, returning MATCH, MISMATCH, PARTIAL_MATCH, or UNKNOWN."
        ),
    )
    def validate_specifications(payload: ValidateSpecificationsInput) -> dict[str, Any]:
        return ts.validate_specifications(payload)

    @mcp.tool(
        name="check_procurement_policy",
        description=(
            "Run deterministic procurement policy rule checks (PASS, FAIL, "
            "REVIEW_REQUIRED) separately from semantic policy RAG."
        ),
    )
    def check_procurement_policy(payload: CheckProcurementPolicyInput) -> dict[str, Any]:
        return ts.check_procurement_policy(payload)

    @mcp.tool(
        name="evaluate_vendor",
        description=(
            "Evaluate vendor historical quality, delivery, price, specs, payment "
            "terms, and reliability with separate hard eligibility checks."
        ),
    )
    def evaluate_vendor(payload: EvaluateVendorInput) -> dict[str, Any]:
        return ts.evaluate_vendor(payload)

    @mcp.tool(
        name="search_procurement_policies",
        description=(
            "Semantically search Qdrant procurement policy chunks verified against "
            "authoritative PostgreSQL status and effective dates."
        ),
    )
    def search_procurement_policies(payload: MCPSearchPoliciesInput) -> dict[str, Any]:
        return ts.search_procurement_policies(payload)

    @mcp.tool(
        name="analyze_procurement_request",
        description=(
            "Run the LangGraph multi-agent procurement workflow to analyze a request "
            "and produce an advisory recommendation (requires human approval, never "
            "creates purchase orders automatically)."
        ),
    )
    def analyze_procurement_request(payload: ProcurementAnalyzeRequest) -> dict[str, Any]:
        return ts.analyze_procurement_request(payload)

    return mcp


class BearerTokenAuthMiddleware:
    """ASGI middleware enforcing Bearer auth on remote Streamable HTTP MCP.

    In production (`require_jwt_only=True`), only per-user JWT access tokens are
    accepted. Shared service tokens (`MCP_AUTH_TOKEN`) are rejected in production
    and are restricted in non-production from bypassing user-level authorization.
    """

    def __init__(
        self,
        app: ASGIApp,
        expected_token: str | None = None,
        *,
        require_jwt_only: bool | None = None,
    ) -> None:
        self.require_jwt_only = (
            get_settings().is_production
            if require_jwt_only is None
            else require_jwt_only
        )
        cleaned = (expected_token or "").strip()
        if not self.require_jwt_only and cleaned and len(cleaned) < 16:
            raise ValueError(
                "MCP_AUTH_TOKEN must be at least 16 characters when configured."
            )
        self.app = app
        self.expected_token = "" if self.require_jwt_only else cleaned

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode("latin-1")
        prefix = "Bearer "
        token = auth_header[len(prefix) :] if auth_header.startswith(prefix) else ""

        if not token:
            resp = JSONResponse(
                status_code=401,
                content={"error": "Unauthorized: valid Bearer token required."},
            )
            await resp(scope, receive, send)
            return

        principal: MCPPrincipal | None = None
        if (
            not self.require_jwt_only
            and self.expected_token
            and hmac.compare_digest(token, self.expected_token)
        ):
            principal = MCPPrincipal(user_id=None, role="service", is_service_token=True)
        else:
            try:
                decoded = decode_access_token(token)
                principal = MCPPrincipal(
                    user_id=int(str(decoded["sub"])),
                    role=str(decoded.get("role", "")),
                    is_service_token=False,
                )
            except (AuthError, ValueError):
                resp = JSONResponse(
                    status_code=401,
                    content={"error": "Unauthorized: invalid or expired Bearer token."},
                )
                await resp(scope, receive, send)
                return

        ctx_token = current_mcp_principal.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            current_mcp_principal.reset(ctx_token)


def create_authenticated_streamable_http_app(
    toolset: BuildWiseMCPToolset | None = None,
    auth_token: str | None = None,
    *,
    require_jwt_only: bool | None = None,
) -> ASGIApp:
    """Build an auth-guarded Streamable HTTP ASGI app for remote MCP clients."""
    token = auth_token if auth_token is not None else os.environ.get("MCP_AUTH_TOKEN", "")
    mcp = create_mcp_server(toolset)
    return BearerTokenAuthMiddleware(
        mcp.streamable_http_app(),
        expected_token=token,
        require_jwt_only=require_jwt_only,
    )


def main() -> None:
    """CLI entrypoint to launch the BuildWise AI MCP server."""
    parser = argparse.ArgumentParser(description="BuildWise AI MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport mode (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp = create_mcp_server()
        mcp.run(transport="stdio")
    else:
        import uvicorn

        app = create_authenticated_streamable_http_app()
        uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
