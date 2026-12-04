"""Request/response models for clients and contacts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from azra_api.clients.models import ClientStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
CountryAlpha2 = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class NotificationPreferences(BaseModel):
    project_updates: bool = True
    deliverable_issued: bool = True


class ContactIn(BaseModel):
    name: Name
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    designation: ShortText | None = None
    is_primary: bool = False
    notification_preferences: NotificationPreferences = Field(
        default_factory=NotificationPreferences
    )


class ContactUpdate(BaseModel):
    name: Name | None = None
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    designation: ShortText | None = None
    is_primary: bool | None = None
    notification_preferences: NotificationPreferences | None = None


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client_id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    designation: str | None
    is_primary: bool
    notification_preferences: NotificationPreferences


class ClientIn(BaseModel):
    company_name: Name
    country: CountryAlpha2 | None = None
    billing_address: LongText | None = None
    tax_reference: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None
    ) = None
    notes: LongText | None = None
    contacts: list[ContactIn] = Field(default_factory=list, max_length=20)


class ClientUpdate(BaseModel):
    company_name: Name | None = None
    country: CountryAlpha2 | None = None
    billing_address: LongText | None = None
    tax_reference: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None
    ) = None
    notes: LongText | None = None
    status: ClientStatus | None = None


class ClientSummary(BaseModel):
    id: uuid.UUID
    company_name: str
    country: str | None
    status: ClientStatus
    primary_contact: ContactOut | None
    project_count: int
    created_at: datetime


class ClientOut(BaseModel):
    id: uuid.UUID
    company_name: str
    country: str | None
    billing_address: str | None
    tax_reference: str | None
    notes: str | None
    status: ClientStatus
    contacts: list[ContactOut]
    project_count: int
    created_at: datetime
    updated_at: datetime
