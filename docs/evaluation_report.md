# BuildWise AI — Procurement Evaluation Report

> **Synthetic Data Disclaimer**: All vendor identities, tax identifiers (`27SYNTH...`), construction projects, historical prices, quotations, and company procurement policies in this evaluation are **100% synthetic and illustrative**. Passing synthetic scenarios demonstrates internal software correctness and safeguard enforcement, not real-world market accuracy or production readiness.

## 1. End-to-End Procurement Scenario Matrix

| # | Scenario | Input Characteristics | Expected Outcome | Actual Outcome | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Multiple valid quotations | 3 compliant quotes within budget, valid dates, matching specs | `COMPLETED`, ranked by weighted score, `auto_po_created=false` | `COMPLETED`, top-quality compliant vendor selected, 0 POs created | PASS |
| 2 | Lowest-price fails specifications | Cheapest quote has `grade="PPC-WRONG"` vs `OPC-53` | Cheapest quote `ineligible`; higher-priced compliant vendor wins | Cheapest disqualified; compliant vendor recommended | PASS |
| 3 | Budget exceeded | Quote `55,000` > `estimated_budget` `40,000` | Quote `ineligible` -> `NO_SUITABLE_VENDOR` | `NO_SUITABLE_VENDOR`, vendor in `disqualified_vendor_ids` | PASS |
| 4 | Incomplete quotation | Missing line items and `delivery_lead_days=None` | `NEEDS_MANUAL_REVIEW` | `NEEDS_MANUAL_REVIEW` | PASS |
| 5 | Expired quotation | `valid_until < as_of_date`, `status="expired"` | Quote `ineligible` -> `NO_SUITABLE_VENDOR` | `NO_SUITABLE_VENDOR`, vendor disqualified | PASS |
| 6 | Insufficient quantity | Quoted `60.000` < requested `100.000` | Flagged shortfall -> `NEEDS_MANUAL_REVIEW` | `NEEDS_MANUAL_REVIEW`, shortfall recorded | PASS |
| 7 | Poor vendor quality history | Vendor A `45%` quality vs Vendor B `99%` quality at equal price | Vendor B ranked above Vendor A | Vendor B recommended | PASS |
| 8 | Missing vendor history | Vendor with zero snapshots/deliveries/inspections | `missing_historical_data` populated, conservative `0.00` score, warning emitted | `missing_historical_data` surfaced, warning emitted, score `< 20` | PASS |
| 9 | Ambiguous requirements | `"Please procure construction stuff soon"` (no material/qty) | Supervisor short-circuits to `NEEDS_CLARIFICATION` | `NEEDS_CLARIFICATION`, downstream agents skipped | PASS |
| 10 | Expired vendor documents | Vendor `TRADE_LICENSE` `verification_status="expired"` | Hard disqualification -> `NO_SUITABLE_VENDOR` | `NO_SUITABLE_VENDOR`, vendor disqualified | PASS |
| 11 | No suitable vendor | All candidate quotes disqualified | `NO_SUITABLE_VENDOR` (valid terminal outcome) | `NO_SUITABLE_VENDOR`, `recommended_vendor_id=None` | PASS |
| 12 | Missing policy evidence | Out-of-domain query / empty Qdrant evidence | `has_relevant_evidence=False`, `requires_human_review=True` | `requires_human_review=True`, warning emitted | PASS |

## 2. Policy Retrieval (RAG) Metrics (Phase 6)
Evaluated on **22 natural-language queries** (`top_k=3`, `BAAI/bge-small-en-v1.5` 384-dim embeddings, Qdrant cosine similarity, threshold `0.62`, authoritative PostgreSQL verification):
- **Precision@3**: `0.6061`
- **Recall@3**: `0.9545` (21/22 queries)
- **MRR**: `0.9318`
- **Out-of-domain rejection**: 2/2 (`Q21`, `Q22`) correctly returned `has_relevant_evidence=False`.
- **Known failure (`Q06`)**: *"Who can approve a purchase order worth 10 lakh INR?"* missed `POL-006` because `POL-006` formats thresholds numerically (`INR 2,50,001 to INR 15,00,000`) rather than `"10 lakh"`. Retrieval metrics measure vector-search relevance on synthetic policies and do **not** prove general legal or policy comprehension.

## 3. Cross-Layer Consistency & Safeguards
- Verified identical `Decimal` landed costs, specification statuses (`MATCH`/`MISMATCH`/`PARTIAL_MATCH`/`UNKNOWN`), eligibility classifications, and weighted scores (`35/25/20/10/5/5`) across Phase 5 direct Python tools, Phase 7 LangGraph workflow, Phase 8 MCP tools, and Phase 9 React UI.
- Verified zero automatic purchase orders (`auto_po_created: false`) and mandatory human-approval-pending indicators across all layers.
