"""Structured error handling for BuildWise AI MCP tools (never leaks secrets or traces)."""

import logging

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.llm.provider import LLMConfigurationError
from app.tools.exceptions import ToolDatabaseError, ToolInputError, ToolNotFoundError

logger = logging.getLogger(__name__)


class MCPToolError(RuntimeError):
    """Sanitized, structured error raised to MCP clients on tool failure."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


def map_exception_to_mcp_error(exc: Exception, tool_name: str) -> MCPToolError:
    """Convert internal exceptions into safe, structured MCPToolError instances."""
    if isinstance(exc, MCPToolError):
        return exc
    if isinstance(exc, (ToolInputError, ValidationError, ValueError)):
        return MCPToolError("INVALID_INPUT", f"Invalid input for {tool_name}: {exc}")
    if isinstance(exc, ToolNotFoundError):
        return MCPToolError("NOT_FOUND", str(exc))
    if isinstance(exc, (ToolDatabaseError, SQLAlchemyError)):
        logger.warning("Database error in MCP tool %s: %s", tool_name, type(exc).__name__)
        return MCPToolError(
            "DATABASE_ERROR",
            f"Database operation failed while executing {tool_name}.",
        )
    if isinstance(exc, LLMConfigurationError):
        return MCPToolError("LLM_CONFIGURATION_ERROR", str(exc))
    if "HTTPException" in type(exc).__name__:
        status_code = getattr(exc, "status_code", 403)
        detail = getattr(exc, "detail", "Access denied.")
        code = "UNAUTHORIZED" if status_code == 401 else "FORBIDDEN" if status_code == 403 else "TOOL_EXECUTION_ERROR"
        return MCPToolError(code, str(detail))

    logger.warning("Unexpected error in MCP tool %s: %s", tool_name, type(exc).__name__)
    return MCPToolError(
        "TOOL_EXECUTION_ERROR",
        f"Failed to execute {tool_name} ({type(exc).__name__}).",
    )
