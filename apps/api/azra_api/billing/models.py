"""Plans, subscriptions and the project-credit ledger (blueprint 20.7, 28; ADR 0015).

Prices, included credits and credit costs are data with effective dates, entered by Azra's
platform administrators; nothing commercial is hard-coded. Plans never change once they are
offered (database trigger): a new price is a new plan version. The credit ledger is append-only
(database trigger) and every entry carries the balance after it and a unique idempotency key,
so a charge is recorded once even when a request is retried.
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
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class PlanStatus(StrEnum):
    DRAFT = "draft"  # being prepared; not offered
    ACTIVE = "active"  # offered from effective_from
    RETIRED = "retired"  # no longer offered; existing subscriptions keep it


class BillingInterval(StrEnum):
    MONTH = "month"
    YEAR = "year"


class Plan(UUIDPrimaryKey, Timestamps, Base):
    """A market-specific plan version. ``plan_code`` + ``version`` is unique."""

    __tablename__ = "plans"
    __table_args__ = (
        UniqueConstraint("plan_code", "version", name="uq_plans_code_version"),
        CheckConstraint("market_country IN ('IN', 'US')", name="market_known"),
        CheckConstraint("base_price >= 0", name="price_not_negative"),
        CheckConstraint(
            "included_seats >= 0 AND included_credits >= 0", name="inclusions_not_negative"
        ),
        CheckConstraint(
            "credits_per_project >= 0 AND credits_per_revision >= 0", name="costs_not_negative"
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range"
        ),
    )

    plan_code: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    market_country: Mapped[str] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(1000), default="")
    billing_interval: Mapped[BillingInterval] = mapped_column(
        string_enum(BillingInterval, "billing_interval")
    )
    base_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    # Whether the price includes tax is stated, never assumed (blueprint 28).
    price_includes_tax: Mapped[bool] = mapped_column(default=False)
    included_seats: Mapped[int] = mapped_column(Integer)
    included_credits: Mapped[int] = mapped_column(Integer)
    credits_per_project: Mapped[int] = mapped_column(Integer)
    credits_per_revision: Mapped[int] = mapped_column(Integer)
    feature_limits: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[PlanStatus] = mapped_column(
        string_enum(PlanStatus, "plan_status"), default=PlanStatus.DRAFT
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )


class SubscriptionStatus(StrEnum):
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"


class Subscription(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """An organisation's plan. ``provider`` is ``manual`` until a payment provider is set up:
    Azra records the plan and invoices outside the software."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        Index(
            "uq_subscriptions_one_live",
            "organization_id",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
        CheckConstraint("period_end > period_start", name="period_range"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="RESTRICT")
    )
    provider: Mapped[str] = mapped_column(String(30), default="manual")
    provider_customer_id: Mapped[str | None] = mapped_column(String(120))
    provider_subscription_id: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[SubscriptionStatus] = mapped_column(
        string_enum(SubscriptionStatus, "subscription_status")
    )
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CreditEvent(StrEnum):
    PLAN_GRANT = "plan_grant"  # included credits for a subscription period
    PURCHASE = "purchase"  # credits bought (provider reference required)
    ADJUSTMENT = "adjustment"  # Azra correction, with a reason
    PROJECT_CHARGE = "project_charge"  # a project started engineering
    REVISION_CHARGE = "revision_charge"  # a revision outside the original scope
    REFUND = "refund"  # credits returned for a charge


class CreditLedgerEntry(UUIDPrimaryKey, OrgOwned, Base):
    """Blueprint 20.7 ``credit_ledger``. Append-only; ``balance_after`` chains the entries."""

    __tablename__ = "credit_ledger"
    __table_args__ = (
        UniqueConstraint("organization_id", "entry_number", name="uq_credit_ledger_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_credit_ledger_key"),
        CheckConstraint("credit_delta <> 0", name="delta_not_zero"),
        CheckConstraint("balance_after >= 0", name="balance_not_negative"),
    )

    entry_number: Mapped[int] = mapped_column(Integer)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    design_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="RESTRICT")
    )
    event_type: Mapped[CreditEvent] = mapped_column(string_enum(CreditEvent, "credit_event"))
    credit_delta: Mapped[int] = mapped_column(Integer)
    balance_after: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(500))
    provider_reference: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
