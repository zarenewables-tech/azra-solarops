"""Project file records (blueprint 20, 22). The bytes live in a storage backend; this row
holds the immutable metadata. A new upload of the same document supersedes, never replaces."""

from __future__ import annotations

import uuid
from enum import StrEnum

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class FileCategory(StrEnum):
    """Intake categories (blueprint 9.1 step 6)."""

    SITE_PLAN = "site_plan"
    ROOF_PLAN = "roof_plan"
    SITE_SURVEY = "site_survey"
    EXISTING_ELECTRICAL_DRAWING = "existing_electrical_drawing"
    LOAD_PROFILE = "load_profile"
    UTILITY_BILL = "utility_bill"
    EQUIPMENT_DATASHEET = "equipment_datasheet"
    PHOTO = "photo"
    NOTES = "notes"
    CERTIFICATE_EVIDENCE = "certificate_evidence"
    CABLE_TABLE_SOURCE = "cable_table_source"
    # Evidence a checker or designer attaches to a checklist item or finding (Sprint 8).
    QA_EVIDENCE = "qa_evidence"
    # Organisation logo (org-level, set through the organisation API only).
    ORGANIZATION_LOGO = "organization_logo"
    # Written only by the document engine; never accepted as an upload category.
    GENERATED_DOCUMENT = "generated_document"
    OTHER = "other"


class MalwareScanStatus(StrEnum):
    NOT_SCANNED = "not_scanned"
    CLEAN = "clean"
    INFECTED = "infected"
    FAILED = "failed"


class RetentionStatus(StrEnum):
    ACTIVE = "active"
    LEGAL_HOLD = "legal_hold"
    PENDING_DELETION = "pending_deletion"


class StoredFile(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "files"
    __table_args__ = (
        Index("ix_files_project_created", "project_id", "created_at"),
        # A file can be superseded by at most one newer version.
        Index(
            "uq_files_supersedes_file_id",
            "supersedes_file_id",
            unique=True,
            postgresql_where=text("supersedes_file_id IS NOT NULL"),
        ),
    )

    # Null for organisation-level files such as catalogue datasheets and certificate evidence.
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    storage_key: Mapped[str] = mapped_column(String(300), unique=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[FileCategory] = mapped_column(string_enum(FileCategory, "file_category"))
    description: Mapped[str | None] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    superseded_by_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    malware_scan_status: Mapped[MalwareScanStatus] = mapped_column(
        string_enum(MalwareScanStatus, "malware_scan_status"),
        default=MalwareScanStatus.NOT_SCANNED,
    )
    retention_status: Mapped[RetentionStatus] = mapped_column(
        string_enum(RetentionStatus, "retention_status"), default=RetentionStatus.ACTIVE
    )
