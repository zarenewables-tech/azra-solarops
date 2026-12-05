"""Background jobs and generated document packages (blueprint 19, 20.6, 20.8; ADR 0009).

A package is generated from an input snapshot taken when it is requested; the job only renders
that snapshot. Generated documents are append-only (database trigger), and a package can no
longer change once it is ready or failed. A new package is a new row with the next number.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum
from document_engine.model import DocumentType


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class BackgroundJob(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "background_jobs"
    __table_args__ = (Index("ix_background_jobs_target", "target_type", "target_id"),)

    job_type: Mapped[str] = mapped_column(String(60))
    target_type: Mapped[str] = mapped_column(String(60))
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    status: Mapped[JobStatus] = mapped_column(string_enum(JobStatus, "job_status"))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    error_code: Mapped[str | None] = mapped_column(String(60))
    # A short message safe to show users; never a stack trace or secret.
    error_message: Mapped[str | None] = mapped_column(String(500))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PackageStatus(StrEnum):
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"


class PackageKind(StrEnum):
    DRAFT = "draft"  # generated from the live design for engineering review
    ISSUE = "issue"  # an approved draft re-rendered as issued by an approving engineer


class DocumentPackage(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "document_packages"
    __table_args__ = (
        UniqueConstraint("project_id", "package_number", name="uq_document_packages_number"),
        Index("ix_document_packages_revision", "design_revision_id", "created_at"),
        CheckConstraint(
            "(package_kind = 'draft' AND source_package_id IS NULL AND approval_signoff_id IS NULL"
            " AND issue_purpose IS NULL AND issued_by IS NULL)"
            " OR (package_kind = 'issue' AND source_package_id IS NOT NULL"
            " AND approval_signoff_id IS NOT NULL AND issue_purpose IN ('A', 'B', 'C', 'D')"
            " AND issued_by IS NOT NULL)",
            name="issue_fields",
        ),
        # One issue per revision: a failed render may be retried, nothing else.
        Index(
            "uq_document_packages_one_issue",
            "design_revision_id",
            unique=True,
            postgresql_where=text("package_kind = 'issue' AND status <> 'failed'"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    package_number: Mapped[int] = mapped_column(Integer)
    revision_code: Mapped[str] = mapped_column(String(20))
    status: Mapped[PackageStatus] = mapped_column(string_enum(PackageStatus, "package_status"))
    document_engine_version: Mapped[str] = mapped_column(String(30))
    template_version: Mapped[str] = mapped_column(String(30))
    git_commit: Mapped[str] = mapped_column(String(64))
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    input_sha256: Mapped[str] = mapped_column(String(64))
    notices: Mapped[list[str]] = mapped_column(JSONB, default=list)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("background_jobs.id", ondelete="RESTRICT")
    )
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_message: Mapped[str | None] = mapped_column(Text)
    # Issue (Sprint 8 part 3, ADR 0014). Empty on drafts; set together on an issue package.
    package_kind: Mapped[PackageKind] = mapped_column(
        string_enum(PackageKind, "package_kind"), default=PackageKind.DRAFT
    )
    source_package_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_packages.id", ondelete="RESTRICT")
    )
    approval_signoff_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("review_signoffs.id", ondelete="RESTRICT")
    )
    issue_purpose: Mapped[str | None] = mapped_column(String(1))
    issued_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )


class GeneratedDocument(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """Blueprint 20.6 ``generated_documents``. ``approved_by``/``approved_at`` stay empty on
    drafts; on an issued package they copy the approving engineer's recorded sign-off."""

    __tablename__ = "generated_documents"
    __table_args__ = (
        UniqueConstraint("package_id", "document_number", name="uq_generated_documents_number"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    package_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_packages.id", ondelete="RESTRICT")
    )
    document_type: Mapped[DocumentType] = mapped_column(string_enum(DocumentType, "document_type"))
    template_version: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    document_number: Mapped[str] = mapped_column(String(80))
    revision_code: Mapped[str] = mapped_column(String(20))
    issue_status: Mapped[str] = mapped_column(String(30), default="draft")
    sort_order: Mapped[int] = mapped_column(Integer)
    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    csv_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    dxf_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    svg_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    sha256: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
