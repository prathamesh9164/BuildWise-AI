"""Pydantic schemas for authentication, user management, and decision review."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    """Email and password login request."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    """Sanitized user representation (never exposes password_hash)."""

    id: int
    email: str
    full_name: str
    role: str
    department: str | None = None
    is_active: bool
    last_login_at: datetime | None = None
    permissions: list[str] = Field(default_factory=list)


class TokenResponse(BaseModel):
    """Access token response (refresh token is set as HttpOnly cookie)."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    csrf_token: str
    user: UserOut


class UserCreateRequest(BaseModel):
    """Admin-only user creation schema (or registration if enabled, restricted to requester)."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["admin", "procurement_manager", "requester", "approver"] = "requester"
    department: str | None = None

class PublicRegistrationRequest(BaseModel):
    """Public self-registration; role is always assigned server-side."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=12, max_length=256)

class UserRoleUpdateRequest(BaseModel):
    """Admin-only role and active status update."""

    role: Literal["admin", "procurement_manager", "requester", "approver"]
    is_active: bool | None = None


class ProfileUpdateRequest(BaseModel):
    """Self-service profile update (explicitly excludes role and is_active)."""

    full_name: str = Field(min_length=2, max_length=150)
    department: str | None = None
    phone: str | None = None


class DecisionReviewRequest(BaseModel):
    """Approver review action on a persisted procurement decision (no auto-PO)."""

    decision_status: Literal["approved", "rejected"]
    review_notes: str = Field(min_length=3, max_length=1000)
