"""API schemas for internal QA review (ADR 0011)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from azra_api.design.models import RevisionStatus
from azra_api.projects.schemas import PersonRef
from azra_api.reviews.models import (
    ChecklistResult,
    FindingSeverity,
    FindingStatus,
    ReviewStatus,
    SignoffDecision,
    SignoffType,
    TemplateStatus,
)

ITEM_KEY_PATTERN = r"^[a-z][a-z0-9_]{1,79}$"


class TemplateItemIn(BaseModel):
    key: str = Field(pattern=ITEM_KEY_PATTERN)
    title: str = Field(min_length=3, max_length=300)
    guidance: str = Field(default="", max_length=1000)


class TemplateIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=1000)
    items: list[TemplateItemIn] = Field(min_length=1, max_length=60)

    @field_validator("items")
    @classmethod
    def unique_keys(cls, items: list[TemplateItemIn]) -> list[TemplateItemIn]:
        keys = [i.key for i in items]
        if len(set(keys)) != len(keys):
            raise ValueError("Each checklist item needs its own key.")
        return items


class TemplateItemOut(BaseModel):
    key: str
    title: str
    guidance: str


class TemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    version: int
    description: str
    items: list[TemplateItemOut]
    status: TemplateStatus
    created_by: PersonRef | None
    created_at: datetime


class SubmitIn(BaseModel):
    template_id: uuid.UUID | None = None
    note: str = Field(default="", max_length=2000)


class ChecklistItemIn(BaseModel):
    result: ChecklistResult
    note: str = Field(default="", max_length=2000)
    evidence_file_id: uuid.UUID | None = None


class ChecklistItemOut(BaseModel):
    id: uuid.UUID
    position: int
    item_key: str
    title: str
    guidance: str
    result: ChecklistResult
    note: str
    evidence_file_id: uuid.UUID | None
    checked_by: PersonRef | None
    checked_at: datetime | None


class LocationRef(BaseModel):
    document: str = Field(default="", max_length=120)
    field: str = Field(default="", max_length=300)


class FindingIn(BaseModel):
    category: str = Field(pattern=ITEM_KEY_PATTERN)
    severity: FindingSeverity
    description: str = Field(min_length=5, max_length=4000)
    location: LocationRef = Field(default_factory=LocationRef)
    assigned_to: uuid.UUID | None = None
    due_date: date | None = None


class ResolveIn(BaseModel):
    note: str = Field(min_length=5, max_length=2000)
    evidence_file_id: uuid.UUID | None = None


class FindingOut(BaseModel):
    id: uuid.UUID
    finding_number: int
    review_id: uuid.UUID
    review_number: int
    category: str
    category_title: str
    severity: FindingSeverity
    description: str
    location: LocationRef
    assigned_to: PersonRef | None
    due_date: date | None
    status: FindingStatus
    resolution_note: str
    resolution_evidence_file_id: uuid.UUID | None
    resolved_by: PersonRef | None
    resolved_at: datetime | None
    closed_by: PersonRef | None
    closed_at: datetime | None
    created_by: PersonRef | None
    created_at: datetime


class SignoffIn(BaseModel):
    review_type: SignoffType
    decision: SignoffDecision
    comments: str = Field(default="", max_length=4000)
    confirm: bool = Field(
        description="The reviewer confirms the statement shown with the decision buttons."
    )


class SignoffOut(BaseModel):
    id: uuid.UUID
    review_type: SignoffType
    reviewer: PersonRef
    reviewer_role: str
    decision: SignoffDecision
    comments: str
    statement: str
    revision_code: str
    document_package_id: uuid.UUID
    content_sha256: str
    signed_at: datetime


class ReviewOut(BaseModel):
    id: uuid.UUID
    review_number: int
    status: ReviewStatus
    submitted_by: PersonRef | None
    submitted_at: datetime
    submission_note: str
    document_package_id: uuid.UUID
    package_number: int
    content_sha256: str
    template_name: str
    template_version: int
    items: list[ChecklistItemOut]
    signoffs: list[SignoffOut]
    closed_at: datetime | None


class ReviewStateOut(BaseModel):
    """Everything the review panel shows for one revision."""

    revision_id: uuid.UUID
    revision_code: str
    revision_status: RevisionStatus
    approved_by: PersonRef | None
    approved_at: datetime | None
    reviews: list[ReviewOut]  # newest first
    findings: list[FindingOut]
    open_findings: int
    # Why a submit, check approval or final approval would be refused now (empty = allowed,
    # subject to the person's role and independence).
    submit_blockers: list[str]
    check_blockers: list[str]
    approval_blockers: list[str]
    check_statement: str
    approval_statement: str
