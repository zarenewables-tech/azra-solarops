"""API schemas for plans, subscriptions and project credits."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from azra_api.billing.models import (
    BillingInterval,
    CreditEvent,
    PlanStatus,
    SubscriptionStatus,
)
from azra_api.core.decimals import PlainDecimal
from azra_api.projects.schemas import PersonRef

Code = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z0-9][a-z0-9_-]{1,39}$")
]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class PlanIn(BaseModel):
    plan_code: Code
    market_country: Literal["IN", "US"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: str = Field(default="", max_length=1000)
    billing_interval: BillingInterval
    base_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: Currency
    price_includes_tax: bool
    included_seats: int = Field(ge=0, le=100_000)
    included_credits: int = Field(ge=0, le=1_000_000)
    credits_per_project: int = Field(ge=0, le=10_000)
    credits_per_revision: int = Field(ge=0, le=10_000)
    feature_limits: dict[str, Any] = Field(default_factory=dict)
    effective_from: date
    effective_to: date | None = None


class PlanOut(BaseModel):
    id: uuid.UUID
    plan_code: str
    version: int
    market_country: str
    name: str
    description: str
    billing_interval: BillingInterval
    base_price: PlainDecimal
    currency: str
    price_includes_tax: bool
    included_seats: int
    included_credits: int
    credits_per_project: int
    credits_per_revision: int
    feature_limits: dict[str, Any]
    effective_from: date
    effective_to: date | None
    status: PlanStatus
    created_at: datetime


class SubscriptionIn(BaseModel):
    plan_id: uuid.UUID
    period_start: date


class SubscriptionOut(BaseModel):
    id: uuid.UUID
    plan: PlanOut
    provider: str
    status: SubscriptionStatus
    period_start: date
    period_end: date
    cancel_at_period_end: bool
    cancelled_at: datetime | None


class CreditIn(BaseModel):
    event_type: Literal["adjustment", "purchase"]
    credit_delta: int = Field(ge=-1_000_000, le=1_000_000)
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)
    ]
    provider_reference: Annotated[
        str | None, StringConstraints(strip_whitespace=True, max_length=200)
    ] = None
    # A retried request with the same key records nothing new.
    idempotency_key: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=8, max_length=120)
    ]


class RefundIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class LedgerEntryOut(BaseModel):
    id: uuid.UUID
    entry_number: int
    event_type: CreditEvent
    credit_delta: int
    balance_after: int
    description: str
    project_id: uuid.UUID | None
    project_number: str | None
    revision_code: str | None
    provider_reference: str | None
    created_by: PersonRef | None
    created_at: datetime
    refunded: bool


class Reconciliation(BaseModel):
    ok: bool
    entries: int
    total_delta: int
    balance: int
    problems: list[str]


class LedgerPage(BaseModel):
    entries: list[LedgerEntryOut]
    has_more: bool


class BillingOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    registration_country: str
    subscription: SubscriptionOut | None
    balance: int
    charging: str  # plain-language rule for when credits are used
    entries: list[LedgerEntryOut]  # newest page; older pages from the ledger endpoint
    has_more_entries: bool
    reconciliation: Reconciliation


class OrgBillingSummary(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    registration_country: str
    plan_name: str | None
    subscription_status: SubscriptionStatus | None
    balance: int


# ---- Invoices and provider events (ADR 0017) ----------------------------------------------


class InvoiceLineIn(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    quantity: Decimal = Field(gt=0, max_digits=9, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class InvoiceIn(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    line_items: list[InvoiceLineIn] = Field(min_length=1, max_length=50)
    tax_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=7, decimal_places=4)
    # Where the tax percentage comes from; required when tax is charged.
    tax_note: str = Field(default="", max_length=300)
    credits_to_grant: int = Field(default=0, ge=0, le=1_000_000)
    due_date: date


class InvoiceLineOut(BaseModel):
    description: str
    quantity: PlainDecimal
    unit_price: Decimal
    amount: Decimal


class InvoiceOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    invoice_number: str | None
    description: str
    line_items: list[InvoiceLineOut]
    currency: str
    subtotal: Decimal
    tax_percent: PlainDecimal
    tax_note: str
    tax: Decimal
    total: Decimal
    credits_to_grant: int
    status: str
    issued_at: datetime | None
    due_date: date
    provider: str
    online_payment: bool  # a provider is configured for this invoice's currency
    checkout_url: str | None
    paid_at: datetime | None
    payment_reference: str | None
    voided_at: datetime | None
    void_reason: str | None
    created_at: datetime


class MarkPaidIn(BaseModel):
    reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)
    ]


class VoidIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class CheckoutOut(BaseModel):
    checkout_url: str


class BillingEventOut(BaseModel):
    id: uuid.UUID
    provider: str
    event_id: str
    event_type: str
    status: str
    detail: str
    organization_id: uuid.UUID | None
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    received_at: datetime


class PaymentProvidersOut(BaseModel):
    razorpay: bool
    stripe: bool
