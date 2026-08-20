"""Auth request/response bodies (README section 11, STEP 0)."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import EmailStr, Field

from app.core.constants import Role, Segment
from app.schemas.common import APIModel, ORMModel


class LoginRequest(APIModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(APIModel):
    refresh_token: str


class AdvisorProfileOut(ORMModel):
    employee_code: str
    branch: str | None = None
    segment_focus: Segment | None = None
    can_override_thresholds: bool = False


class UserOut(ORMModel):
    id: UUID
    email: str
    full_name: str
    role: Role
    phone: str | None = None
    is_active: bool = True
    last_login_at: datetime | None = None
    advisor_profile: AdvisorProfileOut | None = None


class TokenResponse(APIModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


class MeResponse(APIModel):
    """Session + role, plus the delegation flag the config screens gate on."""

    user: UserOut
    role: Role
    can_override_thresholds: bool = False
    investor_count: int = 0
