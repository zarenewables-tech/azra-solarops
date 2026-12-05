"""Payment requests ("invoices"), online payment and provider webhooks (ADR 0017).

An invoice is Azra's payment request to an organisation, in the organisation's market currency
(INR for India, USD for the US). Azra enters the tax percentage and its source; nothing is
built in. When an invoice is paid, by a verified provider webhook or recorded by Azra, it is
marked paid once and its project credits are added to the ledger once.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Integer, cast, func, select, text
from sqlalchemy.orm import Session

from azra_api.billing import payments
from azra_api.billing.models import (
    BillingEvent,
    BillingEventStatus,
    CreditEvent,
    Invoice,
    InvoiceStatus,
    PaymentProvider,
)
from azra_api.billing.schemas import (
    BillingEventOut,
    InvoiceIn,
    InvoiceLineOut,
    InvoiceOut,
)
from azra_api.billing.service import lock_organization, post_entry
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.identity.models import Organization, User

CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("999999999999.99")


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def currency_for(org: Organization) -> str:
    return "INR" if org.registration_country == "IN" else "USD"


def _price(body: InvoiceIn) -> tuple[list[dict[str, Any]], Decimal, Decimal]:
    lines: list[dict[str, Any]] = []
    subtotal = Decimal(0)
    for line in body.line_items:
        amount = (line.quantity * line.unit_price).quantize(CENT, ROUND_HALF_UP)
        subtotal += amount
        lines.append(
            {
                "description": line.description,
                "quantity": str(line.quantity),
                "unit_price": str(line.unit_price.quantize(CENT)),
                "amount": str(amount),
            }
        )
    tax = (subtotal * body.tax_percent / Decimal(100)).quantize(CENT, ROUND_HALF_UP)
    if subtotal + tax > MAX_AMOUNT:
        raise _invalid("The invoice total is too large.")
    if body.tax_percent > 0 and len(body.tax_note.strip()) < 3:
        raise _invalid("Say where the tax percentage comes from.")
    return lines, subtotal.quantize(CENT), tax


def invoice_out(db: Session, settings: Settings, inv: Invoice) -> InvoiceOut:
    org = db.get(Organization, inv.organization_id)
    provider = payments.provider_for(inv.currency)
    return InvoiceOut(
        id=inv.id,
        organization_id=inv.organization_id,
        organization_name=org.display_name if org else "",
        invoice_number=inv.invoice_number,
        description=inv.description,
        line_items=[
            InvoiceLineOut(
                description=line["description"],
                quantity=Decimal(line["quantity"]),
                unit_price=Decimal(line["unit_price"]),
                amount=Decimal(line["amount"]),
            )
            for line in inv.line_items
        ],
        currency=inv.currency,
        subtotal=inv.subtotal,
        tax_percent=inv.tax_percent,
        tax_note=inv.tax_note,
        tax=inv.tax,
        total=inv.total,
        credits_to_grant=inv.credits_to_grant,
        status=inv.status.value,
        issued_at=inv.issued_at,
        due_date=inv.due_date,
        provider=inv.provider.value,
        online_payment=inv.status == InvoiceStatus.ISSUED
        and payments.configured(settings, provider),
        checkout_url=inv.checkout_url if inv.status == InvoiceStatus.ISSUED else None,
        paid_at=inv.paid_at,
        payment_reference=inv.payment_reference,
        voided_at=inv.voided_at,
        void_reason=inv.void_reason,
        created_at=inv.created_at,
    )


def list_invoices(db: Session, org_id: uuid.UUID, *, include_drafts: bool) -> list[Invoice]:
    stmt = select(Invoice).where(Invoice.organization_id == org_id)
    if not include_drafts:
        stmt = stmt.where(Invoice.status != InvoiceStatus.DRAFT)
    return list(db.scalars(stmt.order_by(Invoice.created_at.desc())))


def get_invoice_or_404(
    db: Session, invoice_id: uuid.UUID, *, org_id: uuid.UUID | None = None, lock: bool = False
) -> Invoice:
    stmt = select(Invoice).where(Invoice.id == invoice_id)
    if org_id is not None:
        stmt = stmt.where(Invoice.organization_id == org_id)
    if lock:
        stmt = stmt.with_for_update()
    inv = db.scalar(stmt)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    return inv


def _apply(inv: Invoice, body: InvoiceIn) -> None:
    lines, subtotal, tax = _price(body)
    inv.description = body.description
    inv.line_items = lines
    inv.subtotal = subtotal
    inv.tax_percent = body.tax_percent
    inv.tax_note = body.tax_note.strip()
    inv.tax = tax
    inv.total = subtotal + tax
    inv.credits_to_grant = body.credits_to_grant
    inv.due_date = body.due_date


def create_invoice(db: Session, org: Organization, actor: User, body: InvoiceIn) -> Invoice:
    inv = Invoice(
        organization_id=org.id,
        created_by=actor.id,
        currency=currency_for(org),
        status=InvoiceStatus.DRAFT,
        provider=PaymentProvider.MANUAL,
    )
    _apply(inv, body)
    db.add(inv)
    db.flush()
    return inv


def _require_draft(inv: Invoice) -> None:
    if inv.status != InvoiceStatus.DRAFT:
        raise _conflict("Only a draft invoice can be changed or deleted.")


def update_invoice(inv: Invoice, body: InvoiceIn) -> Invoice:
    _require_draft(inv)
    _apply(inv, body)
    return inv


def delete_invoice(db: Session, inv: Invoice) -> None:
    _require_draft(inv)
    db.delete(inv)


def _next_number(db: Session, prefix: str) -> str:
    # One numbering for the platform; the advisory lock serialises concurrent issues.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('azra_invoice_number'))"))
    pattern = "^" + "".join(f"[{c}]" if c.isalnum() else f"\\{c}" for c in prefix) + r"(\d{1,9})$"
    highest = db.scalar(
        select(func.max(cast(func.substring(Invoice.invoice_number, pattern), Integer)))
    )
    return f"{prefix}{(int(highest or 0) + 1):06d}"


def issue_invoice(db: Session, settings: Settings, inv: Invoice) -> Invoice:
    _require_draft(inv)
    inv.invoice_number = _next_number(db, settings.invoice_number_prefix)
    inv.issued_at = utcnow()
    inv.status = InvoiceStatus.ISSUED
    provider = payments.provider_for(inv.currency)
    inv.provider = provider if payments.configured(settings, provider) else PaymentProvider.MANUAL
    return inv


def start_payment(db: Session, settings: Settings, http: payments.Http, inv: Invoice) -> str:
    if inv.status != InvoiceStatus.ISSUED:
        raise _conflict("This invoice is not waiting for payment.")
    provider = payments.provider_for(inv.currency)
    if not payments.configured(settings, provider):
        raise _conflict(
            "Online payment is not set up yet. Pay by bank transfer as Azra's invoice says."
        )
    if inv.checkout_url and inv.provider == provider:
        return inv.checkout_url
    try:
        checkout = payments.create_checkout(
            settings,
            http,
            provider=provider,
            invoice_id=str(inv.id),
            invoice_number=inv.invoice_number or "",
            description=inv.description,
            currency=inv.currency,
            total=inv.total,
            return_url=f"{settings.web_base_url.rstrip('/')}/billing",
        )
    except payments.PaymentError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    inv.provider = provider
    inv.provider_checkout_id = checkout.checkout_id
    inv.checkout_url = checkout.url
    return checkout.url


def mark_paid(db: Session, inv: Invoice, actor: User | None, reference: str) -> Invoice:
    if inv.status != InvoiceStatus.ISSUED:
        raise _conflict("Only an issued, unpaid invoice can be marked paid.")
    lock_organization(db, inv.organization_id)
    inv.status = InvoiceStatus.PAID
    inv.paid_at = utcnow()
    inv.payment_reference = reference
    if inv.credits_to_grant > 0:
        post_entry(
            db,
            org_id=inv.organization_id,
            actor=actor,
            event=CreditEvent.PURCHASE,
            delta=inv.credits_to_grant,
            description=f"Credits from paid invoice {inv.invoice_number}",
            key=f"invoice-paid:{inv.id}",
            provider_reference=reference,
        )
    return inv


def void_invoice(inv: Invoice, reason: str) -> Invoice:
    if inv.status != InvoiceStatus.ISSUED:
        raise _conflict("Only an issued, unpaid invoice can be voided. Delete a draft instead.")
    inv.status = InvoiceStatus.VOID
    inv.voided_at = utcnow()
    inv.void_reason = reason
    return inv


# ---- Webhooks ------------------------------------------------------------------------------


def handle_webhook(
    db: Session,
    *,
    provider: PaymentProvider,
    event_id: str,
    body: bytes,
    parsed: payments.ParsedEvent,
) -> BillingEvent:
    """Record a verified provider event once, and mark its invoice paid when it matches."""
    event_id = event_id[:120]
    existing = db.scalar(
        select(BillingEvent).where(
            BillingEvent.provider == provider, BillingEvent.event_id == event_id
        )
    )
    if existing is not None:
        return existing
    inv: Invoice | None = None
    if parsed.invoice_id:
        try:
            invoice_uuid = uuid.UUID(str(parsed.invoice_id))
        except ValueError:
            invoice_uuid = None
        if invoice_uuid is not None:
            inv = db.scalar(select(Invoice).where(Invoice.id == invoice_uuid).with_for_update())
    # Re-check under the invoice lock: a concurrent delivery of the same event may have won.
    existing = db.scalar(
        select(BillingEvent).where(
            BillingEvent.provider == provider, BillingEvent.event_id == event_id
        )
    )
    if existing is not None:
        return existing
    state, detail = _match(parsed, inv, provider)
    if state == BillingEventStatus.PROCESSED and inv is not None:
        mark_paid(db, inv, None, parsed.payment_reference or event_id)
    event = BillingEvent(
        provider=provider,
        event_id=event_id,
        event_type=parsed.event_type,
        payload_sha256=hashlib.sha256(body).hexdigest(),
        summary=parsed.summary(),
        status=state,
        detail=detail,
        organization_id=inv.organization_id if inv else None,
        invoice_id=inv.id if inv else None,
    )
    db.add(event)
    db.flush()
    return event


def _match(
    parsed: payments.ParsedEvent, inv: Invoice | None, provider: PaymentProvider
) -> tuple[BillingEventStatus, str]:
    if not parsed.paid:
        return BillingEventStatus.IGNORED, "Not a completed payment."
    if inv is None:
        return BillingEventStatus.NEEDS_REVIEW, "No invoice matches this payment."
    if inv.status == InvoiceStatus.PAID:
        return BillingEventStatus.IGNORED, "The invoice is already paid."
    problems = []
    if inv.status != InvoiceStatus.ISSUED:
        problems.append(f"the invoice is {inv.status.value}")
    if inv.provider != provider or inv.provider_checkout_id != parsed.checkout_id:
        problems.append("the payment link does not match the invoice")
    if parsed.amount_minor != payments.minor_units(inv.total):
        problems.append("the amount paid differs from the invoice total")
    if parsed.currency != inv.currency:
        problems.append("the currency differs from the invoice")
    if problems:
        return BillingEventStatus.NEEDS_REVIEW, ("Check this payment: " + "; ".join(problems))[:500]
    return BillingEventStatus.PROCESSED, f"Invoice {inv.invoice_number} marked paid."


def parse_body(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Body is not JSON.") from exc
    if not isinstance(data, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Body is not a JSON object.")
    return data


def events_out(db: Session, limit: int = 200) -> list[BillingEventOut]:
    rows = db.execute(
        select(BillingEvent, Invoice.invoice_number)
        .outerjoin(Invoice, Invoice.id == BillingEvent.invoice_id)
        .order_by(BillingEvent.received_at.desc())
        .limit(limit)
    ).all()
    return [
        BillingEventOut(
            id=e.id,
            provider=e.provider.value,
            event_id=e.event_id,
            event_type=e.event_type,
            status=e.status.value,
            detail=e.detail,
            organization_id=e.organization_id,
            invoice_id=e.invoice_id,
            invoice_number=number,
            received_at=e.received_at,
        )
        for e, number in rows
    ]


# ---- Export --------------------------------------------------------------------------------

EXPORT_NOTE = (
    "Azra SolarOps payment requests. Not statutory tax invoices: issue tax invoices from "
    "Azra's accounting system."
)


def _safe(value: str) -> str:
    """Stop spreadsheet formula injection in exported text."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def export_csv(db: Session, start: date | None, end: date | None) -> str:
    stmt = (
        select(Invoice, Organization)
        .join(Organization, Organization.id == Invoice.organization_id)
        .where(Invoice.status != InvoiceStatus.DRAFT)
    )
    rows = db.execute(stmt.order_by(Invoice.issued_at, Invoice.invoice_number)).all()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([EXPORT_NOTE])
    writer.writerow(
        [
            "invoice_number",
            "issued_on",
            "organisation",
            "country",
            "description",
            "currency",
            "subtotal",
            "tax_percent",
            "tax_source",
            "tax",
            "total",
            "status",
            "due_date",
            "paid_on",
            "payment_reference",
            "provider",
            "credits_granted",
        ]
    )
    for inv, org in rows:
        issued = inv.issued_at.date() if inv.issued_at else None
        if issued is None or (start and issued < start) or (end and issued > end):
            continue
        writer.writerow(
            [
                inv.invoice_number,
                issued.isoformat(),
                _safe(org.legal_name),
                org.registration_country,
                _safe(inv.description),
                inv.currency,
                f"{inv.subtotal:.2f}",
                format(inv.tax_percent.normalize(), "f"),
                _safe(inv.tax_note),
                f"{inv.tax:.2f}",
                f"{inv.total:.2f}",
                inv.status.value,
                inv.due_date.isoformat(),
                inv.paid_at.date().isoformat() if inv.paid_at else "",
                _safe(inv.payment_reference or ""),
                inv.provider.value,
                inv.credits_to_grant if inv.status == InvoiceStatus.PAID else 0,
            ]
        )
    return out.getvalue()
