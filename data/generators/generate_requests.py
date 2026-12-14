"""Generator for synthetic procurement requests and line items."""

from datetime import timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.materials import Material
from app.models.procurement import ProcurementRequest, ProcurementRequestItem
from app.models.projects import Project
from app.models.users import User
from data.generators.config import REFERENCE_DATE

PRIORITIES = ["low", "medium", "high", "urgent"]
PR_STATUSES = ["submitted", "rfq_open", "under_evaluation", "approved", "ordered"]


def generate_requests(
    session: Session,
    count: int,
    projects: list[Project],
    materials: list[Material],
    users: list[User],
    rng: np.random.Generator,
) -> list[ProcurementRequest]:
    """Generate synthetic procurement requests and 2-5 line items per request."""
    requesters = [
        u for u in users if u.role in {"procurement_officer", "site_engineer", "project_manager"}
    ] or users

    requests: list[ProcurementRequest] = []
    # Pre-plan line items per request so estimated_budget matches item estimates
    planned_items: list[list[tuple[Material, Decimal, Decimal]]] = []

    for idx in range(count):
        project = projects[idx % len(projects)]
        requester = requesters[idx % len(requesters)]
        n_items = int(rng.integers(2, 6))
        chosen_indices = rng.choice(len(materials), size=min(n_items, len(materials)), replace=False)

        req_item_tuples: list[tuple[Material, Decimal, Decimal]] = []
        est_total = Decimal("0.00")
        for mat_idx in chosen_indices:
            mat = materials[int(mat_idx)]
            if mat.unit_of_measure in {"mt", "cbm"}:
                qty = Decimal(str(int(rng.integers(5, 80))))
            elif mat.unit_of_measure in {"bag", "sqm", "sheet"}:
                qty = Decimal(str(int(rng.integers(50, 800))))
            else:
                qty = Decimal(str(int(rng.integers(10, 250))))

            est_price = mat.standard_unit_price or Decimal("500.00")
            est_total += (qty * est_price).quantize(Decimal("0.01"))
            req_item_tuples.append((mat, qty, est_price))

        planned_items.append(req_item_tuples)

        # Intentionally tighten budget on ~15% of requests to create over-budget quote scenarios
        budget_factor = Decimal("0.85") if rng.random() < 0.15 else Decimal("1.05")
        estimated_budget = (est_total * budget_factor).quantize(Decimal("0.01"))

        required_by = REFERENCE_DATE + timedelta(days=int(rng.integers(10, 60)))
        priority = str(rng.choice(PRIORITIES, p=[0.15, 0.45, 0.30, 0.10]))
        status = PR_STATUSES[idx % len(PR_STATUSES)]

        requests.append(
            ProcurementRequest(
                request_number=f"PR-2026-{idx + 1:05d}",
                project_id=project.id,
                requester_id=requester.id,
                title=f"{project.name} - Material Batch {idx + 1:03d}",
                description=f"Synthetic site material requisition for {project.location}.",
                priority=priority,
                status=status,
                required_by_date=required_by,
                estimated_budget=estimated_budget,
                currency="INR",
            )
        )

    session.add_all(requests)
    session.flush()

    all_items: list[ProcurementRequestItem] = []
    for pr, item_tuples in zip(requests, planned_items, strict=True):
        for line_no, (mat, qty, est_price) in enumerate(item_tuples, start=1):
            all_items.append(
                ProcurementRequestItem(
                    procurement_request_id=pr.id,
                    material_id=mat.id,
                    line_number=line_no,
                    quantity=qty,
                    unit_of_measure=mat.unit_of_measure,
                    estimated_unit_price=est_price,
                    currency="INR",
                    technical_notes=f"Standard {mat.name} conformance required.",
                    specifications=dict(mat.specifications),
                )
            )

    session.add_all(all_items)
    session.flush()
    return requests
