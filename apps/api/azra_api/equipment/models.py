"""Equipment catalogue (blueprint 20.3).

The catalogue is organisation-scoped: each company maintains the equipment it uses (see ADR
0004). Ratings are entered by people from datasheets and stay "unverified" until a reviewer
checks them against the attached datasheet. The software never fills in a rating itself.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class EquipmentType(StrEnum):
    MODULE = "module"
    INVERTER = "inverter"
    BATTERY = "battery"
    PCS = "pcs"
    CABLE = "cable"
    PROTECTION = "protection"
    SWITCHGEAR = "switchgear"
    MOUNTING = "mounting"
    TRANSFORMER = "transformer"
    OTHER = "other"


class ManufacturerStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"


class EquipmentManufacturer(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "equipment_manufacturers"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_manufacturer_org_name"),)

    name: Mapped[str] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(300))
    country: Mapped[str | None] = mapped_column(String(2))
    status: Mapped[ManufacturerStatus] = mapped_column(
        string_enum(ManufacturerStatus, "manufacturer_status"), default=ManufacturerStatus.ACTIVE
    )


class EquipmentModel(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "equipment_models"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "manufacturer_id",
            "equipment_type",
            "model_number",
            "datasheet_revision",
            name="uq_equipment_model_identity",
        ),
        Index("ix_equipment_models_org_type", "organization_id", "equipment_type"),
    )

    manufacturer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("equipment_manufacturers.id", ondelete="RESTRICT")
    )
    equipment_type: Mapped[EquipmentType] = mapped_column(
        string_enum(EquipmentType, "equipment_type")
    )
    model_number: Mapped[str] = mapped_column(String(200))
    # Datasheet revision as printed on the datasheet; "" when the datasheet shows none.
    datasheet_revision: Mapped[str] = mapped_column(String(80), default="")
    datasheet_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    specifications: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    notes: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        string_enum(VerificationStatus, "equipment_verification"),
        default=VerificationStatus.UNVERIFIED,
    )
    verification_note: Mapped[str | None] = mapped_column(String(500))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EquipmentCertification(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A certificate or listing record tied to one exact model. Scheme names and certificate
    numbers are copied from the evidence by a person; the software never asserts them."""

    __tablename__ = "equipment_certifications"

    equipment_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("equipment_models.id", ondelete="CASCADE"), index=True
    )
    scheme_or_standard: Mapped[str] = mapped_column(String(200))
    certificate_number: Mapped[str | None] = mapped_column(String(120))
    issuer: Mapped[str | None] = mapped_column(String(200))
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    evidence_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    status: Mapped[VerificationStatus] = mapped_column(
        string_enum(VerificationStatus, "certification_status"),
        default=VerificationStatus.UNVERIFIED,
    )
    review_note: Mapped[str | None] = mapped_column(String(500))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
