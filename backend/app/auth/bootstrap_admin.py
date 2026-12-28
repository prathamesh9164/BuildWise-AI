"""One-time environment-guarded initial administrator bootstrap command."""

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.security import hash_password
from app.core.config import get_settings
from app.database.session import engine
from app.models.users import User


def bootstrap_initial_admin(session: Session) -> User:
    """Create the initial admin user once when ALLOW_ADMIN_BOOTSTRAP=true."""
    settings = get_settings()
    if not settings.allow_admin_bootstrap:
        raise RuntimeError(
            "Admin bootstrap is disabled. Set ALLOW_ADMIN_BOOTSTRAP=true temporarily to run."
        )

    email = (settings.bootstrap_admin_email or "").strip().lower()
    password = settings.bootstrap_admin_password or ""
    if not email or len(password) < 12:
        raise ValueError(
            "BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD (>= 12 chars) must be set."
        )

    existing_admin = session.scalar(select(User).where(User.role == "admin"))
    if existing_admin is not None:
        raise RuntimeError(
            "An administrator account already exists. Bootstrap is a one-time setup."
        )

    existing_email = session.scalar(select(User).where(User.email == email))
    if existing_email is not None:
        raise RuntimeError(f"User with email '{email}' already exists.")

    admin = User(
        email=email,
        full_name=settings.bootstrap_admin_name,
        role="admin",
        department="Administration",
        is_active=True,
        password_hash=hash_password(password),
    )
    session.add(admin)
    session.flush()

    record_audit_event(
        session,
        actor_user_id=admin.id,
        entity_type="user",
        entity_id=str(admin.id),
        action="admin_bootstrapped",
        new_state={"email": admin.email, "role": admin.role},
    )
    session.commit()
    return admin


def main() -> int:
    with Session(engine) as session:
        try:
            admin = bootstrap_initial_admin(session)
            print(
                f"Initial admin created: id={admin.id} email={admin.email}. "
                "IMPORTANT: Set ALLOW_ADMIN_BOOTSTRAP=false and clear BOOTSTRAP_ADMIN_PASSWORD now."
            )
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"Bootstrap failed: {exc}", file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
