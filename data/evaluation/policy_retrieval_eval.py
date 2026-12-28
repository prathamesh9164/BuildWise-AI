"""Policy retrieval evaluation dataset (22 queries) and Precision@K / Recall@K / MRR metrics."""

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import sys
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.schemas.policy_rag import PolicySearchRequest
from app.services.policy_rag.qdrant_store import get_qdrant_client
from app.services.policy_rag.retrieval import retrieve_policies


@dataclass(frozen=True)
class EvalCase:
    """Single policy retrieval evaluation query and expected relevant policy codes."""

    query_id: str
    query: str
    expected_policy_codes: list[str]
    mode: str = "current"
    topic: str = ""


EVAL_DATASET: list[EvalCase] = [
    EvalCase("Q01", "How are construction material vendors scored during selection?", ["POL-001"], topic="vendor_selection"),
    EvalCase("Q02", "What is the weighting for price vs quality when choosing a supplier?", ["POL-001"], topic="vendor_selection"),
    EvalCase("Q03", "How many independent quotes are required for purchases above 1 lakh INR?", ["POL-001"], topic="minimum_quotations"),
    EvalCase("Q04", "What happens if a vendor quote exceeds the estimated project budget by more than 10%?", ["POL-002"], topic="budget_approval"),
    EvalCase("Q05", "Who needs to sign off on a budget variance above 10 percent?", ["POL-002"], topic="budget_approval"),
    EvalCase("Q06", "Who can approve a purchase order worth 10 lakh INR?", ["POL-006"], topic="procurement_thresholds"),
    EvalCase("Q07", "When is dual approval from Finance and Head of Procurement needed?", ["POL-006"], topic="procurement_thresholds"),
    EvalCase("Q08", "Are we allowed to split a large requisition into smaller orders to avoid approval limits?", ["POL-006"], topic="procurement_thresholds"),
    EvalCase("Q09", "What compliance documents must active suppliers keep on file?", ["POL-007"], topic="vendor_documentation"),
    EvalCase("Q10", "Can a vendor with an expired trade license receive a PO above 1,00,000 INR?", ["POL-007"], topic="vendor_documentation"),
    EvalCase("Q11", "How quickly must incoming construction materials be inspected on site?", ["POL-003"], topic="material_quality"),
    EvalCase("Q12", "What standards apply to cement, steel, and aggregates deliveries?", ["POL-003"], topic="material_quality"),
    EvalCase("Q13", "Are partial deliveries allowed against a purchase order?", ["POL-004"], topic="delivery_conditions"),
    EvalCase("Q14", "What is the penalty window for late deliveries exceeding 3 days?", ["POL-004"], topic="delivery_conditions"),
    EvalCase("Q15", "What are the standard credit payment terms and advance payment limits?", ["POL-005"], topic="payment_terms"),
    EvalCase("Q16", "When is single-source emergency procurement permitted on a project site?", ["POL-008"], topic="emergency_procurement"),
    EvalCase("Q17", "Within how many business days must emergency POs be audited?", ["POL-008"], topic="emergency_procurement"),
    EvalCase("Q18", "Who pays freight for replacing rejected materials that failed inspection?", ["POL-009"], topic="rejected_materials"),
    EvalCase("Q19", "Can a purchase order be issued against an expired vendor quotation?", ["POL-010"], topic="quotation_validity"),
    EvalCase("Q20", "How should quotations missing line-item specifications or tax breakdowns be handled?", ["POL-010"], topic="quotation_validity"),
    # No-relevant-policy out-of-domain queries
    EvalCase("Q21", "What is the company maternity leave and parental benefits policy for HR?", [], topic="no_relevant_policy"),
    EvalCase("Q22", "How do employees book corporate flights and hotel rooms for travel?", [], topic="no_relevant_policy"),
]


def run_evaluation(
    top_k: int = 3,
    collection_name: str | None = None,
) -> dict[str, object]:
    """Run all 22 evaluation queries and compute Precision@K, Recall@K, MRR, and latency."""
    settings = get_settings()
    target_collection = collection_name or settings.resolved_qdrant_collection()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    client = get_qdrant_client()

    precisions: list[float] = []
    recalls: list[float] = []
    reciprocal_ranks: list[float] = []
    latencies_ms: list[float] = []
    failed_cases: list[dict[str, object]] = []

    try:
        with Session(engine) as session:
            for case in EVAL_DATASET:
                t0 = time.perf_counter()
                resp = retrieve_policies(
                    session=session,
                    qdrant_client=client,
                    request=PolicySearchRequest(
                        query=case.query,
                        top_k=top_k,
                        mode=case.mode,  # type: ignore[arg-type]
                    ),
                    collection_name=target_collection,
                    as_of_date=date(2026, 6, 15),
                )
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                retrieved_codes = [r.policy_code for r in resp.results]
                expected_set = set(case.expected_policy_codes)

                if not expected_set:
                    # Out-of-domain query: should return no relevant evidence
                    ok = not resp.has_relevant_evidence
                    precisions.append(1.0 if ok else 0.0)
                    recalls.append(1.0 if ok else 0.0)
                    reciprocal_ranks.append(1.0 if ok else 0.0)
                    if not ok:
                        failed_cases.append(
                            {
                                "query_id": case.query_id,
                                "query": case.query,
                                "expected": [],
                                "retrieved": retrieved_codes,
                                "scores": [r.relevance_score for r in resp.results],
                            }
                        )
                    continue

                hits_at_k = sum(1 for c in retrieved_codes[:top_k] if c in expected_set)
                unique_hits = len(set(retrieved_codes[:top_k]) & expected_set)
                precisions.append(hits_at_k / min(top_k, max(len(retrieved_codes), 1)))
                recalls.append(unique_hits / len(expected_set))

                rr = 0.0
                for rank, code in enumerate(retrieved_codes[:top_k], start=1):
                    if code in expected_set:
                        rr = 1.0 / rank
                        break
                reciprocal_ranks.append(rr)

                if unique_hits == 0:
                    failed_cases.append(
                        {
                            "query_id": case.query_id,
                            "query": case.query,
                            "expected": case.expected_policy_codes,
                            "retrieved": retrieved_codes,
                            "scores": [r.relevance_score for r in resp.results],
                        }
                    )
    finally:
        engine.dispose()

    n = len(EVAL_DATASET)
    return {
        "collection_name": target_collection,
        "embedding_provider": settings.embedding_provider,
        "total_queries": n,
        "top_k": top_k,
        "precision_at_k": round(sum(precisions) / n, 4),
        "recall_at_k": round(sum(recalls) / n, 4),
        "mrr": round(sum(reciprocal_ranks) / n, 4),
        "avg_latency_ms": round(sum(latencies_ms) / n, 2),
        "failed_cases": failed_cases,
    }


if __name__ == "__main__":
    report = run_evaluation(top_k=3)
    print(json.dumps(report, indent=2))
