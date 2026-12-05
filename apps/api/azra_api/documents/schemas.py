"""API schemas for document packages."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from azra_api.documents.models import JobStatus, PackageStatus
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
    revision_code: str
    status: PackageStatus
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
