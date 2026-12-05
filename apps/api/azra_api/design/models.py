"""Design revisions, PV system configuration and project equipment snapshots (blueprint 7.4,
20.3, 20.4).

A project has a sequence of revisions R0, R1, ... Only the newest revision can be a draft; when
a new revision is started the previous one is superseded and becomes read-only. Equipment is
copied into a revision as a snapshot, so later catalogue edits never change an earlier
revision. Database triggers reject edits to snapshots and configurations of non-draft
revisions as a second line of defence.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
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
from azra_api.equipment.models import EquipmentType, VerificationStatus
from azra_api.projects.models import ServicePhase


class RevisionStatus(StrEnum):
    DRAFT = "draft"
    # Review, approval and issue arrive with the QA and sign-off workflow (Sprint 8).
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    ISSUED = "issued"
    SUPERSEDED = "superseded"


class ChangeSource(StrEnum):
    INITIAL = "initial"
    CLIENT = "client"
    AHJ = "ahj"
    UTILITY = "utility"
    ENGINEER = "engineer"
    EQUIPMENT_SUBSTITUTION = "equipment_substitution"
    SITE_CHANGE = "site_change"


class EquipmentSource(StrEnum):
    CATALOGUE = "catalogue"
    CUSTOMER_SUPPLIED = "customer_supplied"
    MANUAL_ENTRY = "manual_entry"


class DesignRevision(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "design_revisions"
    __table_args__ = (
        UniqueConstraint("project_id", "revision_number", name="uq_design_revision_number"),
        # At most one draft per project.
        Index(
            "uq_design_revisions_one_draft",
            "project_id",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    revision_number: Mapped[int] = mapped_column(Integer)
    revision_code: Mapped[str] = mapped_column(String(20))
    revision_reason: Mapped[str] = mapped_column(String(500))
    change_source: Mapped[ChangeSource] = mapped_column(string_enum(ChangeSource, "change_source"))
    status: Mapped[RevisionStatus] = mapped_column(
        string_enum(RevisionStatus, "revision_status"), default=RevisionStatus.DRAFT
    )
    supersedes_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set only by the sign-off workflow (Sprint 8).
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Blueprint 7.4: whether the revision is outside the original scope and uses credits.
    outside_original_scope: Mapped[bool] = mapped_column(default=False)


class PvSystemConfiguration(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """Design basis for one revision. Temperatures must carry their source; they are never
    defaulted by the software."""

    __tablename__ = "pv_system_configurations"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="CASCADE"), unique=True
    )
    target_dc_capacity_w: Mapped[Decimal | None] = mapped_column(Numeric(16, 3))
    target_ac_capacity_w: Mapped[Decimal | None] = mapped_column(Numeric(16, 3))
    phase_type: Mapped[ServicePhase] = mapped_column(
        string_enum(ServicePhase, "pv_config_phase"), default=ServicePhase.NOT_SPECIFIED
    )
    ac_voltage_v: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    frequency_hz: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    design_min_cell_temp_c: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    design_max_cell_temp_c: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    temperature_source: Mapped[str | None] = mapped_column(String(500))
    design_basis: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class ProjectEquipmentSnapshot(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "project_equipment_snapshots"
    __table_args__ = (Index("ix_equipment_snapshots_revision", "design_revision_id"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="CASCADE")
    )
    # The catalogue entry it was copied from (if any). Kept for traceability only: the values
    # below are what the revision uses.
    equipment_model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("equipment_models.id", ondelete="RESTRICT")
    )
    # Same value for "the same item" across revisions (copied forward), used to compare revisions.
    lineage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4)
    equipment_type: Mapped[EquipmentType] = mapped_column(
        string_enum(EquipmentType, "snapshot_equipment_type")
    )
    manufacturer_snapshot: Mapped[str] = mapped_column(String(200))
    model_snapshot: Mapped[str] = mapped_column(String(200))
    datasheet_revision_snapshot: Mapped[str] = mapped_column(String(80), default="")
    specifications_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    datasheet_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    source_type: Mapped[EquipmentSource] = mapped_column(
        string_enum(EquipmentSource, "equipment_source")
    )
    verified_status: Mapped[VerificationStatus] = mapped_column(
        string_enum(VerificationStatus, "snapshot_verification")
    )
    quantity: Mapped[int | None] = mapped_column(Integer)
    tag: Mapped[str | None] = mapped_column(String(60))
    notes: Mapped[str | None] = mapped_column(Text)


class PvString(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A group of identical strings on one MPPT of an inverter entry (blueprint 20.4
    ``pv_strings``). The layout repeats on every unit of the inverter entry's quantity. Deleting
    either equipment snapshot (draft only) deletes its strings."""

    __tablename__ = "pv_strings"
    __table_args__ = (
        Index("ix_pv_strings_revision", "design_revision_id"),
        CheckConstraint("mppt_number >= 1", name="mppt_number_positive"),
        CheckConstraint("modules_per_string >= 1", name="modules_per_string_positive"),
        CheckConstraint("parallel_string_count >= 1", name="parallel_string_count_positive"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="CASCADE")
    )
    inverter_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_equipment_snapshots.id", ondelete="CASCADE")
    )
    module_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_equipment_snapshots.id", ondelete="CASCADE")
    )
    lineage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4)
    mppt_number: Mapped[int] = mapped_column(Integer)
    modules_per_string: Mapped[int] = mapped_column(Integer)
    parallel_string_count: Mapped[int] = mapped_column(Integer)
    orientation_group: Mapped[str | None] = mapped_column(String(60))
    tilt_degrees: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    notes: Mapped[str | None] = mapped_column(Text)
