"""Generator for synthetic construction projects across Indian cities."""

from datetime import timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.projects import Project
from app.models.users import User
from data.generators.config import INDIAN_LOCATIONS, REFERENCE_DATE

PROJECT_TYPES = [
    "residential_highrise",
    "commercial_complex",
    "metro_infrastructure",
    "industrial_warehouse",
    "highway_flyover",
    "hospital_campus",
]

PROJECT_PREFIXES = [
    "Sahyadri Crest",
    "Deccan Gateway",
    "Konkan Logistics Park",
    "Western Corridor Phase",
    "Indrayani Tech Hub",
    "Godavari Residency",
    "Vindhya Metro Depot",
    "Narmada Civic Center",
    "Mula-Mutha Bridge",
    "Satpura Industrial Estate",
]


def generate_projects(
    session: Session,
    count: int,
    users: list[User],
    rng: np.random.Generator,
) -> list[Project]:
    """Generate deterministic synthetic construction projects."""
    managers = [u for u in users if u.role == "project_manager"] or users
    cities = [f"{loc[0]}, {loc[1]}" for loc in INDIAN_LOCATIONS]
    weights = np.array([loc[3] for loc in INDIAN_LOCATIONS], dtype=float)
    weights /= weights.sum()

    projects: list[Project] = []
    for idx in range(count):
        location = str(cities[int(rng.choice(len(cities), p=weights))])
        start_date = REFERENCE_DATE - timedelta(days=int(rng.integers(60, 400)))
        duration_days = int(rng.integers(240, 900))
        target_end_date = start_date + timedelta(days=duration_days)
        budget = Decimal(str(int(rng.integers(15, 250)) * 1000000))
        manager = managers[idx % len(managers)]

        base_name = PROJECT_PREFIXES[idx % len(PROJECT_PREFIXES)]
        projects.append(
            Project(
                project_code=f"PRJ-{idx + 1:04d}",
                name=f"{base_name} #{idx + 1}",
                location=location,
                project_type=PROJECT_TYPES[idx % len(PROJECT_TYPES)],
                status="active" if idx < max(1, int(count * 0.9)) else "planning",
                start_date=start_date,
                target_end_date=target_end_date,
                budget_amount=budget,
                currency="INR",
                manager_id=manager.id,
            )
        )

    session.add_all(projects)
    session.flush()
    return projects
