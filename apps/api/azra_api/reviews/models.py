"""QA checklist templates, review rounds, findings and sign-offs (blueprint 6, 7.2, 19.4, 20.6;
ADR 0011).

A design revision is submitted for review against one ready document package whose content
matches the revision exactly. The checker records a result for each checklist item and raises
findings; the design team resolves findings and the checker closes them. Sign-offs are
append-only records of a named person's decision (database trigger). A review never approves a
permit, interconnection or the issue of documents to a client.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Date,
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
from calculation_engine.results import CheckStatus


class TemplateStatus(StrEnum):
    ACTIVE = "active"
    RETIRED = "retired"


class QaChecklistTemplate(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A named, versioned list of checklist items. Items never change once created (database
    trigger); a changed checklist is a new template, and the old one is retired."""

    __tablename__ = "qa_checklist_templates"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", "version", name="uq_qa_template_version"),
    )

    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(1000), default="")
    # [{"key": "project_inputs", "title": "...", "guidance": "..."}]
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[TemplateStatus] = mapped_column(
        string_enum(TemplateStatus, "qa_template_status"), default=TemplateStatus.ACTIVE
    )


class ReviewStatus(StrEnum):
    IN_CHECK = "in_check"  # waiting for the checker's decision
    CHECKED = "checked"  # checker approved; waiting for the approving engineer
    APPROVED = "approved"  # approving engineer signed the revision
    REJECTED = "rejected"  # returned to the design team


class QaReview(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """One review round of a design revision. ``created_by`` is the person who submitted it."""

    __tablename__ = "qa_reviews"
    __table_args__ = (
        UniqueConstraint("design_revision_id", "review_number", name="uq_qa_review_number"),
        # One open round per revision at a time.
        Index(
            "uq_qa_reviews_one_open",
            "design_revision_id",
            unique=True,
            postgresql_where=text("status IN ('in_check', 'checked')"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    review_number: Mapped[int] = mapped_column(Integer)
    # The package the reviewers look at, and the fingerprint of the design content it shows.
    document_package_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_packages.id", ondelete="RESTRICT")
    )
    content_sha256: Mapped[str] = mapped_column(String(64))
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_checklist_templates.id", ondelete="RESTRICT")
    )
    template_name: Mapped[str] = mapped_column(String(200))
    template_version: Mapped[int] = mapped_column(Integer)
    submission_note: Mapped[str] = mapped_column(String(2000), default="")
    status: Mapped[ReviewStatus] = mapped_column(
        string_enum(ReviewStatus, "qa_review_status"), default=ReviewStatus.IN_CHECK
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# Checklist results use exactly the five result statuses (blueprint 9.2). A PASS is a review
# record, not an approval.
ChecklistResult = CheckStatus


class QaChecklistItem(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """The checker's result for one template item in one review round. Locked once the round
    is no longer waiting for the checker (database trigger)."""

    __tablename__ = "qa_checklist_items"
    __table_args__ = (UniqueConstraint("review_id", "item_key", name="uq_qa_checklist_item"),)

    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_reviews.id", ondelete="RESTRICT"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    item_key: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(300))
    guidance: Mapped[str] = mapped_column(String(1000), default="")
    result: Mapped[ChecklistResult] = mapped_column(
        string_enum(ChecklistResult, "qa_checklist_result"), default=ChecklistResult.NOT_CHECKED
    )
    note: Mapped[str] = mapped_column(String(2000), default="")
    evidence_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    checked_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FindingSeverity(StrEnum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    OBSERVATION = "observation"


class FindingStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"  # the design team says it is fixed; the checker has not closed it
    CLOSED = "closed"


class QaFinding(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A checker's finding on a revision (blueprint 19.4 finding fields)."""

    __tablename__ = "qa_findings"
    __table_args__ = (
        UniqueConstraint("design_revision_id", "finding_number", name="uq_qa_finding_number"),
        Index("ix_qa_findings_revision_status", "design_revision_id", "status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_reviews.id", ondelete="RESTRICT")
    )
    finding_number: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(80))  # a checklist item key of the review
    severity: Mapped[FindingSeverity] = mapped_column(
        string_enum(FindingSeverity, "qa_finding_severity")
    )
    description: Mapped[str] = mapped_column(Text)
    # {"document": "PRJ-0001-SLD", "field": "INV-1 AC output"}
    location_reference: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[FindingStatus] = mapped_column(
        string_enum(FindingStatus, "qa_finding_status"), default=FindingStatus.OPEN
    )
    resolution_note: Mapped[str] = mapped_column(String(2000), default="")
    resolution_evidence_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignoffType(StrEnum):
    CHECK = "check"  # independent checker
    APPROVAL = "approval"  # approving engineer


class SignoffDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class ReviewSignoff(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A named person's recorded decision on a review round. Append-only (database trigger).
    No signature image or seal is stored or generated: ``signature_evidence_id`` stays empty
    until an organisation supplies its own evidence process."""

    __tablename__ = "review_signoffs"
    __table_args__ = (UniqueConstraint("review_id", "review_type", name="uq_review_signoff_type"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_reviews.id", ondelete="RESTRICT")
    )
    review_type: Mapped[SignoffType] = mapped_column(string_enum(SignoffType, "signoff_type"))
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewer_name: Mapped[str] = mapped_column(String(200))
    reviewer_role: Mapped[str] = mapped_column(String(40))
    decision: Mapped[SignoffDecision] = mapped_column(
        string_enum(SignoffDecision, "signoff_decision")
    )
    comments: Mapped[str] = mapped_column(String(4000), default="")
    statement: Mapped[str] = mapped_column(String(1000))
    revision_code: Mapped[str] = mapped_column(String(20))
    document_package_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_packages.id", ondelete="RESTRICT")
    )
    content_sha256: Mapped[str] = mapped_column(String(64))
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    signature_evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
