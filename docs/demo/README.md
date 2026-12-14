# BuildWise AI — Construction Procurement Intelligence Agent (Institute Demo Package)

> **Synthetic Demonstration Notice**: All vendors, tax IDs, projects, prices, quotations, and policies in this demonstration are synthetic.

## 1. Project Overview & Problem Statement
Construction procurement teams routinely evaluate multi-vendor PDF and Excel quotations against project budgets, technical specifications, historical supplier quality/delivery reliability, and multi-page company procurement policies. Manual evaluation is slow, error-prone, and risks awarding contracts to low-cost suppliers with specification mismatches, expired compliance documents, or poor delivery records.

**BuildWise AI** solves this by combining:
- **Authoritative PostgreSQL 16** (22 relational tables with database-enforced business constraints)
- **Deterministic Financial & Procurement Tools** (Decimal cost math, spec comparison, policy rules, weighted vendor scoring)
- **Document Intelligence** (PyMuPDF + `openpyxl` PDF/Excel extraction with staging and financial mismatch detection)
- **Qdrant Policy RAG** (`BAAI/bge-small-en-v1.5` 384-dim local embeddings verified against PostgreSQL active/effective dates)
- **LangGraph Multi-Agent Workflow** (Supervisor + 5 specialized agents with strict non-binding decision safeguards)
- **MCP Server** (`MCPServer` exposing 7 tools over STDIO and auth-guarded Streamable HTTP)
- **React + TypeScript Dashboard** (interactive procurement intelligence UI)

## 2. System & Agent Architecture

```mermaid
flowchart LR
    UI["React Dashboard (Vite + Tailwind)"] -->|REST JSON| API["FastAPI Backend"]
    MCP_C["External MCP Client"] -->|STDIO / Auth HTTP| MCP["BuildWise MCP Server"]
    API --> LG["LangGraph Supervisor Workflow"]
    MCP --> TOOLS["6 Deterministic Tools + RAG + Workflow"]
    LG --> TOOLS
    TOOLS --> PG[("PostgreSQL 16 (22 Tables)")]
    TOOLS --> QD[("Qdrant (Policy Vectors)")]
    LG -.->|Configurable| LLM["Groq / OpenAI (Optional)"]
```

### LangGraph Multi-Agent Workflow
```mermaid
flowchart TD
    S["START"] --> SUP["Supervisor Agent"]
    SUP --> REQ["Requirement Agent"]
    REQ --> SUP
    SUP -->|"Sufficient"| QUO["Quotation Agent"]
    SUP -->|"Missing Info"| END_C["NEEDS_CLARIFICATION"]
    QUO --> SUP
    SUP --> COM["Compliance Agent (Deterministic + Qdrant RAG)"]
    COM --> SUP
    SUP --> VEN["Vendor Evaluation Agent (35/25/20/10/5/5)"]
    VEN --> SUP
    SUP --> DEC["Decision Agent (No Auto-PO)"]
    DEC --> SUP
    SUP --> END_F["COMPLETED / NEEDS_MANUAL_REVIEW / NO_SUITABLE_VENDOR"]
```

## 3. Database & Synthetic Dataset
- **22 PostgreSQL 16 Tables**: `users`, `projects`, `material_categories`, `materials`, `vendors`, `vendor_documents`, `procurement_requests`, `procurement_request_items`, `quotations`, `quotation_items`, `purchase_orders`, `purchase_order_items`, `deliveries`, `delivery_items`, `quality_inspections`, `material_price_history`, `vendor_performance_snapshots`, `procurement_policies`, `policy_chunks`, `procurement_decisions`, `decision_vendor_evaluations`, `audit_logs`.
- **Synthetic Validation Dataset (`seed=42`)**: 30 vendors, 30 materials across 10 categories, 10 projects, 100 procurement requests, 300 quotations, 50 POs, 50 deliveries, 50 quality inspections, 1,000 historical price records, and 10 fictional policies (21 section chunks in Qdrant).

## 4. Application Screenshots (Live Full-Stack QA)
1. **Dashboard**: [01_dashboard.png](screenshots/01_dashboard.png)
2. **Procurement Analysis & Agent Execution Timeline**: [02_procurement_analysis_result.png](screenshots/02_procurement_analysis_result.png)
3. **Quotation Document Extraction & Validation**: [03_quotation_extraction.png](screenshots/03_quotation_extraction.png)
4. **Vendor Comparison**: [04_vendor_comparison.png](screenshots/04_vendor_comparison.png)
5. **Policy Search (Qdrant RAG)**: [05_policy_search.png](screenshots/05_policy_search.png)
6. **Analysis History**: [06_analysis_history.png](screenshots/06_analysis_history.png)
7. **Mobile Responsive View**: [07_mobile_dashboard.png](screenshots/07_mobile_dashboard.png)

## 5. Local Setup & Launch Instructions
```powershell
# 1. Start PostgreSQL 16 and Qdrant
docker compose up -d

# 2. Start FastAPI Backend
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --port 8000

# 3. Start React Frontend
cd frontend
npm run dev

# 4. (Optional) Launch MCP STDIO Server
cd backend
.\.venv\Scripts\python.exe -m app.mcp_server.server --transport stdio
```

## 6. Known Limitations
- **Persistent Multi-User History**: `Analysis History` in the UI is stored in browser `localStorage`. Persisting workflow runs into `procurement_decisions` + `audit_logs` is deferred until user authentication/RBAC is added.
- **PDF Layout**: Deterministic PDF parsing expects labeled key-value lines and pipe-delimited `ITEM | ...` rows.
- **Dense Retrieval Phrasing**: Dense embeddings (`BAAI/bge-small-en-v1.5`) can miss Indian numbering phrasing (`"10 lakh"` vs `"15,00,000"`).
