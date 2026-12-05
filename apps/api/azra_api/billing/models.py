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


class InvoiceStatus(StrEnum):
    DRAFT = "draft"  # being prepared by Azra; editable
    ISSUED = "issued"  # sent to the organisation; frozen; payable
    PAID = "paid"  # payment confirmed (provider webhook or recorded by Azra)
    VOID = "void"  # cancelled by Azra; kept


class PaymentProvider(StrEnum):
    MANUAL = "manual"  # bank transfer or other payment recorded by Azra
    RAZORPAY = "razorpay"  # India
    STRIPE = "stripe"  # United States


class Invoice(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """Blueprint 20.7 ``invoices``: Azra's payment request to an organisation (ADR 0017).

    It is not a GST or sales-tax invoice; the statutory tax invoice comes from Azra's
    accounting system. Tax is a percentage Azra enters with its source, never a built-in rate.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("invoice_number", name="uq_invoices_number"),
        CheckConstraint("currency IN ('INR', 'USD')", name="currency_known"),
        CheckConstraint("tax_percent >= 0 AND tax_percent <= 100", name="tax_range"),
        CheckConstraint(
            "subtotal >= 0 AND tax >= 0 AND total = subtotal + tax", name="totals_add_up"
        ),
        CheckConstraint("credits_to_grant >= 0", name="credits_not_negative"),
        CheckConstraint(
            "status <> 'paid' OR (paid_at IS NOT NULL AND payment_reference IS NOT NULL)",
            name="paid_fields",
        ),
        CheckConstraint(
            "status = 'draft' OR (issued_at IS NOT NULL AND invoice_number IS NOT NULL)",
            name="issued_fields",
        ),
    )

    # Assigned when the invoice is issued, so drafts leave no gaps in the numbering.
    invoice_number: Mapped[str | None] = mapped_column(String(40))
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="RESTRICT")
    )
    description: Mapped[str] = mapped_column(String(500))
    # Each line: description, quantity, unit_price, amount (decimal strings).
    line_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    currency: Mapped[str] = mapped_column(String(3))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    tax_note: Mapped[str] = mapped_column(String(300), default="")
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    # Project credits added to the ledger once, when the invoice is paid.
    credits_to_grant: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[InvoiceStatus] = mapped_column(
        string_enum(InvoiceStatus, "invoice_status"), default=InvoiceStatus.DRAFT
    )
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[date] = mapped_column(Date)
    provider: Mapped[PaymentProvider] = mapped_column(
        string_enum(PaymentProvider, "payment_provider"), default=PaymentProvider.MANUAL
    )
    # The provider's payment link / checkout session id and URL, when one was created.
    provider_checkout_id: Mapped[str | None] = mapped_column(String(120))
    checkout_url: Mapped[str | None] = mapped_column(String(500))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_reference: Mapped[str | None] = mapped_column(String(200))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(String(300))


class BillingEventStatus(StrEnum):
    PROCESSED = "processed"  # the invoice was marked paid
    IGNORED = "ignored"  # an event type the platform does not act on
    NEEDS_REVIEW = "needs_review"  # signed, but it doesn't match an invoice: Azra checks it


class BillingEvent(UUIDPrimaryKey, Base):
    """Blueprint 20.7 ``billing_events``: each signed provider webhook, recorded once.

    The unique (provider, event_id) makes a redelivered webhook a no-op. Unsigned or badly
    signed requests are refused and never stored.
    """

    __tablename__ = "billing_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_billing_events_event"),)

    provider: Mapped[PaymentProvider] = mapped_column(
        string_enum(PaymentProvider, "payment_provider")
    )
    event_id: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(80))
    payload_sha256: Mapped[str] = mapped_column(String(64))
    # Only the fields the platform used, never card or bank details.
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[BillingEventStatus] = mapped_column(
        string_enum(BillingEventStatus, "billing_event_status")
    )
    detail: Mapped[str] = mapped_column(String(500), default="")
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="RESTRICT")
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
