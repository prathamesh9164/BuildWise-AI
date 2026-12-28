"""PostgreSQL-backed LangGraph checkpointer lifecycle management."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from urllib.parse import quote_plus

from langgraph.checkpoint.postgres import PostgresSaver
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import Settings, get_settings

_checkpointer_initialized: bool = False
_last_checkpointer_error: str | None = None


def reset_checkpointer_status() -> None:
    """Reset lazy checkpointer tracking state (intended for tests)."""
    global _checkpointer_initialized, _last_checkpointer_error
    _checkpointer_initialized = False
    _last_checkpointer_error = None


def get_checkpointer_status(
    *, verify_connection: bool = False, conninfo: str | None = None
) -> dict[str, Any]:
    """Return checkpointer status: 'not_initialized', 'ready', or 'unavailable'.

    By default avoids opening new database connections on every health poll,
    reporting the lazy initialization state unless an error was recorded or
    verify_connection=True is requested.
    """
    global _checkpointer_initialized, _last_checkpointer_error

    if verify_connection:
        dsn = conninfo or _to_libpq_conninfo(get_settings())
        try:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                conn.execute("SELECT 1")
            _last_checkpointer_error = None
            state = "ready" if _checkpointer_initialized else "not_initialized"
            return {
                "status": state,
                "backend": "postgres",
                "initialized": _checkpointer_initialized,
            }
        except Exception as exc:
            _last_checkpointer_error = type(exc).__name__
            return {
                "status": "unavailable",
                "backend": "postgres",
                "initialized": False,
                "error": _last_checkpointer_error,
            }

    if _last_checkpointer_error is not None:
        return {
            "status": "unavailable",
            "backend": "postgres",
            "initialized": False,
            "error": _last_checkpointer_error,
        }
    if _checkpointer_initialized:
        return {
            "status": "ready",
            "backend": "postgres",
            "initialized": True,
        }
    return {
        "status": "not_initialized",
        "backend": "postgres",
        "initialized": False,
    }


def _to_libpq_conninfo(settings: Settings) -> str:
    """Build a psycopg3-compatible PostgreSQL connection string (no +psycopg)."""
    url = settings.database_url
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    if url.startswith("postgresql://"):
        return url
    user = quote_plus(settings.postgres_user)
    password = quote_plus(settings.postgres_password)
    return (
        f"postgresql://{user}:{password}"
        f"@{settings.postgres_host}:{settings.postgres_port}/{settings.postgres_db}"
    )


@contextmanager
def get_postgres_checkpointer(
    conninfo: str | None = None,
) -> Generator[PostgresSaver, None, None]:
    """Yield an initialized PostgresSaver with clean connection-pool teardown."""
    global _checkpointer_initialized, _last_checkpointer_error
    settings = get_settings()
    dsn = conninfo or _to_libpq_conninfo(settings)
    try:
        with ConnectionPool(
            conninfo=dsn,
            min_size=1,
            max_size=5,
            open=True,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        ) as pool:
            checkpointer = PostgresSaver(pool)
            checkpointer.setup()
            _checkpointer_initialized = True
            _last_checkpointer_error = None
            yield checkpointer
    except Exception as exc:
        _checkpointer_initialized = False
        _last_checkpointer_error = type(exc).__name__
        raise
