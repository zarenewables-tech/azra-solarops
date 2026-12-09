"""Request/response models for identity endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from azra_api.identity.models import MembershipStatus, UnitSystem
from azra_api.identity.roles import ROLE_LABELS, Permission, Role

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
CountryCode = Literal["IN", "US"]

_TIMEZONES = available_timezones()


def check_timezone(value: str) -> str:
    if value not in _TIMEZONES:
        msg = "Unknown time zone. Use an IANA name such as Asia/Kolkata or America/Chicago."
        raise ValueError(msg)
    return value


class SignupRequest(BaseModel):
    full_name: Name
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    organization_name: Name
    country_code: CountryCode
    timezone: str
    accept_terms: bool

    _tz = field_validator("timezone")(check_timezone)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MfaChallenge(BaseModel):
    """Password accepted; a code from the authenticator app (or a recovery code) is needed."""

    mfa_required: bool = True
    challenge: str
    expires_in_seconds: int


class MfaVerifyRequest(BaseModel):
    challenge: str = Field(min_length=10, max_length=300)
    code: str = Field(min_length=6, max_length=20)


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str
    qr_code: str


class MfaConfirmRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=20)


class MfaStatusOut(BaseModel):
    enabled: bool
    enabled_at: datetime | None
    recovery_codes_left: int
    required_for_platform_admin: bool


class RecoveryCodesOut(BaseModel):
    recovery_codes: list[str]


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    mfa_enabled: bool
    is_platform_admin: bool


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    legal_name: str
    display_name: str
    registration_country: str
    default_currency: str
    timezone: str
    default_unit_system: UnitSystem
    logo_file_id: uuid.UUID | None = None


class MembershipSummary(BaseModel):
    membership_id: uuid.UUID
    organization: OrganizationOut
    role: Role
    role_label: str
    client_id: uuid.UUID | None = None
    permissions: list[Permission]


class MeResponse(BaseModel):
    user: UserOut
    memberships: list[MembershipSummary]


class OrganizationUpdate(BaseModel):
    legal_name: Name | None = None
    display_name: Name | None = None
    default_currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    timezone: str | None = None
    default_unit_system: UnitSystem | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        return None if value is None else check_timezone(value)


class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    role_label: str
    client_id: uuid.UUID | None = None
    status: MembershipStatus
    joined_at: datetime | None


class MemberUpdate(BaseModel):
    role: Role | None = None
    status: MembershipStatus | None = None


class InvitationCreate(BaseModel):
    email: EmailStr
    role: Role
    # Required for Client Admin / Client Viewer, refused for internal roles.
    client_id: uuid.UUID | None = None


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    role_label: str
    client_id: uuid.UUID | None = None
    expires_at: datetime
    created_at: datetime
    email_sent: bool | None = None


class InvitationLookup(BaseModel):
    organization_name: str
    email: str
    role: Role
    role_label: str
    account_exists: bool


class InvitationAccept(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    full_name: Name | None = None
    password: str | None = Field(default=None, max_length=256)


class RoleOut(BaseModel):
    role: Role
    label: str
    permissions: list[Permission]


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    actor_user_id: uuid.UUID | None
    actor_email: str | None = None
    actor_name: str | None = None
    # Plain-language wording of the record (azra_api.audit.describe).
    summary: str = ""
    detail_lines: list[str] = []
    target_type: str | None
    target_id: uuid.UUID | None
    details: dict[str, object]
    created_at: datetime


def role_label(role: Role) -> str:
    return ROLE_LABELS[role]
