"""Structured application logging with automatic secret/token redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

_SENSITIVE_KEY_PATTERNS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "jwt",
    "credential",
)

_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(postgresql(?:\+\w+)?://[^:]+:)[^@]+(@)"),
    re.compile(r"(gsk_[A-Za-z0-9]{8,})"),
    re.compile(r"(sk-[A-Za-z0-9\-_]{8,})"),
)


def redact_sensitive_text(text: str) -> str:
    """Mask bearer tokens, database passwords, and API keys in log strings."""
    sanitized = text
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        if pattern.groups >= 2:
            sanitized = pattern.sub(r"\1***REDACTED***\2", sanitized)
        else:
            sanitized = pattern.sub("***REDACTED***", sanitized)
    return sanitized


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys in structured log payloads."""
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        lowered = key.lower()
        if any(token in lowered for token in _SENSITIVE_KEY_PATTERNS):
            cleaned[key] = "***REDACTED***"
        elif isinstance(value, dict):
            cleaned[key] = redact_mapping(value)
        elif isinstance(value, str):
            cleaned[key] = redact_sensitive_text(value)
        else:
            cleaned[key] = value
    return cleaned


class RedactingJsonFormatter(logging.Formatter):
    """JSON log formatter that strips credentials and formats fields consistently."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(payload, default=str)


class RedactingTextFormatter(logging.Formatter):
    """Human-readable formatter with secret redaction for local development."""

    def format(self, record: logging.LogRecord) -> str:
        rendered = super().format(record)
        return redact_sensitive_text(rendered)


def configure_logging(log_level: str = "INFO", log_format: str = "json") -> None:
    """Configure root logging handler with redaction."""
    root = logging.getLogger()
    level = getattr(logging, log_level.upper(), logging.INFO)
    root.setLevel(level)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    if log_format.lower() == "json":
        handler.setFormatter(RedactingJsonFormatter())
    else:
        handler.setFormatter(
            RedactingTextFormatter(
                fmt="%(asctime)s %(levelname)s [%(name)s] %(message)s"
            )
        )

    root.handlers.clear()
    root.addHandler(handler)
