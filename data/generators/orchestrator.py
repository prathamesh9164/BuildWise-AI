"""Central CLI orchestrator for BuildWise AI synthetic dataset generation."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

# Allow running from repository root while importing backend/app
REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.models  # noqa: F401
from app.core.config import get_settings
from app.database.base import Base
from app.models import (
    Delivery,
    Material,
    MaterialPriceHistory,
    ProcurementPolicy,
    ProcurementRequest,
    Project,
    PurchaseOrder,
    QualityInspection,
    Quotation,
    Vendor,
)
from data.generators.config import FULL_SCALE_TARGETS, SMALL_TARGETS, DatasetTargets, make_rng
from data.generators.generate_deliveries import generate_deliveries
from data.generators.generate_materials import generate_materials
from data.generators.generate_policies import generate_policies
from data.generators.generate_price_history import generate_price_history
from data.generators.generate_projects import generate_projects
from data.generators.generate_purchase_orders import generate_purchase_orders
from data.generators.generate_quality_records import generate_quality_records
from data.generators.generate_quotations import generate_quotations
from data.generators.generate_requests import generate_requests
from data.generators.generate_users import generate_users
from data.generators.generate_vendors import generate_vendors
from data.validation.validate_dataset import validate_dataset, write_validation_report


def _guard_non_production_db(db_url: str) -> None:
    """Ensure the orchestrator only targets a local development or test database."""
    url = make_url(db_url)
    host = (url.host or "").lower()
    db_name = (url.database or "").lower()
    if host not in {"localhost", "127.0.0.1", "postgres"}:
        raise RuntimeError(f"Refusing to run against non-local database host: {host!r}")
    if "prod" in db_name:
        raise RuntimeError(f"Refusing to run against production-like database: {db_name!r}")


def _populate_session(session: Session, targets: DatasetTargets, seed: int) -> dict[str, int]:
    """Run all generators in dependency order inside the given SQLAlchemy session."""
    faker, rng = make_rng(seed)

    users = generate_users(session, targets.users, faker, rng)
    vendors, vendor_tiers = generate_vendors(session, targets.vendors, faker, rng)
    materials = generate_materials(session, targets.materials, rng)
    projects = generate_projects(session, targets.projects, users, rng)
    requests = generate_requests(
        session, targets.procurement_requests, projects, materials, users, rng
    )
    quotations = generate_quotations(
        session, targets.quotations, requests, vendors, vendor_tiers, rng
    )
    purchase_orders = generate_purchase_orders(
        session, targets.purchase_orders, quotations, users, rng
    )
    deliveries = generate_deliveries(
        session, targets.deliveries, purchase_orders, users, vendor_tiers, rng
    )
    inspections, snapshots = generate_quality_records(
        session, targets.quality_inspections, deliveries, vendors, users, vendor_tiers, rng
    )
    price_history = generate_price_history(
        session, targets.price_history, materials, vendors, vendor_tiers, rng
    )
    policies = generate_policies(session, users, max_count=targets.policies)

    return {
        "users": len(users),
        "vendors": len(vendors),
        "materials": len(materials),
        "projects": len(projects),
        "procurement_requests": len(requests),
        "quotations": len(quotations),
        "purchase_orders": len(purchase_orders),
        "deliveries": len(deliveries),
        "quality_inspections": len(inspections),
        "vendor_performance_snapshots": len(snapshots),
        "material_price_history": len(price_history),
        "procurement_policies": len(policies),
    }


def _compute_canonical_digest(session: Session) -> str:
    """Compute a deterministic SHA-256 digest of generated business keys and amounts."""
    payload = {
        "vendors": [
            (v.vendor_code, v.legal_name, v.tax_id, v.city, v.state, v.status)
            for v in session.scalars(select(Vendor).order_by(Vendor.vendor_code)).all()
        ],
        "materials": [
            (m.sku, m.name, str(m.standard_unit_price))
            for m in session.scalars(select(Material).order_by(Material.sku)).all()
        ],
        "projects": [
            (p.project_code, p.name, p.location, str(p.budget_amount))
            for p in session.scalars(select(Project).order_by(Project.project_code)).all()
        ],
        "requests": [
            (r.request_number, str(r.estimated_budget), str(r.required_by_date))
            for r in session.scalars(
                select(ProcurementRequest).order_by(ProcurementRequest.request_number)
            ).all()
        ],
        "quotations": [
            (q.quotation_number, str(q.total_amount), str(q.valid_until), q.status)
            for q in session.scalars(
                select(Quotation).order_by(Quotation.quotation_number)
            ).all()
        ],
        "purchase_orders": [
            (po.po_number, str(po.total_amount), str(po.order_date))
            for po in session.scalars(
                select(PurchaseOrder).order_by(PurchaseOrder.po_number)
            ).all()
        ],
        "deliveries": [
            (d.delivery_number, str(d.delivery_date), d.status)
            for d in session.scalars(
                select(Delivery).order_by(Delivery.delivery_number)
            ).all()
        ],
        "inspections": [
            (str(i.inspected_quantity), str(i.accepted_quantity), str(i.rejected_quantity))
            for i in session.scalars(
                select(QualityInspection).order_by(QualityInspection.id)
            ).all()
        ],
        "price_history_count": session.scalar(select(func.count(MaterialPriceHistory.id))) or 0,
        "policies": [
            (p.policy_code, p.version, str(p.effective_from))
            for p in session.scalars(
                select(ProcurementPolicy).order_by(ProcurementPolicy.policy_code)
            ).all()
        ],
    }
    serialized = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def verify_reproducibility(targets: DatasetTargets, seed: int) -> tuple[bool, str, str]:
    """Verify two independent seeded runs in the isolated test DB yield identical digests."""
    settings = get_settings()
    if settings.test_database_url:
        test_url = settings.test_database_url
    else:
        url = make_url(settings.database_url)
        test_url = url.set(database=f"{url.database}_test").render_as_string(hide_password=False)

    _guard_non_production_db(test_url)
    test_engine = create_engine(test_url, pool_pre_ping=True)
    digests: list[str] = []

    try:
        for _ in range(2):
            Base.metadata.drop_all(bind=test_engine)
            Base.metadata.create_all(bind=test_engine)
            with Session(test_engine) as sess:
                _populate_session(sess, targets, seed)
                sess.flush()
                digests.append(_compute_canonical_digest(sess))
                sess.rollback()
    finally:
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()

    return digests[0] == digests[1], digests[0], digests[1]


def main() -> int:
    """CLI entrypoint for synthetic dataset generation and validation."""
    parser = argparse.ArgumentParser(description="BuildWise AI synthetic dataset orchestrator")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic random seed")
    parser.add_argument(
        "--scale",
        choices=["small", "full"],
        default="small",
        help="Dataset scale preset (default: small)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "data" / "generated",
        help="Directory for manifest and validation report outputs",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Only run validation against the current local development database",
    )
    parser.add_argument(
        "--verify-reproducibility",
        action="store_true",
        help="Verify two seeded runs in the isolated test DB produce identical digests",
    )
    args = parser.parse_args()

    targets = SMALL_TARGETS if args.scale == "small" else FULL_SCALE_TARGETS
    settings = get_settings()
    _guard_non_production_db(settings.database_url)

    engine = create_engine(settings.database_url, pool_pre_ping=True)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    try:
        if not args.validate_only:
            with session_factory() as session:
                existing_vendors = session.scalar(select(func.count(Vendor.id))) or 0
                existing_prs = session.scalar(select(func.count(ProcurementRequest.id))) or 0
                if existing_vendors > 0 or existing_prs > 0:
                    print(
                        f"Refusing to insert: local database already contains "
                        f"{existing_vendors} vendors and {existing_prs} procurement requests. "
                        f"Use --validate-only to validate existing data."
                    )
                    return 1

                _populate_session(session, targets, args.seed)
                session.commit()
                print(f"Generated '{args.scale}' synthetic dataset with seed={args.seed}.")

        with session_factory() as session:
            report = validate_dataset(session, targets=targets)
            digest = _compute_canonical_digest(session)

        args.output_dir.mkdir(parents=True, exist_ok=True)
        report_path = args.output_dir / "validation_report.json"
        write_validation_report(report, report_path)

        manifest = {
            "seed": args.seed,
            "scale": args.scale,
            "canonical_sha256": digest,
            "counts": report.counts,
            "scenarios": report.scenarios,
            "validation_passed": report.passed,
        }
        (args.output_dir / "dataset_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )

        print("Validation Report:")
        print(json.dumps(report.to_dict(), indent=2))

        if not report.passed:
            return 1

        if args.verify_reproducibility:
            matched, d1, d2 = verify_reproducibility(targets, args.seed)
            print(f"Reproducibility check: matched={matched} (run1={d1[:16]}..., run2={d2[:16]}...)")
            if not matched:
                return 1

        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
