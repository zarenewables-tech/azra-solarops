"""Tax rates and quotes (blueprint 20.7 ``quotes``, APP-26; ADR 0016).

Tax rates are the organisation's own data with a source note and an effective window; nothing
about tax is hard-coded (CLAUDE.md rule 16). A quote line stores a snapshot of the rate it used,
so retiring a rate never changes a sent quote. Once a quote is sent its content is frozen by a
database trigger; a change is a new revision of the same quote number.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class TaxRateStatus(StrEnum):
    ACTIVE = "active"
    RETIRED = "retired"


class TaxRate(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A tax rate the organisation charges, e.g. a GST or sales-tax rate its accountant set."""

    __tablename__ = "tax_rates"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", "effective_from", name="uq_tax_rates_code"),
        CheckConstraint("country IN ('IN', 'US')", name="country_known"),
        CheckConstraint("rate_percent >= 0 AND rate_percent <= 100", name="rate_range"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range"
        ),
    )

    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(2))
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    # Where the rate comes from (notification, accountant's confirmation). Required.
    source_note: Mapped[str] = mapped_column(String(500))
    status: Mapped[TaxRateStatus] = mapped_column(
        string_enum(TaxRateStatus, "tax_rate_status"), default=TaxRateStatus.ACTIVE
    )


class QuoteStatus(StrEnum):
    DRAFT = "draft"  # being prepared; editable, deletable
    SENT = "sent"  # frozen; the client can approve or decline until valid_until
    APPROVED = "approved"  # client approved scope and fee
    DECLINED = "declined"  # client declined
    WITHDRAWN = "withdrawn"  # the organisation withdrew it
    SUPERSEDED = "superseded"  # replaced by a newer revision


class DecisionSource(StrEnum):
    PORTAL = "portal"  # the client decided in the client portal
    RECORDED = "recorded"  # the team recorded a decision received outside the software


class Quote(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "quote_number", "revision", name="uq_quotes_number_revision"
        ),
        CheckConstraint("revision >= 0", name="revision_not_negative"),
        CheckConstraint("credits_required >= 0", name="credits_not_negative"),
        CheckConstraint(
            "subtotal >= 0 AND tax >= 0 AND total = subtotal + tax", name="totals_add_up"
        ),
        CheckConstraint(
            "status = 'draft' OR (sent_at IS NOT NULL AND sent_by IS NOT NULL)", name="sent_fields"
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'declined') OR "
            "(decided_at IS NOT NULL AND decided_by_name IS NOT NULL "
            "AND decision_source IS NOT NULL AND decision_statement IS NOT NULL)",
            name="decision_fields",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    client_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clients.id", ondelete="RESTRICT")
    )
    quote_number: Mapped[str] = mapped_column(String(30))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(200))
    scope_summary: Mapped[str] = mapped_column(Text, default="")
    deliverables: Mapped[list[str]] = mapped_column(JSONB, default=list)
    assumptions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    exclusions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Each line: description, quantity, unit, unit_price, amount, tax snapshot and tax_amount.
    # Money as decimal strings; amounts rounded half-up to 2 places per line (ADR 0016).
    line_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    currency: Mapped[str] = mapped_column(String(3))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    credits_required: Mapped[int] = mapped_column(Integer, default=0)
    valid_until: Mapped[date] = mapped_column(Date)
    status: Mapped[QuoteStatus] = mapped_column(
        string_enum(QuoteStatus, "quote_status"), default=QuoteStatus.DRAFT
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_by_name: Mapped[str | None] = mapped_column(String(200))
    decision_source: Mapped[DecisionSource | None] = mapped_column(
        string_enum(DecisionSource, "quote_decision_source")
    )
    decision_comment: Mapped[str | None] = mapped_column(Text)
    decision_statement: Mapped[str | None] = mapped_column(Text)
    # For a recorded decision: the client's PO, email or letter reference.
    decision_reference: Mapped[str | None] = mapped_column(String(200))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
