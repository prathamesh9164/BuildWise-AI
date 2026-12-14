"""Tests for database connectivity, health endpoint, and 22-table creation."""

from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.database.session import check_database_connection
from app.main import app

EXPECTED_TABLES = {
    "users",
    "projects",
    "material_categories",
    "materials",
    "vendors",
    "vendor_documents",
    "procurement_requests",
    "procurement_request_items",
    "quotations",
    "quotation_items",
    "purchase_orders",
    "purchase_order_items",
    "deliveries",
    "delivery_items",
    "quality_inspections",
    "material_price_history",
    "vendor_performance_snapshots",
    "procurement_policies",
    "policy_chunks",
    "procurement_decisions",
    "decision_vendor_evaluations",
    "audit_logs",
}


def test_database_connectivity(db_session: Session) -> None:
    """Verify the PostgreSQL test session executes queries."""
    assert db_session.scalar(text("SELECT 1")) == 1
    assert check_database_connection() is True


def test_health_endpoint() -> None:
    """Verify /health reports connected status without leaking credentials."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body == {"status": "ok", "database": "connected"}
    assert "password" not in str(body).lower()


def test_all_22_tables_created(test_engine: Engine) -> None:
    """Verify all 22 required tables are created in PostgreSQL."""
    inspector = inspect(test_engine)
    actual_tables = set(inspector.get_table_names())
    assert len(EXPECTED_TABLES) == 22
    assert EXPECTED_TABLES.issubset(actual_tables)
