"""Pytest configuration with isolated PostgreSQL test database and savepoints."""

from collections.abc import Generator
import os
from urllib.parse import urlparse

import pytest

# Isolate pytest from remote production DATABASE_URL / QDRANT_URL / STORAGE_PROVIDER in .env
os.environ.pop("DATABASE_URL", None)
os.environ.pop("DATABASE_URL_OVERRIDE", None)
os.environ.pop("QDRANT_URL", None)
os.environ.pop("QDRANT_API_KEY", None)
os.environ.pop("STORAGE_PROVIDER", None)
os.environ.pop("STORAGE_BACKEND", None)
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.config import get_settings
from app.database.base import Base


def _resolve_test_database_url() -> str:
    """Resolve an isolated test database URL, never targeting a non-test DB."""
    settings = get_settings()
    if settings.test_database_url:
        url = make_url(settings.test_database_url)
    else:
        url = make_url(settings.database_url)
        db_name = url.database or "buildwise_ai"
        test_db_name = db_name if "test" in db_name.lower() else f"{db_name}_test"
        url = url.set(database=test_db_name)

    if not url.database or "test" not in url.database.lower():
        raise RuntimeError(
            f"Refusing to run tests against non-test database: {url.database!r}"
        )
    return url.render_as_string(hide_password=False)


def _ensure_test_database_exists(test_url_str: str) -> None:
    """Create the isolated test database if it does not already exist."""
    url = make_url(test_url_str)
    target_db = url.database
    admin_url = url.set(database="postgres")
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": target_db},
            )
            if not exists:
                safe_name = target_db.replace('"', '""')
                conn.execute(text(f'CREATE DATABASE "{safe_name}"'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _isolate_local_qdrant_for_tests() -> None:
    """Ensure automated tests target local test DB/Qdrant/storage rather than remote .env URLs."""
    settings = get_settings()
    settings.database_url_override = None
    settings.qdrant_url = None
    settings.qdrant_api_key = None
    settings.storage_backend = "local"


@pytest.fixture(scope="session")
def test_engine() -> Generator[Engine, None, None]:
    """Create a clean schema in the isolated test database for the test session."""
    test_url = _resolve_test_database_url()
    _ensure_test_database_exists(test_url)
    engine = create_engine(test_url, pool_pre_ping=True)

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Provide a transaction-isolated SQLAlchemy session rolled back after each test."""
    connection = test_engine.connect()
    transaction = connection.begin()
    testing_session_factory = sessionmaker(
        bind=connection,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    session = testing_session_factory()

    @event.listens_for(session, "after_transaction_end")
    def restart_savepoint(sess: Session, trans) -> None:  # type: ignore[no-untyped-def]
        if trans.nested and not trans._parent.nested:
            sess.begin_nested()

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
