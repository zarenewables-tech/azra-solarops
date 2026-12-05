"""Standards register and versioned rule packs (blueprint 20.5).

These are platform reference data, not customer-owned records: they have no
``organization_id`` and only platform admins (``users.is_platform_admin``) may write them.
Organisation members read published packs and select one for a project.

- ``standards_sources`` holds metadata only (publisher, title, edition, URL, access notes). The
  platform never stores the text of a copyrighted standard.
- ``rule_packs`` is one row per version. A pack moves draft → in_review → published → retired.
  A published or retired pack is locked by a database trigger; the only change allowed is
  retiring a published pack. Corrections are a new version.
- ``rule_pack_rules`` can change only while their pack is a draft (also enforced by trigger).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class SourceStatus(StrEnum):
    REGISTERED = "registered"  # metadata recorded; edition and access not yet confirmed
    VERIFIED = "verified"  # a reviewer confirmed the edition, amendments and access
    SUPERSEDED = "superseded"


class SourceRegion(StrEnum):
    IN = "IN"
    US = "US"
    INTERNATIONAL = "INTL"


class PackStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    PUBLISHED = "published"
    RETIRED = "retired"


class JurisdictionLevel(StrEnum):
    NATIONAL = "national"
    STATE = "state"
    UTILITY = "utility"
    LOCAL = "local"


def _user_fk() -> Any:
    return ForeignKey("users.id", ondelete="RESTRICT")


class StandardsSource(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "standards_sources"
    __table_args__ = (
        UniqueConstraint("publisher", "document_id", "edition", name="uq_standards_source"),
        CheckConstraint(
            "status <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name="verified_has_reviewer",
        ),
    )

    region: Mapped[SourceRegion] = mapped_column(string_enum(SourceRegion, "source_region", 4))
    publisher: Mapped[str] = mapped_column(String(200))
    document_title: Mapped[str] = mapped_column(String(500))
    document_id: Mapped[str] = mapped_column(String(200))
    edition: Mapped[str] = mapped_column(String(200), default="")
    amendment: Mapped[str] = mapped_column(String(300), default="")
    source_url: Mapped[str | None] = mapped_column(String(1000))
    access_date: Mapped[date | None] = mapped_column(Date)
    copyright_access_notes: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[SourceStatus] = mapped_column(
        string_enum(SourceStatus, "source_status"), default=SourceStatus.REGISTERED
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_note: Mapped[str] = mapped_column(Text, default="")


class RulePack(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "rule_packs"
    __table_args__ = (
        UniqueConstraint("pack_key", "version", name="uq_rule_pack_version"),
        CheckConstraint("country_code IN ('IN', 'US')", name="country_code_known"),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from",
            name="effective_range",
        ),
        CheckConstraint(
            "status NOT IN ('published', 'retired') OR (approved_by IS NOT NULL AND"
            " approved_at IS NOT NULL AND submitted_by IS NOT NULL AND approved_by <>"
            " submitted_by AND content IS NOT NULL AND content_sha256 IS NOT NULL AND"
            " effective_from IS NOT NULL)",
            name="published_is_approved",
        ),
        Index("ix_rule_packs_country_status", "country_code", "status"),
    )

    # Stable identity across versions, e.g. "in-national-baseline".
    pack_key: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(30))
    country_code: Mapped[str] = mapped_column(String(2))
    scope: Mapped[str] = mapped_column(String(200), default="")
    jurisdiction_level: Mapped[JurisdictionLevel] = mapped_column(
        string_enum(JurisdictionLevel, "jurisdiction_level")
    )
    jurisdiction_key: Mapped[str] = mapped_column(String(120), default="")
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    change_summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[PackStatus] = mapped_column(
        string_enum(PackStatus, "rule_pack_status"), default=PackStatus.DRAFT
    )
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rule_packs.id", ondelete="RESTRICT")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str] = mapped_column(Text, default="")
    retired_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Frozen at approval: the exact calculation input every run with this pack receives.
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    # Test-case results recorded at approval (the publish evidence).
    test_report: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)


class RulePackRule(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "rule_pack_rules"
    __table_args__ = (Index("ix_rule_pack_rules_pack", "rule_pack_id"),)

    rule_pack_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rule_packs.id", ondelete="CASCADE")
    )
    rule_key: Mapped[str] = mapped_column(String(80))
    rule_description: Mapped[str] = mapped_column(Text, default="")
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("standards_sources.id", ondelete="RESTRICT")
    )
    # Clause or table exactly as printed in the source, typed by a person; never generated.
    source_clause_reference: Mapped[str] = mapped_column(String(300), default="")
    # [{"name": str, "input": {...}, "expected": {...}}]
    test_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    test_case_reference: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())


class ProfileStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    VERIFIED = "verified"
    WITHDRAWN = "withdrawn"


class JurisdictionProfile(UUIDPrimaryKey, Timestamps, Base):
    """A versioned state/DISCOM (India) or AHJ/utility (US) profile (blueprint 4.2, 5.2, 20.5).

    Records what a competent reviewer confirmed for one jurisdiction: the authority and
    utility, the adopted code editions with evidence, and the submission checklist. Like rule
    packs it is platform data, verified by a second platform admin, locked once verified, and
    due for re-review on ``review_due_at``. After that date projects show it as expired.
    """

    __tablename__ = "jurisdiction_profiles"
    __table_args__ = (
        UniqueConstraint("profile_key", "profile_version", name="uq_jurisdiction_profile_version"),
        CheckConstraint("country_code IN ('IN', 'US')", name="country_code_known"),
        CheckConstraint(
            "status NOT IN ('verified', 'withdrawn') OR (verified_by IS NOT NULL AND"
            " verified_at IS NOT NULL AND submitted_by IS NOT NULL AND verified_by <>"
            " submitted_by AND review_due_at IS NOT NULL)",
            name="verified_is_reviewed",
        ),
        Index("ix_jurisdiction_profiles_country_status", "country_code", "status"),
    )

    profile_key: Mapped[str] = mapped_column(String(80))
    profile_version: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    country_code: Mapped[str] = mapped_column(String(2))
    jurisdiction_level: Mapped[JurisdictionLevel] = mapped_column(
        string_enum(JurisdictionLevel, "profile_jurisdiction_level")
    )
    state_region: Mapped[str] = mapped_column(String(120), default="")
    county_city: Mapped[str] = mapped_column(String(120), default="")
    # India: electrical inspector / CEIG office; US: AHJ / building department.
    authority_name: Mapped[str] = mapped_column(String(200), default="")
    # India: DISCOM / distribution licensee; US: utility / interconnection provider.
    utility_name: Mapped[str] = mapped_column(String(200), default="")
    # India: SERC; US: state adopting body. Free text as the evidence names it.
    regulator_name: Mapped[str] = mapped_column(String(200), default="")
    # [{"code", "edition", "amendments", "adopted_from", "evidence"}]
    code_editions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # [{"item", "evidence"}] — the authority's/utility's submission checklist, as published.
    checklist_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # [{"label", "url", "accessed"}]
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    recommended_rule_pack_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rule_packs.id", ondelete="RESTRICT")
    )
    change_summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[ProfileStatus] = mapped_column(
        string_enum(ProfileStatus, "jurisdiction_profile_status"), default=ProfileStatus.DRAFT
    )
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jurisdiction_profiles.id", ondelete="RESTRICT")
    )
    review_due_at: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str] = mapped_column(Text, default="")
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), _user_fk())
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
