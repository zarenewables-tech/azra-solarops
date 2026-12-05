"""API schemas for document packages."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from azra_api.design.models import RevisionStatus
from azra_api.documents.models import JobStatus, PackageKind, PackageStatus
from document_engine.model import DocumentType


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class JobOut(BaseModel):
    id: uuid.UUID
    status: JobStatus
    attempts: int
    max_attempts: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class DocumentOut(BaseModel):
    id: uuid.UUID
    document_type: DocumentType
    title: str
    document_number: str
    revision_code: str
    issue_status: str
    template_version: str
    file_id: uuid.UUID
    csv_file_id: uuid.UUID | None
    dxf_file_id: uuid.UUID | None
    svg_file_id: uuid.UUID | None
    sha256: str
    approved_by: PersonRef | None
    approved_at: datetime | None


class PackageSummary(BaseModel):
    id: uuid.UUID
    package_number: int
    design_revision_id: uuid.UUID
    revision_code: str
    status: PackageStatus
    package_kind: PackageKind
    issue_purpose: str | None
    issue_purpose_label: str | None
    issued_by: PersonRef | None
    source_package_number: int | None
    document_count: int
    notices: list[str]
    generated_by: PersonRef | None
    created_at: datetime
    generated_at: datetime | None
    failure_message: str | None
    job: JobOut | None


class PackageOut(PackageSummary):
    input_sha256: str
    document_engine_version: str
    template_version: str
    git_commit: str
    documents: list[DocumentOut]


IssuePurpose = Literal["A", "B", "C", "D"]


class IssueIn(BaseModel):
    purpose: IssuePurpose
    note: str = Field(default="", max_length=1000)
    confirm: bool = False


class IssueStateOut(BaseModel):
    """What issuing this revision would do, or what was issued."""

    revision_id: uuid.UUID
    revision_code: str
    revision_status: RevisionStatus
    issued_at: datetime | None
    purposes: dict[str, str]
    approved_package_number: int | None
    approved_by: str | None
    checked_by: str | None
    # The statement the approving engineer confirms, for each purpose.
    statements: dict[str, str]
    blockers: list[str]
    warnings: list[str]
    issue_packages: list[PackageSummary]
    can_retry: bool


class PackageRef(BaseModel):
    id: uuid.UUID
    package_number: int
    revision_code: str
    package_kind: PackageKind
    issue_purpose_label: str | None
    created_at: datetime


class ChangeOut(BaseModel):
    section: str
    item: str
    field: str
    before: str | None
    after: str | None


class CompareOut(BaseModel):
    """Differences between the input snapshots of two packages. Request details (who asked and
    when) are left out; the documents always differ in their date."""

    base: PackageRef
    other: PackageRef
    same_content: bool
    changes: list[ChangeOut]
    truncated: bool
    documents_added: list[str]
    documents_removed: list[str]
    notices_added: list[str]
    notices_removed: list[str]
