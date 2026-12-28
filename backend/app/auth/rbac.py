"""Centralized Role-Based Access Control (RBAC) and ownership dependencies."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.security import AuthError, decode_access_token
from app.database.session import get_db
from app.models.users import User

bearer_scheme = HTTPBearer(auto_error=False)

VALID_ROLES = {"admin", "procurement_manager", "requester", "approver"}

# Map legacy synthetic roles to canonical Phase 11 roles
ROLE_ALIASES: dict[str, str] = {
    "admin": "admin",
    "procurement_manager": "procurement_manager",
    "procurement_officer": "procurement_manager",
    "project_manager": "procurement_manager",
    "requester": "requester",
    "site_engineer": "requester",
    "approver": "approver",
    "finance_approver": "approver",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "users:manage",
        "policies:ingest",
        "policies:read",
        "procurement:analyze",
        "procurement:read_all",
        "procurement:read_own",
        "procurement:create_request",
        "quotations:upload_own",
        "quotations:read_all",
        "quotations:read_own",
        "decisions:review",
        "dashboard:read",
        "tools:read",
    },
    "procurement_manager": {
        "policies:read",
        "procurement:analyze",
        "procurement:read_all",
        "procurement:read_own",
        "procurement:create_request",
        "quotations:upload_own",
        "quotations:read_all",
        "quotations:read_own",
        "dashboard:read",
        "tools:read",
    },
    "requester": {
        "policies:read",
        "procurement:analyze",
        "procurement:read_own",
        "procurement:create_request",
        "quotations:upload_own",
        "quotations:read_own",
        "dashboard:read",
        "tools:read",
    },
    "approver": {
        "policies:read",
        "procurement:read_all",
        "procurement:read_own",
        "decisions:review",
        "dashboard:read",
        "tools:read",
    },
}


def normalize_role(role: str) -> str:
    """Resolve canonical RBAC role name."""
    return ROLE_ALIASES.get(role.strip().lower(), "")


def get_permissions_for_role(role: str) -> set[str]:
    """Return granted permission strings for a role (deny by default)."""
    canonical = normalize_role(role)
    return ROLE_PERMISSIONS.get(canonical, set())


def has_permission(user: User, permission: str) -> bool:
    """Return True if active user holds the requested permission."""
    return user.is_active and permission in get_permissions_for_role(user.role)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate Bearer JWT and return active PostgreSQL User."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(str(payload["sub"]))
    except (AuthError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or does not exist.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_permission(permission: str) -> Callable[..., User]:
    """FastAPI dependency enforcing server-side RBAC permission (deny by default)."""

    def _dependency(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not has_permission(current_user, permission):
            record_audit_event(
                db,
                actor_user_id=current_user.id,
                entity_type="authorization",
                entity_id=request.url.path,
                action="unauthorized_access",
                metadata={
                    "required_permission": permission,
                    "user_role": current_user.role,
                    "method": request.method,
                },
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return _dependency


def assert_owner_or_permission(
    *,
    user: User,
    owner_user_id: int,
    read_all_permission: str,
    db: Session,
    resource_type: str,
    resource_id: str,
) -> None:
    """Enforce resource-level ownership unless user holds read_all_permission."""
    if user.id == owner_user_id or has_permission(user, read_all_permission):
        return

    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type=resource_type,
        entity_id=resource_id,
        action="unauthorized_resource_access",
        metadata={"owner_user_id": owner_user_id, "user_role": user.role},
    )
    db.commit()
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: you do not own this resource.",
    )
