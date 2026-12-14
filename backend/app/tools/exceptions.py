"""Custom exceptions for deterministic procurement tools."""


class ToolError(Exception):
    """Base exception for procurement tool failures."""


class ToolNotFoundError(ToolError):
    """Raised when a requested database or staging record does not exist."""


class ToolInputError(ToolError, ValueError):
    """Raised when tool input arguments fail validation."""


class ToolDatabaseError(ToolError):
    """Raised when a database query fails unexpectedly."""
