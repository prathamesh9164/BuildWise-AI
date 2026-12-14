# BuildWise AI — MCP Server Documentation

## 1. What MCP Is and Why BuildWise Uses It
The **Model Context Protocol (MCP)** is an open standard for connecting AI assistants, desktop clients, and external orchestrators to domain tools and data sources through a uniform JSON-RPC protocol. BuildWise AI exposes its deterministic procurement calculators, quotation comparators, Qdrant policy RAG, and LangGraph workflow over MCP so external MCP-compatible clients can inspect and analyze procurement requests safely without duplicating business logic or bypassing safeguards.

## 2. MCP Client-Server Architecture
- **MCP Server (`app.mcp_server`)**: Standalone process exposing 7 typed procurement tools via `MCPServer` (MCP Python SDK v2.3.0).
- **MCP Client**: Any MCP-compatible desktop or programmatic client connecting over **STDIO** (local subprocess) or **Streamable HTTP** (auth-guarded remote HTTP).
- **Backend Reuse**: Every MCP tool delegates directly to Phase 5 deterministic tools, Phase 6 Qdrant + PostgreSQL policy retrieval, and Phase 7 `run_procurement_workflow`.

## 3. How MCPServer Exposes Procurement Tools
`create_mcp_server()` in `backend/app/mcp_server/server.py` registers each tool with `@mcp.tool(name=..., description=...)` and Pydantic v2 input models. The SDK automatically generates JSON Schema definitions for `tools/list` discovery and validates incoming arguments before invoking `BuildWiseMCPToolset`.

## 4. LangChain Tools vs. MCP Tools
- **LangChain Tools (`app/agents/langchain_tools.py`)**: Internal `StructuredTool` wrappers bound to an active SQLAlchemy `Session` inside the FastAPI/LangGraph runtime.
- **MCP Tools (`app/mcp_server/tools.py`)**: External protocol-facing interfaces managing their own `SessionLocal` lifecycle and sanitized error boundaries (`MCPToolError`) for outside clients.

## 5. LangGraph Workflow vs. MCP Server
- **LangGraph Workflow (`app/agents/workflow.py`)**: Stateful multi-agent orchestration (`Supervisor -> Requirement -> Quotation -> Compliance -> Vendor Evaluation -> Decision`).
- **MCP Server**: Protocol adapter. It does not replace LangGraph or FastAPI REST endpoints; instead, it exposes both the granular tools and `analyze_procurement_request` (which calls `run_procurement_workflow`).

## 6. Available MCP Tools and Schemas
| Tool Name | Input Schema | Underlying Service |
| :--- | :--- | :--- |
| `calculate_total_cost` | `CostCalculationInput` | `app.tools.cost_calculator.calculate_total_cost` |
| `compare_vendor_quotes` | `CompareVendorQuotesInput` | `app.tools.comparison_tools.compare_vendor_quotes` |
| `validate_specifications` | `ValidateSpecificationsInput` | `app.tools.specification_tools.validate_specifications` |
| `check_procurement_policy` | `CheckProcurementPolicyInput` | `app.tools.policy_tools.check_procurement_policy` |
| `evaluate_vendor` | `EvaluateVendorInput` | `app.tools.vendor_tools.evaluate_vendor` |
| `search_procurement_policies` | `MCPSearchPoliciesInput` | `app.services.policy_rag.retrieval.retrieve_policies` |
| `analyze_procurement_request` | `ProcurementAnalyzeRequest` | `app.agents.workflow.run_procurement_workflow` |

## 7. Starting the MCP Server Locally
From the `backend/` directory:
```powershell
# Local STDIO transport (default, recommended for desktop clients)
.\.venv\Scripts\python.exe -m app.mcp_server.server --transport stdio
```

For authenticated Streamable HTTP (requires `MCP_AUTH_TOKEN` >= 16 chars):
```powershell
$env:MCP_AUTH_TOKEN="replace-with-strong-32-char-secret-token"
.\.venv\Scripts\python.exe -m app.mcp_server.server --transport streamable-http --host 127.0.0.1 --port 8001
```

## 8. Sample MCP Client Configuration (Placeholders Only)
```json
{
  "mcpServers": {
    "buildwise-procurement": {
      "command": "<PATH_TO_REPO>/backend/.venv/Scripts/python.exe",
      "args": ["-m", "app.mcp_server.server", "--transport", "stdio"],
      "cwd": "<PATH_TO_REPO>/backend",
      "env": {
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": "5432",
        "POSTGRES_DB": "buildwise_ai",
        "POSTGRES_USER": "<DB_USER>",
        "POSTGRES_PASSWORD": "<DB_PASSWORD>",
        "QDRANT_HOST": "localhost",
        "QDRANT_PORT": "6333",
        "LLM_PROVIDER": "groq",
        "GROQ_API_KEY": "<OPTIONAL_GROQ_API_KEY>"
      }
    }
  }
}
```

## 9. Example Tool Invocation & Response
**Request (`calculate_total_cost`)**:
```json
{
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
        "gst_rate": "18"
      }
    ]
  }
}
```
**Response**:
```json
{
  "currency": "INR",
  "tax_mode": "exclusive",
  "subtotal_pretax": "41000.00",
  "total_discount": "0.00",
  "total_gst": "7380.00",
  "freight": "1500.00",
  "packaging": "0.00",
  "additional_charges": "0.00",
  "grand_total": "49880.00"
}
```

## 10. Security Limitations & Remote Deployment Considerations
- **No Unauthenticated Remote Access**: `create_authenticated_streamable_http_app` enforces `Authorization: Bearer <MCP_AUTH_TOKEN>` via constant-time `hmac.compare_digest`. Never expose an unauthenticated Streamable HTTP endpoint.
- **No Auto-PO / Approval**: All tools are read-only with respect to official procurement transactions; `analyze_procurement_request` always returns `auto_po_created=False`.
- **Sanitized Errors**: `map_exception_to_mcp_error` strips internal stack traces, file paths, and database/API credentials before returning errors to MCP clients.
