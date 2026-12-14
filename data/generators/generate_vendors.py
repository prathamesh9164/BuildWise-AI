"""Generator for synthetic construction vendors and compliance documents."""

from datetime import timedelta
from decimal import Decimal

from faker import Faker
import numpy as np
from sqlalchemy.orm import Session

from app.models.vendors import Vendor, VendorDocument
from data.generators.config import (
    INDIAN_LOCATIONS,
    REFERENCE_DATE,
    SYNTHETIC_STATE_PREFIXES,
)

VENDOR_SUFFIXES = [
    "InfraBuild Supplies Pvt Ltd",
    "StructMat Enterprises",
    "BuildCore Materials LLP",
    "Apex Construction Trading Co",
    "Sahyadri Aggregates & Cement",
    "Deccan Steel & Hardware",
    "Western Ghats Builders Supply",
    "Konkan Roofing & Tiles",
]

VENDOR_TIERS = ["reliable_high_quality", "standard", "budget_risky"]


def generate_vendors(
    session: Session,
    count: int,
    faker: Faker,
    rng: np.random.Generator,
) -> tuple[list[Vendor], dict[int, str]]:
    """Generate synthetic vendors and vendor compliance documents.

    Returns the list of persisted Vendor objects and a mapping of
    vendor_id -> reliability tier ('reliable_high_quality', 'standard', 'budget_risky').
    """
    cities = [loc[0] for loc in INDIAN_LOCATIONS]
    states = [loc[1] for loc in INDIAN_LOCATIONS]
    weights = np.array([loc[3] for loc in INDIAN_LOCATIONS], dtype=float)
    weights /= weights.sum()

    vendors: list[Vendor] = []
    tier_by_index: list[str] = []

    for idx in range(count):
        loc_idx = int(rng.choice(len(INDIAN_LOCATIONS), p=weights))
        city = cities[loc_idx]
        state = states[loc_idx]
        state_code = SYNTHETIC_STATE_PREFIXES.get(state, "27")

        # Assign vendor reliability profile (~35% reliable, ~45% standard, ~20% risky)
        tier_roll = float(rng.random())
        if tier_roll < 0.35:
            tier = "reliable_high_quality"
            status = "active"
            payment_days = int(rng.choice([30, 45, 60]))
        elif tier_roll < 0.80:
            tier = "standard"
            status = "active"
            payment_days = int(rng.choice([30, 45]))
        else:
            tier = "budget_risky"
            status = "active" if rng.random() > 0.15 else "on_hold"
            payment_days = int(rng.choice([15, 30]))

        tier_by_index.append(tier)
        suffix = VENDOR_SUFFIXES[idx % len(VENDOR_SUFFIXES)]
        legal_name = f"{faker.last_name()} {suffix} #{idx + 1}"
        # Clearly synthetic tax identifier, never resembling real GSTINs
        tax_id = f"{state_code}SYNTH{idx + 1:05d}Z{idx % 10}"

        vendors.append(
            Vendor(
                vendor_code=f"VND-{idx + 1:04d}",
                legal_name=legal_name,
                trade_name=f"{legal_name.split('#')[0].strip()} ({city})",
                tax_id=tax_id,
                contact_name=faker.name(),
                contact_email=f"sales.vnd{idx + 1:04d}@synthetic-vendor.local",
                contact_phone=f"+91-98000{idx + 10000:05d}",
                city=city,
                state=state,
                country="India",
                status=status,
                payment_terms_days=payment_days,
                credit_limit=Decimal(str(int(rng.integers(5, 50)) * 100000)),
                currency="INR",
                capabilities={
                    "reliability_tier": tier,
                    "regional_hub": state,
                    "fleet_owned": bool(tier == "reliable_high_quality" or rng.random() > 0.5),
                },
            )
        )

    session.add_all(vendors)
    session.flush()

    vendor_tiers: dict[int, str] = {}
    documents: list[VendorDocument] = []

    for idx, vendor in enumerate(vendors):
        tier = tier_by_index[idx]
        vendor_tiers[vendor.id] = tier

        # Scenario: ~20% of vendors (especially risky ones) have expired or incomplete docs
        is_doc_issue = (tier == "budget_risky" and rng.random() < 0.65) or (
            rng.random() < 0.12
        )

        # 1. Synthetic Tax Registration
        issue_date = REFERENCE_DATE - timedelta(days=int(rng.integers(365, 1100)))
        documents.append(
            VendorDocument(
                vendor_id=vendor.id,
                document_type="SYNTHETIC_TAX_REG",
                document_number=f"TAX-SYN-{vendor.id:05d}",
                issue_date=issue_date,
                expiry_date=issue_date + timedelta(days=1825),
                verification_status="pending" if is_doc_issue else "verified",
                file_uri=f"synthetic://docs/vendors/{vendor.vendor_code}/tax_reg.pdf",
                metadata_json={"synthetic": True},
            )
        )

        # 2. Trade License / Quality Cert (omit or expire for incomplete/expired scenario)
        if not (is_doc_issue and rng.random() < 0.45):
            lic_issue = REFERENCE_DATE - timedelta(days=int(rng.integers(400, 900)))
            if is_doc_issue:
                lic_expiry = REFERENCE_DATE - timedelta(days=int(rng.integers(10, 180)))
                ver_status = "expired"
            else:
                lic_expiry = REFERENCE_DATE + timedelta(days=int(rng.integers(90, 730)))
                ver_status = "verified"

            documents.append(
                VendorDocument(
                    vendor_id=vendor.id,
                    document_type="TRADE_LICENSE",
                    document_number=f"TRD-SYN-{vendor.id:05d}",
                    issue_date=lic_issue,
                    expiry_date=lic_expiry,
                    verification_status=ver_status,
                    file_uri=f"synthetic://docs/vendors/{vendor.vendor_code}/trade_lic.pdf",
                    metadata_json={"synthetic": True, "expired": is_doc_issue},
                )
            )

    session.add_all(documents)
    session.flush()
    return vendors, vendor_tiers
