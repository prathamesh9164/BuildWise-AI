"""Shared configuration, deterministic RNG helpers, and synthetic Indian geo data."""

from dataclasses import dataclass
from datetime import date

from faker import Faker
import numpy as np


@dataclass(frozen=True)
class DatasetTargets:
    """Target record counts for synthetic dataset generation."""

    users: int = 12
    vendors: int = 30
    materials: int = 30
    projects: int = 10
    procurement_requests: int = 100
    quotations: int = 300
    purchase_orders: int = 50
    deliveries: int = 50
    quality_inspections: int = 50
    price_history: int = 1000
    policies: int = 10


SMALL_TARGETS = DatasetTargets()

FULL_SCALE_TARGETS = DatasetTargets(
    users=40,
    vendors=500,
    materials=150,
    projects=100,
    procurement_requests=10000,
    quotations=30000,
    purchase_orders=8000,
    deliveries=8000,
    quality_inspections=8000,
    price_history=50000,
    policies=30,
)

# Reference date for deterministic generation
REFERENCE_DATE = date(2026, 6, 15)

# Indian cities and states with Maharashtra prominently represented (~55% weight)
INDIAN_LOCATIONS: list[tuple[str, str, float, float]] = [
    # (city, state, regional_price_factor, selection_weight)
    ("Mumbai", "Maharashtra", 1.08, 0.18),
    ("Pune", "Maharashtra", 1.03, 0.16),
    ("Nagpur", "Maharashtra", 0.97, 0.09),
    ("Nashik", "Maharashtra", 0.99, 0.07),
    ("Thane", "Maharashtra", 1.06, 0.06),
    ("Bengaluru", "Karnataka", 1.04, 0.10),
    ("Hyderabad", "Telangana", 1.00, 0.08),
    ("Ahmedabad", "Gujarat", 0.96, 0.08),
    ("Chennai", "Tamil Nadu", 1.01, 0.07),
    ("Gurugram", "Haryana", 1.05, 0.06),
    ("Jaipur", "Rajasthan", 0.95, 0.05),
]

SYNTHETIC_STATE_PREFIXES: dict[str, str] = {
    "Maharashtra": "27",
    "Karnataka": "29",
    "Telangana": "36",
    "Gujarat": "24",
    "Tamil Nadu": "33",
    "Haryana": "06",
    "Rajasthan": "08",
}


def make_rng(seed: int) -> tuple[Faker, np.random.Generator]:
    """Create deterministically seeded Faker and NumPy RNG instances."""
    faker = Faker("en_IN")
    faker.seed_instance(seed)
    rng = np.random.default_rng(seed)
    return faker, rng
