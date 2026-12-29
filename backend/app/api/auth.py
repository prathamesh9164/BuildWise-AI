"""Authentication, refresh-token rotation, and admin user-management endpoints."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.rbac import get_current_user, get_permissions_for_role, require_permission
from app.auth.schemas import (
    LoginRequest,
    ProfileUpdateRequest,
    PublicRegistrationRequest,
    TokenResponse,
    UserCreateRequest,
    UserOut,
    UserRoleUpdateRequest,
)
from app.auth.security import (
    create_access_token,
    generate_csrf_token,
    generate_refresh_token_pair,
    hash_password,
    hash_refresh_token,
    login_rate_limiter,
    postgres_login_rate_limiter,
    registration_rate_limiter,
    verify_password,
)
from app.core.config import get_settings
from app.database.session import get_db
from app.models.auth import RefreshToken
from app.models.users import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

REFRESH_COOKIE_NAME = "buildwise_refresh_token"
CSRF_COOKIE_NAME = "buildwise_csrf_token"


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        department=user.department,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        permissions=sorted(get_permissions_for_role(user.role)),
    )


def _set_auth_cookies(
    response: Response,
    raw_refresh_token: str,
    csrf_token: str,
) -> None:
    settings = get_settings()
    max_age = settings.refresh_token_expire_days * 24 * 60 * 60
    samesite = settings.auth_cookie_samesite.lower()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=samesite,  # type: ignore[arg-type]
        max_age=max_age,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.auth_cookie_secure,
        samesite=samesite,  # type: ignore[arg-type]
        max_age=max_age,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate user with email & password, issuing JWT + rotating refresh cookie."""
    settings = get_settings()
    email = payload.email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{email}"

    if not postgres_login_rate_limiter.is_allowed(
        db,
        rate_key=rate_key,
        email=email,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    ) or not login_rate_limiter.check_and_record(
        rate_key,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait before trying again.",
        )

    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        record_audit_event(
            db,
            actor_user_id=user.id if user else None,
            entity_type="auth",
            entity_id=email,
            action="login_failed",
            metadata={"client_ip": client_ip},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        record_audit_event(
            db,
            actor_user_id=user.id,
            entity_type="auth",
            entity_id=str(user.id),
            action="login_blocked_inactive",
            metadata={"client_ip": client_ip},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive.",
        )

    login_rate_limiter.reset(rate_key)
    postgres_login_rate_limiter.reset(db, rate_key=rate_key, actor_user_id=user.id)
    access_token, expires_in = create_access_token(
        user_id=user.id, email=user.email, role=user.role, settings=settings
    )
    raw_refresh, jti, token_hash = generate_refresh_token_pair()
    csrf_token = generate_csrf_token()
    now = datetime.now(timezone.utc)

    db.add(
        RefreshToken(
            user_id=user.id,
            jti=jti,
            token_hash=token_hash,
            expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    user.last_login_at = now
    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="auth",
        entity_id=str(user.id),
        action="login_success",
        metadata={"client_ip": client_ip},
    )
    db.commit()

    _set_auth_cookies(response, raw_refresh, csrf_token)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=_to_user_out(user),
    )


def _validate_allowed_origin(request: Request, *, require_in_prod: bool = False) -> None:
    """Validate Origin (or Referer origin) against configured CORS_ORIGINS."""
    settings = get_settings()
    allowed = {o.rstrip("/") for o in settings.cors_origins}
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        referer = (request.headers.get("referer") or "").strip()
        if referer:
            from urllib.parse import urlparse

            parsed = urlparse(referer)
            if parsed.scheme and parsed.netloc:
                origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    if not origin:
        if require_in_prod and settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin header required.",
            )
        return
    if origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin not allowed.",
        )


@router.get("/csrf", status_code=status.HTTP_200_OK)
def get_csrf_bootstrap(
    request: Request,
    response: Response,
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE_NAME),
) -> dict[str, str]:
    """Return or issue a CSRF double-submit token for allowed frontend origins."""
    _validate_allowed_origin(request, require_in_prod=True)
    if csrf_cookie:
        return {"csrf_token": csrf_cookie}
    settings = get_settings()
    new_csrf = generate_csrf_token()
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=new_csrf,
        httponly=False,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite.lower(),  # type: ignore[arg-type]
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        path="/",
    )
    return {"csrf_token": new_csrf}


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(
    request: Request,
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE_NAME),
    x_csrf_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Rotate refresh token (HttpOnly cookie + CSRF header) and issue new access JWT."""
    _validate_allowed_origin(request, require_in_prod=False)
    if not refresh_cookie:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing.",
        )
    if not csrf_cookie or not x_csrf_token or csrf_cookie != x_csrf_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )

    token_hash = hash_refresh_token(refresh_cookie)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = datetime.now(timezone.utc)

    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        )

    if stored.revoked_at is not None:
        # Replay detection: revoke all active tokens for this user
        active_tokens = db.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == stored.user_id,
                RefreshToken.revoked_at.is_(None),
            )
        ).all()
        for tok in active_tokens:
            tok.revoked_at = now
        record_audit_event(
            db,
            actor_user_id=stored.user_id,
            entity_type="auth",
            entity_id=str(stored.user_id),
            action="refresh_token_replay_detected",
        )
        db.commit()
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked.",
        )

    if stored.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired.",
        )

    user = db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive.",
        )

    settings = get_settings()
    new_raw, new_jti, new_hash = generate_refresh_token_pair()
    new_csrf = generate_csrf_token()
    stored.revoked_at = now
    stored.replaced_by_jti = new_jti

    db.add(
        RefreshToken(
            user_id=user.id,
            jti=new_jti,
            token_hash=new_hash,
            expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    access_token, expires_in = create_access_token(
        user_id=user.id, email=user.email, role=user.role, settings=settings
    )
    db.commit()

    _set_auth_cookies(response, new_raw, new_csrf)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=new_csrf,
        user=_to_user_out(user),
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE_NAME),
    x_csrf_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Revoke current refresh token and clear auth cookies."""
    _validate_allowed_origin(request, require_in_prod=False)
    if refresh_cookie:
        if csrf_cookie and (not x_csrf_token or csrf_cookie != x_csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed.",
            )
        token_hash = hash_refresh_token(refresh_cookie)
        stored = db.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        if stored is not None and stored.revoked_at is None:
            stored.revoked_at = datetime.now(timezone.utc)
            record_audit_event(
                db,
                actor_user_id=stored.user_id,
                entity_type="auth",
                entity_id=str(stored.user_id),
                action="logout",
            )
            db.commit()

    _clear_auth_cookies(response)
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the authenticated user's profile and permissions."""
    return _to_user_out(current_user)


@router.patch("/me", response_model=UserOut)
def update_my_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    """Update non-privileged profile fields (role changes are strictly forbidden here)."""
    current_user.full_name = payload.full_name
    if payload.department is not None:
        current_user.department = payload.department
    if payload.phone is not None:
        current_user.phone = payload.phone
    db.commit()
    db.refresh(current_user)
    return _to_user_out(current_user)

@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: PublicRegistrationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> UserOut:
    """Public demo registration; always assigns the requester role."""
    settings = get_settings()

    if not settings.allow_public_demo_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is currently unavailable.",
        )

    _validate_allowed_origin(request, require_in_prod=True)

    client_ip = request.client.host if request.client else "unknown"

    if not registration_rate_limiter.check_and_record(
        client_ip,
        max_attempts=5,
        window_seconds=900,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Please try again later.",
        )

    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        role="requester",
        is_active=True,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=str(user.id),
        action="user_registered",
        new_state={"email": user.email, "role": user.role},
    )

    db.commit()
    db.refresh(user)
    return _to_user_out(user)


@router.get("/users", response_model=list[UserOut])
def list_users(
    _admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """Admin-only: list all users."""
    users = db.scalars(select(User).order_by(User.id.asc())).all()
    return [_to_user_out(u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    payload: UserCreateRequest,
    admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Admin-only: create a user with an explicit role."""
    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    user = User(
        email=email,
        full_name=payload.full_name,
        role=payload.role,
        department=payload.department,
        is_active=True,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=admin.id,
        entity_type="user",
        entity_id=str(user.id),
        action="user_created",
        new_state={"email": user.email, "role": user.role},
    )
    db.commit()
    return _to_user_out(user)


@router.patch("/users/{user_id}/role", response_model=UserOut)
def admin_update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Admin-only: update a user's role or active status."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    prev = {"role": target.role, "is_active": target.is_active}
    target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active

    record_audit_event(
        db,
        actor_user_id=admin.id,
        entity_type="user",
        entity_id=str(target.id),
        action="user_role_updated",
        previous_state=prev,
        new_state={"role": target.role, "is_active": target.is_active},
    )
    db.commit()
    db.refresh(target)
    return _to_user_out(target)
