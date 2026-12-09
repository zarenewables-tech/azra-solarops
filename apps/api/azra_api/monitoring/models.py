"""Platform-level monitoring tables (ADR 0019). Not customer data: no organisation owns them."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import UUIDPrimaryKey


class ErrorGroup(UUIDPrimaryKey, Base):
    """Unexpected errors grouped by where they happen.

    Only the exception class, the code location and the route are kept. Exception messages,
    request bodies, headers and user data are never stored, because they can hold personal data
    or secrets (blueprint 22, log redaction).
    """

    __tablename__ = "error_groups"

    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    source: Mapped[str] = mapped_column(String(20))  # "api" or "job"
    exception_type: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(300))
    route: Mapped[str] = mapped_column(String(300))
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_request_id: Mapped[str | None] = mapped_column(String(64))
    last_organization_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    resolution_note: Mapped[str] = mapped_column(String(500), default="")


class MonitoringAlert(UUIDPrimaryKey, Base):
    """One row per alert condition, so an operator is emailed once per problem, not per check."""

    __tablename__ = "monitoring_alerts"

    alert_key: Mapped[str] = mapped_column(String(200), unique=True)
    summary: Mapped[str] = mapped_column(String(300))
    first_sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    send_count: Mapped[int] = mapped_column(Integer, default=1)
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
