"""Tax rates and the quote workflow (APP-26; ADR 0016).

Money is Decimal throughout. Each line's amount and tax are rounded half-up to 2 decimal
places; the quote totals are the sums of the rounded lines. Tax rates come only from the
organisation's own tax-rate table (no rate is built in), must belong to the project's country
and be in force on the day the quote is saved or sent.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from azra_api.billing import service as billing
from azra_api.clients.models import Client
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.core.email import Mailer
from azra_api.identity.models import Organization, User
from azra_api.portal.service import notify_client_users
from azra_api.projects.models import Project
from azra_api.projects.service import people_by_id, record_activity
from azra_api.quotes.models import (
    DecisionSource,
    Quote,
    QuoteStatus,
    TaxRate,
    TaxRateStatus,
)
from azra_api.quotes.schemas import (
    LineIn,
    LineOut,
    PortalQuoteOut,
    ProjectQuotesOut,
    QuoteIn,
    QuoteOut,
    QuoteSummary,
    TaxRateIn,
    TaxRateOut,
)

CENT = Decimal("0.01")
# Largest amount the quote columns (NUMERIC(14, 2)) can hold.
MAX_AMOUNT = Decimal("999999999999.99")
NOT_AN_ENGINEERING_APPROVAL = (
    "This is a commercial approval of scope and fee only. It is not an engineering, permit, "
    "utility, DISCOM or authority approval."
)


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def org_today(org: Organization) -> date:
    """Today in the organisation's time zone (validity dates are local dates)."""
    try:
        zone = ZoneInfo(org.timezone)
    except (KeyError, ValueError):  # pragma: no cover - timezone validated at registration
        zone = ZoneInfo("UTC")
    return utcnow().astimezone(zone).date()


# ---- Tax rates -----------------------------------------------------------------------------


def tax_rate_out(db: Session, r: TaxRate) -> TaxRateOut:
    people = people_by_id(db, {r.created_by})
    return TaxRateOut(
        id=r.id,
        code=r.code,
        name=r.name,
        country=r.country,
        rate_percent=r.rate_percent,
        effective_from=r.effective_from,
        effective_to=r.effective_to,
        source_note=r.source_note,
        status=r.status,
        created_by=people.get(r.created_by) if r.created_by else None,
        created_at=r.created_at,
    )


def list_tax_rates(db: Session, org_id: uuid.UUID, country: str | None = None) -> list[TaxRate]:
    stmt = select(TaxRate).where(TaxRate.organization_id == org_id)
    if country:
        stmt = stmt.where(TaxRate.country == country)
    return list(db.scalars(stmt.order_by(TaxRate.country, TaxRate.code, TaxRate.effective_from)))


def create_tax_rate(db: Session, org_id: uuid.UUID, actor: User, body: TaxRateIn) -> TaxRate:
    if body.effective_to is not None and body.effective_to <= body.effective_from:
        raise _invalid("'Until' must be after 'from'.")
    exists = db.scalar(
        select(TaxRate.id).where(
            TaxRate.organization_id == org_id,
            TaxRate.code == body.code,
            TaxRate.effective_from == body.effective_from,
        )
    )
    if exists is not None:
        raise _conflict("A tax rate with this code and start date already exists.")
    rate = TaxRate(organization_id=org_id, created_by=actor.id, **body.model_dump())
    db.add(rate)
    db.flush()
    return rate


def get_tax_rate_or_404(db: Session, org_id: uuid.UUID, rate_id: uuid.UUID) -> TaxRate:
    rate = db.scalar(
        select(TaxRate).where(TaxRate.id == rate_id, TaxRate.organization_id == org_id)
    )
    if rate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tax rate not found.")
    return rate


def retire_tax_rate(rate: TaxRate) -> TaxRate:
    if rate.status != TaxRateStatus.ACTIVE:
        raise _conflict("This tax rate is already retired.")
    rate.status = TaxRateStatus.RETIRED
    return rate


def _in_force(rate: TaxRate, on: date) -> bool:
    return (
        rate.status == TaxRateStatus.ACTIVE
        and rate.effective_from <= on
        and (rate.effective_to is None or on < rate.effective_to)
    )


# ---- Pricing -------------------------------------------------------------------------------


def _price(
    db: Session, project: Project, lines: list[LineIn], on: date
) -> tuple[list[dict[str, Any]], Decimal, Decimal]:
    wanted = {line.tax_rate_id for line in lines if line.tax_rate_id is not None}
    rates = {
        r.id: r
        for r in db.scalars(
            select(TaxRate).where(
                TaxRate.organization_id == project.organization_id, TaxRate.id.in_(wanted)
            )
        )
    }
    out: list[dict[str, Any]] = []
    subtotal = Decimal(0)
    tax = Decimal(0)
    for n, line in enumerate(lines, start=1):
        amount = (line.quantity * line.unit_price).quantize(CENT, ROUND_HALF_UP)
        rate = rates.get(line.tax_rate_id) if line.tax_rate_id else None
        if line.tax_rate_id is not None:
            if rate is None:
                raise _invalid(f"Line {n}: tax rate not found.")
            if rate.country != project.country_code.value:
                raise _invalid(
                    f"Line {n}: tax rate {rate.code} is for {rate.country}, but this project "
                    f"uses the {project.country_code.value} country pack."
                )
            if not _in_force(rate, on):
                raise _invalid(f"Line {n}: tax rate {rate.code} is not in force on {on}.")
        line_tax = (
            (amount * rate.rate_percent / Decimal(100)).quantize(CENT, ROUND_HALF_UP)
            if rate is not None
            else Decimal("0.00")
        )
        subtotal += amount
        tax += line_tax
        if amount > MAX_AMOUNT or subtotal + tax > MAX_AMOUNT:
            raise _invalid(f"Line {n}: the quote total is too large.")
        out.append(
            {
                "description": line.description,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "unit_price": str(line.unit_price.quantize(CENT)),
                "amount": str(amount),
                "tax_rate_id": str(rate.id) if rate else None,
                "tax_code": rate.code if rate else None,
                "tax_name": rate.name if rate else None,
                "tax_rate_percent": str(rate.rate_percent) if rate else None,
                "tax_amount": str(line_tax),
            }
        )
    return out, subtotal.quantize(CENT), tax.quantize(CENT)


def _lines_in(quote: Quote) -> list[LineIn]:
    return [
        LineIn(
            description=line["description"],
            quantity=Decimal(line["quantity"]),
            unit=line["unit"],
            unit_price=Decimal(line["unit_price"]),
            tax_rate_id=uuid.UUID(line["tax_rate_id"]) if line["tax_rate_id"] else None,
        )
        for line in quote.line_items
    ]


# ---- Output --------------------------------------------------------------------------------


def _expired(quote: Quote, today: date) -> bool:
    return quote.status == QuoteStatus.SENT and quote.valid_until < today


def _line_out(line: dict[str, Any]) -> LineOut:
    return LineOut(
        description=line["description"],
        quantity=Decimal(line["quantity"]),
        unit=line["unit"],
        unit_price=Decimal(line["unit_price"]),
        amount=Decimal(line["amount"]),
        tax_rate_id=uuid.UUID(line["tax_rate_id"]) if line["tax_rate_id"] else None,
        tax_code=line["tax_code"],
        tax_name=line["tax_name"],
        tax_rate_percent=Decimal(line["tax_rate_percent"]) if line["tax_rate_percent"] else None,
        tax_amount=Decimal(line["tax_amount"]),
    )


def _client_name(db: Session, client_id: uuid.UUID | None) -> str | None:
    client = db.get(Client, client_id) if client_id else None
    return client.company_name if client else None


def quote_out(db: Session, quote: Quote, project: Project, today: date) -> QuoteOut:
    people = people_by_id(db, {quote.created_by, quote.sent_by})
    return QuoteOut(
        id=quote.id,
        project_id=project.id,
        project_number=project.project_number,
        project_name=project.name,
        client_name=_client_name(db, quote.client_id or project.client_id),
        quote_number=quote.quote_number,
        revision=quote.revision,
        title=quote.title,
        scope_summary=quote.scope_summary,
        deliverables=quote.deliverables,
        assumptions=quote.assumptions,
        exclusions=quote.exclusions,
        line_items=[_line_out(line) for line in quote.line_items],
        untaxed_lines=sum(1 for line in quote.line_items if not line["tax_rate_id"]),
        currency=quote.currency,
        subtotal=quote.subtotal,
        tax=quote.tax,
        total=quote.total,
        credits_required=quote.credits_required,
        valid_until=quote.valid_until,
        status=quote.status,
        expired=_expired(quote, today),
        sent_at=quote.sent_at,
        sent_by=people.get(quote.sent_by) if quote.sent_by else None,
        decided_at=quote.decided_at,
        decided_by_name=quote.decided_by_name,
        decision_source=quote.decision_source,
        decision_comment=quote.decision_comment,
        decision_statement=quote.decision_statement,
        decision_reference=quote.decision_reference,
        created_by=people.get(quote.created_by) if quote.created_by else None,
        created_at=quote.created_at,
        updated_at=quote.updated_at,
    )


def send_blockers(project: Project, quote: Quote | None, today: date) -> list[str]:
    problems: list[str] = []
    if project.client_id is None:
        problems.append("Link the project to a client before sending a quote.")
    if quote is not None:
        if not quote.line_items:
            problems.append("Add at least one fee line.")
        if quote.valid_until < today:
            problems.append("'Valid until' is in the past.")
    return problems


def project_quotes(db: Session, org: Organization, project: Project) -> ProjectQuotesOut:
    today = org_today(org)
    quotes = db.scalars(
        select(Quote)
        .where(Quote.organization_id == org.id, Quote.project_id == project.id)
        .order_by(Quote.quote_number.desc(), Quote.revision.desc())
    ).all()
    plan = billing.charging_plan(db, org.id)
    rates = [
        r for r in list_tax_rates(db, org.id, project.country_code.value) if _in_force(r, today)
    ]
    return ProjectQuotesOut(
        quotes=[quote_out(db, q, project, today) for q in quotes],
        tax_rates=[tax_rate_out(db, r) for r in rates],
        credit_balance=billing.balance(db, org.id),
        credits_per_project=plan[1].credits_per_project if plan else None,
        send_blockers=send_blockers(project, None, today),
    )


def org_quotes(db: Session, org: Organization) -> list[QuoteSummary]:
    today = org_today(org)
    rows = db.execute(
        select(Quote, Project)
        .join(Project, Project.id == Quote.project_id)
        .where(Quote.organization_id == org.id)
        .order_by(Quote.created_at.desc())
    ).all()
    return [
        QuoteSummary(
            id=q.id,
            project_id=p.id,
            project_number=p.project_number,
            project_name=p.name,
            client_name=_client_name(db, q.client_id or p.client_id),
            quote_number=q.quote_number,
            revision=q.revision,
            title=q.title,
            currency=q.currency,
            total=q.total,
            valid_until=q.valid_until,
            status=q.status,
            expired=_expired(q, today),
            created_at=q.created_at,
        )
        for q, p in rows
    ]


# ---- Workflow ------------------------------------------------------------------------------


def get_quote_or_404(
    db: Session, project: Project, quote_id: uuid.UUID, *, for_update: bool = False
) -> Quote:
    stmt = select(Quote).where(
        Quote.id == quote_id,
        Quote.project_id == project.id,
        Quote.organization_id == project.organization_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    quote = db.scalar(stmt)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found.")
    return quote


def _next_number(db: Session, org_id: uuid.UUID) -> str:
    """Q-0001, Q-0002 ... per organisation. Caller holds the organisation row lock."""
    highest = db.scalar(
        select(func.max(cast(func.substring(Quote.quote_number, r"^Q-(\d{1,9})$"), Integer))).where(
            Quote.organization_id == org_id
        )
    )
    return f"Q-{(int(highest or 0) + 1):04d}"


def _apply(db: Session, quote: Quote, project: Project, body: QuoteIn, today: date) -> None:
    lines, subtotal, tax = _price(db, project, body.line_items, today)
    quote.title = body.title
    quote.scope_summary = body.scope_summary.strip()
    quote.deliverables = list(body.deliverables)
    quote.assumptions = list(body.assumptions)
    quote.exclusions = list(body.exclusions)
    quote.line_items = lines
    quote.subtotal = subtotal
    quote.tax = tax
    quote.total = subtotal + tax
    quote.credits_required = body.credits_required
    quote.valid_until = body.valid_until


def create_quote(
    db: Session, org: Organization, project: Project, actor: User, body: QuoteIn, *, ip: str
) -> Quote:
    billing.lock_organization(db, org.id)
    quote = Quote(
        organization_id=org.id,
        created_by=actor.id,
        project_id=project.id,
        client_id=project.client_id,
        quote_number=_next_number(db, org.id),
        revision=0,
        currency=project.currency,
        status=QuoteStatus.DRAFT,
    )
    _apply(db, quote, project, body, org_today(org))
    db.add(quote)
    db.flush()
    record_activity(
        db,
        project,
        actor,
        "quote.created",
        f"Quote {quote.quote_number} drafted",
        {"quote_id": str(quote.id)},
        ip=ip,
    )
    return quote


def _require_draft(quote: Quote) -> None:
    if quote.status != QuoteStatus.DRAFT:
        raise _conflict("Only a draft quote can be changed. Revise it to make a new version.")


def update_quote(
    db: Session, org: Organization, project: Project, quote: Quote, body: QuoteIn
) -> Quote:
    _require_draft(quote)
    _apply(db, quote, project, body, org_today(org))
    return quote


def delete_quote(db: Session, project: Project, quote: Quote, actor: User, *, ip: str) -> None:
    _require_draft(quote)
    record_activity(
        db,
        project,
        actor,
        "quote.deleted",
        f"Draft quote {quote.quote_number} rev {quote.revision} deleted",
        {"quote_id": str(quote.id)},
        ip=ip,
    )
    db.delete(quote)


def send_quote(
    db: Session,
    mailer: Mailer,
    settings: Settings,
    org: Organization,
    project: Project,
    quote: Quote,
    actor: User,
    *,
    ip: str,
) -> Quote:
    _require_draft(quote)
    today = org_today(org)
    problems = send_blockers(project, quote, today)
    if problems:
        raise _invalid(" ".join(problems))
    # Price again: a tax rate may have been retired or ended since the draft was saved.
    lines, subtotal, tax = _price(db, project, _lines_in(quote), today)
    quote.line_items = lines
    quote.subtotal, quote.tax, quote.total = subtotal, tax, subtotal + tax
    quote.client_id = project.client_id
    quote.status = QuoteStatus.SENT
    quote.sent_at = utcnow()
    quote.sent_by = actor.id
    record_activity(
        db,
        project,
        actor,
        "quote.sent",
        f"Quote {quote.quote_number} rev {quote.revision} sent "
        f"({quote.currency} {quote.total:.2f})",
        {"quote_id": str(quote.id)},
        ip=ip,
    )
    db.commit()
    notify_client_users(
        db,
        mailer,
        settings,
        project,
        org.display_name,
        f"Quote {quote.quote_number} for {project.name}",
        f"{org.display_name} sent you quote {quote.quote_number} (revision {quote.revision}) "
        f"for {project.name}: {quote.title}. It is valid until {quote.valid_until}. "
        "You can approve or decline it in the client portal.",
    )
    return quote


def withdraw_quote(db: Session, project: Project, quote: Quote, actor: User, *, ip: str) -> Quote:
    if quote.status != QuoteStatus.SENT:
        raise _conflict("Only a sent quote that has no decision can be withdrawn.")
    quote.status = QuoteStatus.WITHDRAWN
    quote.withdrawn_at = utcnow()
    record_activity(
        db,
        project,
        actor,
        "quote.withdrawn",
        f"Quote {quote.quote_number} rev {quote.revision} withdrawn",
        {"quote_id": str(quote.id)},
        ip=ip,
    )
    return quote


def revise_quote(
    db: Session, org: Organization, project: Project, quote: Quote, actor: User, *, ip: str
) -> Quote:
    if quote.status == QuoteStatus.DRAFT:
        raise _conflict("This quote is still a draft: edit it instead.")
    if quote.status in (QuoteStatus.APPROVED, QuoteStatus.SUPERSEDED):
        raise _conflict(
            "An approved or superseded quote can't be revised. Start a new quote for extra scope."
        )
    newer = db.scalar(
        select(Quote.id).where(
            Quote.organization_id == org.id,
            Quote.quote_number == quote.quote_number,
            Quote.revision > quote.revision,
        )
    )
    if newer is not None:
        raise _conflict("A newer revision of this quote already exists.")
    if quote.status == QuoteStatus.SENT:
        quote.status = QuoteStatus.SUPERSEDED
    new = Quote(
        organization_id=org.id,
        created_by=actor.id,
        project_id=project.id,
        client_id=project.client_id,
        quote_number=quote.quote_number,
        revision=quote.revision + 1,
        supersedes_id=quote.id,
        title=quote.title,
        scope_summary=quote.scope_summary,
        deliverables=list(quote.deliverables),
        assumptions=list(quote.assumptions),
        exclusions=list(quote.exclusions),
        line_items=[dict(line) for line in quote.line_items],
        currency=quote.currency,
        subtotal=quote.subtotal,
        tax=quote.tax,
        total=quote.total,
        credits_required=quote.credits_required,
        valid_until=max(quote.valid_until, org_today(org)),
        status=QuoteStatus.DRAFT,
    )
    db.add(new)
    db.flush()
    record_activity(
        db,
        project,
        actor,
        "quote.revised",
        f"Quote {quote.quote_number} revision {new.revision} drafted",
        {"quote_id": str(new.id), "supersedes_id": str(quote.id)},
        ip=ip,
    )
    return new


def approve_statement(company: str, quote: Quote) -> str:
    return (
        f"{company} approves quote {quote.quote_number} revision {quote.revision} for the scope, "
        f"assumptions, exclusions and fee shown. {NOT_AN_ENGINEERING_APPROVAL}"
    )


def decline_statement(company: str, quote: Quote) -> str:
    return f"{company} declines quote {quote.quote_number} revision {quote.revision}."


def _decide(
    db: Session,
    org: Organization,
    project: Project,
    quote: Quote,
    actor: User,
    *,
    approved: bool,
    decided_by: uuid.UUID | None,
    decided_by_name: str,
    source: DecisionSource,
    comment: str,
    reference: str | None,
    ip: str,
) -> Quote:
    if quote.status != QuoteStatus.SENT:
        raise _conflict("This quote is not waiting for a decision.")
    if approved and _expired(quote, org_today(org)):
        raise _conflict(f"This quote expired on {quote.valid_until}. Ask for a revised quote.")
    company = _client_name(db, quote.client_id) or "The client"
    statement = approve_statement(company, quote) if approved else decline_statement(company, quote)
    if source == DecisionSource.RECORDED:
        statement += f" Recorded by {actor.full_name} from {reference}."
    quote.status = QuoteStatus.APPROVED if approved else QuoteStatus.DECLINED
    quote.decided_at = utcnow()
    quote.decided_by = decided_by
    quote.decided_by_name = decided_by_name
    quote.decision_source = source
    quote.decision_comment = comment.strip() or None
    quote.decision_statement = statement
    quote.decision_reference = reference
    word = "approved" if approved else "declined"
    record_activity(
        db,
        project,
        actor,
        f"quote.{word}",
        f"{company} {word} quote {quote.quote_number} rev {quote.revision}"
        + (" (recorded by the team)" if source == DecisionSource.RECORDED else ""),
        {"quote_id": str(quote.id), "source": source.value},
        ip=ip,
    )
    return quote


def record_decision(
    db: Session,
    org: Organization,
    project: Project,
    quote: Quote,
    actor: User,
    *,
    approved: bool,
    decided_by_name: str,
    reference: str,
    comment: str,
    confirm: bool,
    ip: str,
) -> Quote:
    if not confirm:
        raise _invalid("Confirm that you hold the client's written decision.")
    return _decide(
        db,
        org,
        project,
        quote,
        actor,
        approved=approved,
        decided_by=None,
        decided_by_name=decided_by_name,
        source=DecisionSource.RECORDED,
        comment=comment,
        reference=reference,
        ip=ip,
    )


# ---- Client portal -------------------------------------------------------------------------


def _portal_out(db: Session, quote: Quote, project: Project, today: date) -> PortalQuoteOut:
    company = _client_name(db, quote.client_id) or "The client"
    return PortalQuoteOut(
        id=quote.id,
        project_name=project.name,
        project_number=project.project_number,
        quote_number=quote.quote_number,
        revision=quote.revision,
        title=quote.title,
        scope_summary=quote.scope_summary,
        deliverables=quote.deliverables,
        assumptions=quote.assumptions,
        exclusions=quote.exclusions,
        line_items=[_line_out(line) for line in quote.line_items],
        currency=quote.currency,
        subtotal=quote.subtotal,
        tax=quote.tax,
        total=quote.total,
        valid_until=quote.valid_until,
        status=quote.status,
        expired=_expired(quote, today),
        sent_at=quote.sent_at,
        decided_at=quote.decided_at,
        decided_by_name=quote.decided_by_name,
        decision_comment=quote.decision_comment,
        approve_statement=approve_statement(company, quote),
        decline_statement=decline_statement(company, quote),
    )


def _portal_quotes_stmt(org_id: uuid.UUID, client_id: uuid.UUID) -> Any:
    return (
        select(Quote, Project)
        .join(Project, Project.id == Quote.project_id)
        .where(
            Quote.organization_id == org_id,
            Quote.client_id == client_id,
            Project.client_id == client_id,
            Quote.status != QuoteStatus.DRAFT,
        )
    )


def portal_quotes(db: Session, org: Organization, client_id: uuid.UUID) -> list[PortalQuoteOut]:
    today = org_today(org)
    rows = db.execute(
        _portal_quotes_stmt(org.id, client_id).order_by(
            Quote.sent_at.desc(), Quote.quote_number.desc()
        )
    ).all()
    return [_portal_out(db, q, p, today) for q, p in rows]


def portal_decide(
    db: Session,
    org: Organization,
    client_id: uuid.UUID,
    quote_id: uuid.UUID,
    actor: User,
    *,
    approved: bool,
    comment: str,
    confirm: bool,
    ip: str,
) -> None:
    row = db.execute(
        _portal_quotes_stmt(org.id, client_id).where(Quote.id == quote_id).with_for_update(of=Quote)
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found.")
    quote, project = row
    if not confirm:
        raise _invalid("Confirm the statement to record your decision.")
    if not approved and len(comment.strip()) < 3:
        raise _invalid("Tell the team why you are declining, so they can revise the quote.")
    _decide(
        db,
        org,
        project,
        quote,
        actor,
        approved=approved,
        decided_by=actor.id,
        decided_by_name=actor.full_name,
        source=DecisionSource.PORTAL,
        comment=comment,
        reference=None,
        ip=ip,
    )
