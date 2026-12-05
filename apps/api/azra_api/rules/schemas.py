"""Request and response models for the standards register and rule packs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from azra_api.rules.models import JurisdictionLevel, PackStatus, SourceRegion, SourceStatus
from calculation_engine.rules import RuleKey

Text200 = Annotated[str, Field(min_length=1, max_length=200)]


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


# ---- standards sources ---------------------------------------------------------------------


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: SourceRegion
    publisher: Text200
    document_title: Annotated[str, Field(min_length=1, max_length=500)]
    document_id: Text200
    edition: Annotated[str, Field(max_length=200)] = ""
    amendment: Annotated[str, Field(max_length=300)] = ""
    source_url: HttpUrl | None = None
    access_date: date | None = None
    copyright_access_notes: Annotated[str, Field(max_length=4000)] = ""
    notes: Annotated[str, Field(max_length=4000)] = ""


class SourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: SourceRegion | None = None
    publisher: Text200 | None = None
    document_title: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    document_id: Text200 | None = None
    edition: Annotated[str, Field(max_length=200)] | None = None
    amendment: Annotated[str, Field(max_length=300)] | None = None
    source_url: HttpUrl | None = None
    access_date: date | None = None
    copyright_access_notes: Annotated[str, Field(max_length=4000)] | None = None
    notes: Annotated[str, Field(max_length=4000)] | None = None


class SourceVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SourceStatus
    note: Annotated[str, Field(min_length=1, max_length=2000)]


class SourceOut(BaseModel):
    id: uuid.UUID
    region: SourceRegion
    publisher: str
    document_title: str
    document_id: str
    edition: str
    amendment: str
    source_url: str | None
    access_date: date | None
    copyright_access_notes: str
    notes: str
    status: SourceStatus
    verified_by: PersonRef | None
    verified_at: datetime | None
    verification_note: str
    label: str
    created_at: datetime
    updated_at: datetime


# ---- rule catalogue -----------------------------------------------------------------------


class CatalogueEntry(BaseModel):
    key: RuleKey
    title: str
    module_key: str
    description: str
    parameters_schema: dict[str, Any]
    test_input_schema: dict[str, Any]
    test_output_keys: list[str]


# ---- rule packs ---------------------------------------------------------------------------


class PackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_key: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,79}$")]
    name: Text200
    version: Annotated[str, Field(pattern=r"^[0-9A-Za-z][0-9A-Za-z.\-]{0,29}$")]
    country_code: Annotated[str, Field(pattern="^(IN|US)$")]
    scope: Annotated[str, Field(max_length=200)] = ""
    jurisdiction_level: JurisdictionLevel
    jurisdiction_key: Annotated[str, Field(max_length=120)] = ""
    effective_from: date | None = None
    effective_to: date | None = None
    change_summary: Annotated[str, Field(max_length=4000)] = ""

    @model_validator(mode="after")
    def _dates(self) -> Self:
        if self.effective_to and self.effective_from and self.effective_to <= self.effective_from:
            msg = "The effective-to date must be after the effective-from date."
            raise ValueError(msg)
        return self


class PackUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Text200 | None = None
    scope: Annotated[str, Field(max_length=200)] | None = None
    jurisdiction_level: JurisdictionLevel | None = None
    jurisdiction_key: Annotated[str, Field(max_length=120)] | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    change_summary: Annotated[str, Field(max_length=4000)] | None = None


class NewVersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Annotated[str, Field(pattern=r"^[0-9A-Za-z][0-9A-Za-z.\-]{0,29}$")]
    change_summary: Annotated[str, Field(min_length=1, max_length=4000)]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, Field(min_length=1, max_length=4000)]


class TestCaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=200)]
    input: dict[str, Any]
    expected: dict[str, Any]


class RuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_key: RuleKey
    rule_description: Annotated[str, Field(max_length=4000)] = ""
    parameters: dict[str, Any]
    source_id: uuid.UUID | None = None
    source_clause_reference: Annotated[str, Field(max_length=300)] = ""
    test_cases: Annotated[list[TestCaseIn], Field(max_length=20)] = Field(default_factory=list)
    test_case_reference: Annotated[str, Field(max_length=500)] = ""


class CaseResultOut(BaseModel):
    name: str
    passed: bool
    expected: dict[str, Any]
    actual: dict[str, Any] | None
    error: str | None


class RuleOut(BaseModel):
    id: uuid.UUID
    rule_key: str
    title: str
    rule_description: str
    parameters: dict[str, Any]
    source: SourceOut | None
    source_clause_reference: str
    # The source and clause exactly as frozen at approval (None until the pack is published).
    frozen_source: str | None
    test_cases: list[dict[str, Any]]
    test_case_reference: str
    test_results: list[CaseResultOut]


class PackSummary(BaseModel):
    id: uuid.UUID
    pack_key: str
    name: str
    version: str
    country_code: str
    scope: str
    jurisdiction_level: JurisdictionLevel
    jurisdiction_key: str
    effective_from: date | None
    effective_to: date | None
    status: PackStatus
    rule_count: int
    approved_at: datetime | None
    content_sha256: str | None
    label: str


class PackOut(PackSummary):
    change_summary: str
    previous_version_id: uuid.UUID | None
    created_by: PersonRef | None
    submitted_by: PersonRef | None
    submitted_at: datetime | None
    approved_by: PersonRef | None
    review_note: str
    retired_by: PersonRef | None
    retired_at: datetime | None
    rules: list[RuleOut]
    publish_problems: list[str]
    test_report: list[dict[str, Any]] | None
    created_at: datetime
    updated_at: datetime
