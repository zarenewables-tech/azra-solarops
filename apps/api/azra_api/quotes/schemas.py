"""API schemas for tax rates and quotes (ADR 0016)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, PlainSerializer, StringConstraints

from azra_api.core.decimals import PlainDecimal
from azra_api.projects.schemas import PersonRef
from azra_api.quotes.models import DecisionSource, QuoteStatus, TaxRateStatus


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


Money = Annotated[Decimal, PlainSerializer(_money, return_type=str, when_used="json")]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ListItem = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class TaxRateIn(BaseModel):
    code: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
    ]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    country: Literal["IN", "US"]
    rate_percent: Decimal = Field(ge=0, le=100, max_digits=7, decimal_places=4)
    effective_from: date
    effective_to: date | None = None
    source_note: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)
    ]


class TaxRateOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    country: str
    rate_percent: PlainDecimal
    effective_from: date
    effective_to: date | None
    source_note: str
    status: TaxRateStatus
    created_by: PersonRef | None
    created_at: datetime


class LineIn(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    tax_rate_id: uuid.UUID | None = None


class QuoteIn(BaseModel):
    title: Text200
    scope_summary: str = Field(default="", max_length=5000)
    deliverables: list[ListItem] = Field(default_factory=list, max_length=50)
    assumptions: list[ListItem] = Field(default_factory=list, max_length=50)
    exclusions: list[ListItem] = Field(default_factory=list, max_length=50)
    line_items: list[LineIn] = Field(default_factory=list, max_length=100)
    credits_required: int = Field(ge=0, le=10_000)
    valid_until: date


class LineOut(BaseModel):
    description: str
    quantity: PlainDecimal
    unit: str
    unit_price: Money
    amount: Money
    tax_rate_id: uuid.UUID | None
    tax_code: str | None
    tax_name: str | None
    tax_rate_percent: PlainDecimal | None
    tax_amount: Money


class QuoteOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_number: str
    project_name: str
    client_name: str | None
    quote_number: str
    revision: int
    title: str
    scope_summary: str
    deliverables: list[str]
    assumptions: list[str]
    exclusions: list[str]
    line_items: list[LineOut]
    untaxed_lines: int
    currency: str
    subtotal: Money
    tax: Money
    total: Money
    credits_required: int
    valid_until: date
    status: QuoteStatus
    expired: bool
    sent_at: datetime | None
    sent_by: PersonRef | None
    decided_at: datetime | None
    decided_by_name: str | None
    decision_source: DecisionSource | None
    decision_comment: str | None
    decision_statement: str | None
    decision_reference: str | None
    created_by: PersonRef | None
    created_at: datetime
    updated_at: datetime


class QuoteSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_number: str
    project_name: str
    client_name: str | None
    quote_number: str
    revision: int
    title: str
    currency: str
    total: Money
    valid_until: date
    status: QuoteStatus
    expired: bool
    created_at: datetime


class ProjectQuotesOut(BaseModel):
    quotes: list[QuoteOut]
    tax_rates: list[TaxRateOut]
    credit_balance: int
    credits_per_project: int | None
    send_blockers: list[str]


class RecordDecisionIn(BaseModel):
    decision: Literal["approved", "declined"]
    decided_by_name: Text200
    reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)
    ]
    comment: str = Field(default="", max_length=2000)
    confirm: bool = False


class PortalDecisionIn(BaseModel):
    decision: Literal["approved", "declined"]
    comment: str = Field(default="", max_length=2000)
    confirm_statement: bool = False


class PortalQuoteOut(BaseModel):
    """What the client sees: no internal credits or people."""

    id: uuid.UUID
    project_name: str
    project_number: str
    quote_number: str
    revision: int
    title: str
    scope_summary: str
    deliverables: list[str]
    assumptions: list[str]
    exclusions: list[str]
    line_items: list[LineOut]
    currency: str
    subtotal: Money
    tax: Money
    total: Money
    valid_until: date
    status: QuoteStatus
    expired: bool
    sent_at: datetime | None
    decided_at: datetime | None
    decided_by_name: str | None
    decision_comment: str | None
    approve_statement: str
    decline_statement: str
