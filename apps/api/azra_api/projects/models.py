"""Project, authority profile, deliverable and activity tables (blueprint 20.2, 7.2, 9.1).

Units: electrical intake values are stored in SI base units (V, Hz, W) as entered by the
project team. They are intake data, not engineering results, and are never computed here.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum
from azra_api.identity.models import UnitSystem


class CountryCode(StrEnum):
    """Country packs. A project uses exactly one, chosen at creation (CLAUDE.md rule 17)."""

    IN = "IN"
    US = "US"


class ProjectType(StrEnum):
    ROOFTOP_PV = "rooftop_pv"
    GROUND_MOUNT_PV = "ground_mount_pv"
    PV_BESS = "pv_bess"
    BESS_ONLY = "bess_only"
    OTHER = "other"


class ProjectStatus(StrEnum):
    """Project delivery workflow (blueprint 7.2)."""

    LEAD = "lead"
    INTAKE = "intake"
    DATA_INCOMPLETE = "data_incomplete"
    READY_FOR_ENGINEERING = "ready_for_engineering"
    ENGINEERING_IN_PROGRESS = "engineering_in_progress"
    INTERNAL_QA = "internal_qa"
    CLIENT_REVIEW = "client_review"
    REVISION_REQUIRED = "revision_required"
    APPROVED_FOR_ISSUE = "approved_for_issue"
    DELIVERED = "delivered"
    CLOSED = "closed"
    ON_HOLD = "on_hold"
    CANCELLED = "cancelled"
    AUTHORITY_COMMENTS_RECEIVED = "authority_comments_received"
    RESUBMISSION = "resubmission"
    AWAITING_CLIENT = "awaiting_client"
    AWAITING_UTILITY = "awaiting_utility"


class Priority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class GridConnection(StrEnum):
    NOT_SPECIFIED = "not_specified"
    GRID_CONNECTED = "grid_connected"
    OFF_GRID = "off_grid"
    HYBRID = "hybrid"


class ServicePhase(StrEnum):
    NOT_SPECIFIED = "not_specified"
    SINGLE_PHASE = "single_phase"
    SPLIT_PHASE = "split_phase"
    THREE_PHASE = "three_phase"


class VerifiedStatus(StrEnum):
    """Jurisdiction verification. Only a reviewed jurisdiction profile (Sprint 6) can verify."""

    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    EXPIRED = "expired"


class DeliverableType(StrEnum):
    SLD = "sld"
    CABLE_SCHEDULE = "cable_schedule"
    CALCULATION_REPORT = "calculation_report"
    BOQ = "boq"
    PERMIT_PACKAGE = "permit_package"
    INTERCONNECTION_DOCUMENTS = "interconnection_documents"
    AS_BUILT = "as_built"
    OTHER = "other"


class DeliverableFormat(StrEnum):
    PDF = "pdf"
    DWG = "dwg"
    DXF = "dxf"
    XLSX = "xlsx"
    DOCX = "docx"
    OTHER = "other"


class ReviewLevel(StrEnum):
    INTERNAL_CHECK = "internal_check"
    INDEPENDENT_CHECK = "independent_check"
    APPROVING_ENGINEER = "approving_engineer"


class DeliverableStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    ISSUED = "issued"
    NOT_REQUIRED = "not_required"


class Project(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "project_number", name="uq_projects_org_number"),
        CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="latitude"),
        CheckConstraint("longitude IS NULL OR longitude BETWEEN -180 AND 180", name="longitude"),
        CheckConstraint("wizard_step BETWEEN 1 AND 6", name="wizard_step"),
        CheckConstraint(
            "pm_surya_ghar_scheme = false OR country_code = 'IN'", name="scheme_india_only"
        ),
        Index("ix_projects_org_status", "organization_id", "status"),
    )

    client_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clients.id", ondelete="RESTRICT"), index=True
    )
    project_number: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    project_type: Mapped[ProjectType] = mapped_column(string_enum(ProjectType, "project_type"))
    country_code: Mapped[CountryCode] = mapped_column(
        string_enum(CountryCode, "project_country", length=2)
    )
    # Only for projects explicitly flagged for the India residential scheme (blueprint 4.5).
    pm_surya_ghar_scheme: Mapped[bool] = mapped_column(Boolean, default=False)
    currency: Mapped[str] = mapped_column(String(3))
    unit_system: Mapped[UnitSystem] = mapped_column(string_enum(UnitSystem, "project_unit_system"))
    timezone: Mapped[str] = mapped_column(String(64))

    # Location
    address: Mapped[str | None] = mapped_column(Text)
    city_county: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str | None] = mapped_column(String(120))
    state_region: Mapped[str | None] = mapped_column(String(120))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    utility_or_discom: Mapped[str | None] = mapped_column(String(200))
    ahj_name: Mapped[str | None] = mapped_column(String(200))

    # Electrical intake (as reported by the client/site records; never inferred)
    grid_connection: Mapped[GridConnection] = mapped_column(
        string_enum(GridConnection, "grid_connection"), default=GridConnection.NOT_SPECIFIED
    )
    service_voltage_v: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    service_phase: Mapped[ServicePhase] = mapped_column(
        string_enum(ServicePhase, "service_phase"), default=ServicePhase.NOT_SPECIFIED
    )
    frequency_hz: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    target_dc_capacity_w: Mapped[Decimal | None] = mapped_column(Numeric(16, 3))
    target_ac_capacity_w: Mapped[Decimal | None] = mapped_column(Numeric(16, 3))
    existing_service_notes: Mapped[str | None] = mapped_column(Text)
    # Candidate equipment named at intake; the verified catalogue arrives in Sprint 3.
    equipment_intake: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    # Workflow
    status: Mapped[ProjectStatus] = mapped_column(
        string_enum(ProjectStatus, "project_status"), default=ProjectStatus.INTAKE
    )
    priority: Mapped[Priority] = mapped_column(
        string_enum(Priority, "project_priority"), default=Priority.NORMAL
    )
    project_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    # Planned team (blueprint 7.3: the PM assigns an engineer and a checker). Planning data
    # only: the review workflow still enforces its own independence rules (Sprint 10, ADR 0018).
    design_engineer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    qa_checker_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    due_date: Mapped[date | None] = mapped_column(Date)
    permit_submission_date: Mapped[date | None] = mapped_column(Date)
    wizard_step: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str | None] = mapped_column(Text)

    authority_profile: Mapped[ProjectAuthorityProfile | None] = relationship(
        back_populates="project", uselist=False
    )
    deliverables: Mapped[list[ProjectDeliverable]] = relationship(
        back_populates="project", order_by="ProjectDeliverable.position"
    )


class ProjectAuthorityProfile(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """Project-level authority data as entered by the team. Unverified until an engineer links a
    verified jurisdiction profile; `details` holds country-specific fields (see schemas)."""

    __tablename__ = "project_authority_profiles"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), unique=True
    )
    country_code: Mapped[CountryCode] = mapped_column(
        string_enum(CountryCode, "authority_country", length=2)
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Set only by linking a verified jurisdiction profile (rules/models.py).
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jurisdiction_profiles.id", ondelete="RESTRICT")
    )
    profile_version: Mapped[str | None] = mapped_column(String(40))
    verified_status: Mapped[VerifiedStatus] = mapped_column(
        string_enum(VerifiedStatus, "verified_status"), default=VerifiedStatus.UNVERIFIED
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Reviewer acknowledgement that no verified profile exists (blueprint 9.1 step 2).
    unverified_acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    unverified_acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The one published rule pack this project uses (CLAUDE.md rule 17), confirmed applicable
    # by an engineering reviewer (blueprint 3 "reviewer confirmation").
    rule_pack_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rule_packs.id", ondelete="RESTRICT")
    )
    rule_pack_selected_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    rule_pack_selected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    project: Mapped[Project] = relationship(back_populates="authority_profile")


class ProjectDeliverable(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "project_deliverables"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    deliverable_type: Mapped[DeliverableType] = mapped_column(
        string_enum(DeliverableType, "deliverable_type")
    )
    description: Mapped[str | None] = mapped_column(String(300))
    position: Mapped[int] = mapped_column(Integer, default=0)
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    format: Mapped[DeliverableFormat] = mapped_column(
        string_enum(DeliverableFormat, "deliverable_format"), default=DeliverableFormat.PDF
    )
    review_level: Mapped[ReviewLevel] = mapped_column(
        string_enum(ReviewLevel, "review_level"), default=ReviewLevel.INDEPENDENT_CHECK
    )
    status: Mapped[DeliverableStatus] = mapped_column(
        string_enum(DeliverableStatus, "deliverable_status"), default=DeliverableStatus.PLANNED
    )
    due_date: Mapped[date | None] = mapped_column(Date)
    # Linked when the document engine issues it (Sprint 7/8).
    issued_document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    project: Mapped[Project] = relationship(back_populates="deliverables")


class ProjectActivityEvent(UUIDPrimaryKey, Base):
    """Project timeline. Append-only: a database trigger rejects UPDATE and DELETE."""

    __tablename__ = "project_activity_events"
    __table_args__ = (Index("ix_project_activity_project_created", "project_id", "created_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    event_type: Mapped[str] = mapped_column(String(80))
    summary: Mapped[str] = mapped_column(String(300))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
