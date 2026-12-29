"""Argon2id password hashing, JWT validation, refresh-token hashing, and rate limiting."""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import time
from typing import Any
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import jwt

from app.core.config import Settings, get_settings

_password_hasher = PasswordHasher()


class AuthError(Exception):
    """Raised on authentication token or credential failures."""


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str | None) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    if not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _get_jwt_secret(settings: Settings) -> str:
    secret = settings.auth_jwt_secret.strip()
    if len(secret) < 16:
        raise AuthError(
            "AUTH_JWT_SECRET must be configured with at least 16 characters."
        )
    return secret


def create_access_token(
    user_id: int,
    email: str,
    role: str,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a short-lived signed JWT access token. Returns (token, expires_in_seconds)."""
    cfg = settings or get_settings()
    secret = _get_jwt_secret(cfg)
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=cfg.access_token_expire_minutes)
    exp = now + delta

    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "type": "access",
        "iss": cfg.auth_jwt_issuer,
        "aud": cfg.auth_jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token, max(1, int(delta.total_seconds()))


def decode_access_token(
    token: str,
    settings: Settings | None = None,
) -> dict[str, object]:
    """Validate signature, issuer, audience, expiry, and token type."""
    cfg = settings or get_settings()
    secret = _get_jwt_secret(cfg)
    try:
        decoded = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=cfg.auth_jwt_issuer,
            audience=cfg.auth_jwt_audience,
            options={"require": ["sub", "exp", "iat", "iss", "aud", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid or expired access token.") from exc

    if decoded.get("type") != "access":
        raise AuthError("Invalid token type.")
    return decoded


def generate_refresh_token_pair() -> tuple[str, str, str]:
    """Generate (raw_token, jti, sha256_token_hash) for secure rotation."""
    raw_token = secrets.token_urlsafe(48)
    jti = str(uuid.uuid4())
    token_hash = hash_refresh_token(raw_token)
    return raw_token, jti, token_hash


def hash_refresh_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a raw refresh token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a random CSRF token for double-submit cookie/header verification."""
    return secrets.token_urlsafe(24)


class LoginRateLimiter:
    """In-memory sliding-window rate limiter for login attempts."""

    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(
        self,
        key: str,
        max_attempts: int,
        window_seconds: int,
    ) -> bool:
        """Return True if request is allowed, False if rate limit exceeded."""
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = self._attempts[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_attempts:
            return False
        bucket.append(now)
        return True

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._attempts.clear()
        else:
            self._attempts.pop(key, None)


class RegistrationRateLimiter(LoginRateLimiter):
    """In-memory sliding-window limiter for public registration attempts."""

    pass


class PostgresLoginRateLimiter:
    """Shared multi-worker login rate limiter backed by PostgreSQL audit_logs."""

    def is_allowed(
        self,
        db: Any,
        *,
        rate_key: str,
        email: str,
        max_attempts: int,
        window_seconds: int,
    ) -> bool:
        """Return True if failed attempts in window are below max_attempts."""
        from datetime import datetime, timedelta, timezone
        from sqlalchemy import func, select
        from app.models.audit import AuditLog

        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=window_seconds)

        last_reset_id = db.scalar(
            select(func.max(AuditLog.id)).where(
                AuditLog.entity_type == "auth_rate_limit",
                AuditLog.entity_id == rate_key,
                AuditLog.action == "rate_limit_reset",
                AuditLog.occurred_at >= cutoff,
            )
        )

        stmt = select(func.count(AuditLog.id)).where(
            AuditLog.entity_type == "auth",
            AuditLog.entity_id == email,
            AuditLog.action == "login_failed",
            AuditLog.occurred_at >= cutoff,
        )
        if last_reset_id is not None:
            stmt = stmt.where(AuditLog.id > last_reset_id)

        failed_count = db.scalar(stmt)
        return int(failed_count or 0) < max_attempts

    def reset(self, db: Any, *, rate_key: str, actor_user_id: int | None = None) -> None:
        """Record a non-destructive rate-limit reset marker in audit_logs."""
        from app.models.audit import AuditLog

        db.add(
            AuditLog(
                actor_user_id=actor_user_id,
                entity_type="auth_rate_limit",
                entity_id=rate_key,
                action="rate_limit_reset",
            )
        )


postgres_login_rate_limiter = PostgresLoginRateLimiter()


login_rate_limiter = LoginRateLimiter()

registration_rate_limiter = RegistrationRateLimiter()
