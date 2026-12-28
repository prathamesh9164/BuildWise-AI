"""Immutable security and business audit logging helper."""

from typing import Any

from sqlalchemy.orm import Session

from app.models.audit import AuditLog

SENSITIVE_KEYS = {"password", "password_hash", "token", "refresh_token", "access_token", "api_key", "secret"}


def _sanitize_dict(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in SENSITIVE_KEYS:
            cleaned[k] = "[REDACTED]"
        else:
            cleaned[k] = v
    return cleaned


def record_audit_event(
    session: Session,
    *,
    actor_user_id: int | None,
    entity_type: str,
    entity_id: str,
    action: str,
    previous_state: dict[str, Any] | None = None,
    new_state: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an immutable AuditLog entry without storing secrets or raw documents."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        previous_state=_sanitize_dict(previous_state),
        new_state=_sanitize_dict(new_state),
        metadata_json=_sanitize_dict(metadata) or {},
    )
    session.add(entry)
    session.flush()
    return entry
