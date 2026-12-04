"""Request/response models for the equipment catalogue."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from azra_api.equipment.models import EquipmentType, ManufacturerStatus, VerificationStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text300 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Revision = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
CountryAlpha2 = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class ManufacturerIn(BaseModel):
    name: Name
    website: Text300 | None = None
    country: CountryAlpha2 | None = None


class ManufacturerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    website: Text300 | None = None
    country: CountryAlpha2 | None = None
    status: ManufacturerStatus | None = None


class ManufacturerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    website: str | None
    country: str | None
    status: ManufacturerStatus


class ModelIn(BaseModel):
    manufacturer_id: uuid.UUID
    equipment_type: EquipmentType
    model_number: Name
    datasheet_revision: Revision = ""
    valid_from: date | None = None
    valid_to: date | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None = None

    @model_validator(mode="after")
    def _dates(self) -> ModelIn:
        if self.valid_from and self.valid_to and self.valid_from > self.valid_to:
            msg = "valid_from must be on or before valid_to."
            raise ValueError(msg)
        return self


class ModelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_number: Name | None = None
    datasheet_revision: Revision | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    specifications: dict[str, Any] | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None = None
    archived: bool | None = None


class VerifyRequest(BaseModel):
    decision: Literal["verified", "rejected"]
    note: Text500 | None = None


class CertificationIn(BaseModel):
    scheme_or_standard: Name
    certificate_number: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None
    ) = None
    issuer: Name | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class CertificationOut(BaseModel):
    id: uuid.UUID
    scheme_or_standard: str
    certificate_number: str | None
    issuer: str | None
    valid_from: date | None
    valid_to: date | None
    evidence_file_id: uuid.UUID | None
    evidence_filename: str | None
    status: VerificationStatus
    expired: bool
    review_note: str | None
    reviewed_by: PersonRef | None
    reviewed_at: datetime | None


class ModelSummary(BaseModel):
    id: uuid.UUID
    manufacturer: ManufacturerOut
    equipment_type: EquipmentType
    model_number: str
    datasheet_revision: str
    has_datasheet: bool
    verification_status: VerificationStatus
    missing_fields: list[str]
    archived: bool
    updated_at: datetime


class ModelOut(ModelSummary):
    valid_from: date | None
    valid_to: date | None
    specifications: dict[str, Any]
    notes: str | None
    datasheet_file_id: uuid.UUID | None
    datasheet_filename: str | None
    verification_note: str | None
    verified_by: PersonRef | None
    verified_at: datetime | None
    certifications: list[CertificationOut]
    created_by: PersonRef | None
    created_at: datetime
