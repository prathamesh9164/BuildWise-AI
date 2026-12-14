"""Generator for synthetic historical material price observations."""

from datetime import timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.analytics import MaterialPriceHistory
from app.models.materials import Material
from app.models.vendors import Vendor
from data.generators.config import INDIAN_LOCATIONS, REFERENCE_DATE

CITY_PRICE_FACTORS: dict[str, float] = {
    city: factor for city, _, factor, _ in INDIAN_LOCATIONS
}


def generate_price_history(
    session: Session,
    count: int,
    materials: list[Material],
    vendors: list[Vendor],
    vendor_tiers: dict[int, str],
    rng: np.random.Generator,
) -> list[MaterialPriceHistory]:
    """Generate `count` synthetic historical price records with trends and regional variance."""
    # Pre-assign deterministic vendor-level pricing bias
    vendor_bias: dict[int, float] = {}
    for vendor in vendors:
        tier = vendor_tiers.get(vendor.id, "standard")
        if tier == "reliable_high_quality":
            vendor_bias[vendor.id] = float(rng.uniform(1.00, 1.06))
        elif tier == "standard":
            vendor_bias[vendor.id] = float(rng.uniform(0.96, 1.03))
        else:
            vendor_bias[vendor.id] = float(rng.uniform(0.88, 0.97))

    lookback_days = 365
    records: list[MaterialPriceHistory] = []
    source_types = ["quotation", "purchase_order", "market_index"]

    for idx in range(count):
        material = materials[idx % len(materials)]
        vendor = vendors[(idx * 3 + idx // len(materials)) % len(vendors)]
        base_price = float(material.standard_unit_price or Decimal("500.00"))

        days_ago = int(rng.integers(1, lookback_days + 1))
        effective_date = REFERENCE_DATE - timedelta(days=days_ago)

        # Gradual upward drift (~6% annualized) + seasonal/market noise + occasional spike
        progress = (lookback_days - days_ago) / lookback_days
        trend_factor = 0.96 + 0.08 * progress
        noise = float(rng.normal(1.0, 0.025))
        spike = float(rng.uniform(1.08, 1.16)) if rng.random() < 0.04 else 1.0
        city_factor = CITY_PRICE_FACTORS.get(vendor.city or "Pune", 1.0)
        v_bias = vendor_bias.get(vendor.id, 1.0)

        observed_price = max(
            1.0, base_price * trend_factor * noise * spike * city_factor * v_bias
        )
        records.append(
            MaterialPriceHistory(
                material_id=material.id,
                vendor_id=vendor.id,
                effective_date=effective_date,
                unit_price=Decimal(str(round(observed_price, 2))),
                currency="INR",
                source_type=source_types[idx % len(source_types)],
                source_reference_id=None,
            )
        )

    session.add_all(records)
    session.flush()
    return records
