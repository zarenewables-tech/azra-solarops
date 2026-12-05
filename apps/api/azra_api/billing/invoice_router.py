"""Invoices, online payment and provider webhooks (blueprint 20.7, 21; ADR 0017).

Organisation side: owners and admins see their invoices; owners (``billing.manage``) pay online
when a provider is configured. Azra's platform administrators draft, issue, void and record
payments, export invoices and review provider events. Webhooks carry no session: they are
trusted only after signature verification and are recorded once per provider event id.
"""

from __future__ import annotations

import time
import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.exc import IntegrityError

from azra_api.api.deps import PaymentHttpDep
from azra_api.audit import service as audit
from azra_api.billing import invoicing, payments
from azra_api.billing.models import BillingEvent, PaymentProvider
from azra_api.billing.schemas import (
    BillingEventOut,
    CheckoutOut,
    InvoiceIn,
    InvoiceOut,
    MarkPaidIn,
    PaymentProvidersOut,
    VoidIn,
)
from azra_api.billing.service import get_org_or_404
from azra_api.core.http import client_ip
from azra_api.identity.deps import (
    AppSettings,
    DbSession,
    OrgContext,
    PlatformAdmin,
    require_permission,
)
from azra_api.identity.models import User
from azra_api.identity.roles import Permission

org_router = APIRouter(prefix="/organizations/{org_id}/billing/invoices", tags=["billing"])
admin_router = APIRouter(prefix="/admin/billing", tags=["billing"])
webhook_router = APIRouter(prefix="/billing/webhooks", tags=["billing"])

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.BILLING_READ))]
CanPay = Annotated[OrgContext, Depends(require_permission(Permission.BILLING_MANAGE))]


def _audit(
    db: DbSession,
    request: Request,
    actor: User,
    event: str,
    org_id: uuid.UUID,
    invoice_id: uuid.UUID,
    details: dict[str, Any],
) -> None:
    audit.record(
        db,
        event,
        actor_user_id=actor.id,
        organization_id=org_id,
        target_type="invoice",
        target_id=invoice_id,
        details=details,
        ip_address=client_ip(request),
    )


# ---- Organisation side ---------------------------------------------------------------------


@org_router.get("", response_model=list[InvoiceOut])
def list_invoices(ctx: CanRead, db: DbSession, settings: AppSettings) -> list[InvoiceOut]:
    return [
        invoicing.invoice_out(db, settings, inv)
        for inv in invoicing.list_invoices(db, ctx.organization.id, include_drafts=False)
    ]


@org_router.post("/{invoice_id}/pay", response_model=CheckoutOut)
def pay_invoice(
    invoice_id: uuid.UUID,
    request: Request,
    ctx: CanPay,
    db: DbSession,
    settings: AppSettings,
    http: PaymentHttpDep,
) -> CheckoutOut:
    """Create (or reuse) the provider's payment page for an issued invoice."""
    inv = invoicing.get_invoice_or_404(db, invoice_id, org_id=ctx.organization.id, lock=True)
    url = invoicing.start_payment(db, settings, http, inv)
    _audit(
        db,
        request,
        ctx.user,
        "billing.payment_started",
        inv.organization_id,
        inv.id,
        {"provider": inv.provider.value, "invoice_number": inv.invoice_number},
    )
    db.commit()
    return CheckoutOut(checkout_url=url)


# ---- Azra administration -------------------------------------------------------------------


@admin_router.get("/payment-providers", response_model=PaymentProvidersOut)
def payment_providers(admin: PlatformAdmin, settings: AppSettings) -> PaymentProvidersOut:
    return PaymentProvidersOut(
        razorpay=payments.configured(settings, PaymentProvider.RAZORPAY)
        and settings.razorpay_webhook_secret is not None,
        stripe=payments.configured(settings, PaymentProvider.STRIPE)
        and settings.stripe_webhook_secret is not None,
    )


@admin_router.get("/organizations/{org_id}/invoices", response_model=list[InvoiceOut])
def admin_invoices(
    org_id: uuid.UUID, admin: PlatformAdmin, db: DbSession, settings: AppSettings
) -> list[InvoiceOut]:
    get_org_or_404(db, org_id)
    return [
        invoicing.invoice_out(db, settings, inv)
        for inv in invoicing.list_invoices(db, org_id, include_drafts=True)
    ]


@admin_router.post(
    "/organizations/{org_id}/invoices",
    response_model=InvoiceOut,
    status_code=status.HTTP_201_CREATED,
)
def create_invoice(
    org_id: uuid.UUID,
    body: InvoiceIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    settings: AppSettings,
) -> InvoiceOut:
    org = get_org_or_404(db, org_id)
    inv = invoicing.create_invoice(db, org, admin.user, body)
    _audit(db, request, admin.user, "billing.invoice_drafted", org.id, inv.id, {})
    db.commit()
    return invoicing.invoice_out(db, settings, inv)


@admin_router.put("/invoices/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: uuid.UUID,
    body: InvoiceIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    settings: AppSettings,
) -> InvoiceOut:
    inv = invoicing.update_invoice(invoicing.get_invoice_or_404(db, invoice_id, lock=True), body)
    _audit(
        db,
        request,
        admin.user,
        "billing.invoice_updated",
        inv.organization_id,
        inv.id,
        {"total": f"{inv.total:.2f}"},
    )
    db.commit()
    return invoicing.invoice_out(db, settings, inv)


@admin_router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(
    invoice_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> Response:
    inv = invoicing.get_invoice_or_404(db, invoice_id, lock=True)
    org_id, inv_id = inv.organization_id, inv.id
    invoicing.delete_invoice(db, inv)
    _audit(db, request, admin.user, "billing.invoice_deleted", org_id, inv_id, {})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.post("/invoices/{invoice_id}/issue", response_model=InvoiceOut)
def issue_invoice(
    invoice_id: uuid.UUID,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    settings: AppSettings,
) -> InvoiceOut:
    inv = invoicing.issue_invoice(
        db, settings, invoicing.get_invoice_or_404(db, invoice_id, lock=True)
    )
    _audit(
        db,
        request,
        admin.user,
        "billing.invoice_issued",
        inv.organization_id,
        inv.id,
        {"invoice_number": inv.invoice_number, "total": f"{inv.total:.2f}"},
    )
    db.commit()
    return invoicing.invoice_out(db, settings, inv)


@admin_router.post("/invoices/{invoice_id}/mark-paid", response_model=InvoiceOut)
def mark_paid(
    invoice_id: uuid.UUID,
    body: MarkPaidIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    settings: AppSettings,
) -> InvoiceOut:
    """Record a payment received outside the providers, such as a bank transfer."""
    inv = invoicing.mark_paid(
        db, invoicing.get_invoice_or_404(db, invoice_id, lock=True), admin.user, body.reference
    )
    _audit(
        db,
        request,
        admin.user,
        "billing.invoice_marked_paid",
        inv.organization_id,
        inv.id,
        {"invoice_number": inv.invoice_number, "reference": body.reference},
    )
    db.commit()
    return invoicing.invoice_out(db, settings, inv)


@admin_router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
def void_invoice(
    invoice_id: uuid.UUID,
    body: VoidIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    settings: AppSettings,
) -> InvoiceOut:
    inv = invoicing.void_invoice(
        invoicing.get_invoice_or_404(db, invoice_id, lock=True), body.reason
    )
    _audit(
        db,
        request,
        admin.user,
        "billing.invoice_voided",
        inv.organization_id,
        inv.id,
        {"invoice_number": inv.invoice_number, "reason": body.reason},
    )
    db.commit()
    return invoicing.invoice_out(db, settings, inv)


@admin_router.get("/invoices.csv", response_class=PlainTextResponse)
def export_invoices(
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> Response:
    """Issued, paid and void invoices for Azra's accountant (controlled export)."""
    audit.record(
        db,
        "billing.invoices_exported",
        actor_user_id=admin.user.id,
        details={"from": str(start) if start else None, "to": str(end) if end else None},
        ip_address=client_ip(request),
    )
    db.commit()
    return Response(
        invoicing.export_csv(db, start, end),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="azra-invoices.csv"'},
    )


@admin_router.get("/events", response_model=list[BillingEventOut])
def billing_events(admin: PlatformAdmin, db: DbSession) -> list[BillingEventOut]:
    return invoicing.events_out(db)


# ---- Provider webhooks ---------------------------------------------------------------------


def _record(
    db: DbSession,
    provider: PaymentProvider,
    event_id: str,
    body: bytes,
    parsed: payments.ParsedEvent,
) -> dict[str, str]:
    try:
        event: BillingEvent = invoicing.handle_webhook(
            db, provider=provider, event_id=event_id, body=body, parsed=parsed
        )
        db.commit()
    except IntegrityError:
        # A concurrent delivery of the same event was recorded first.
        db.rollback()
        return {"status": "duplicate"}
    return {"status": event.status.value}


@webhook_router.post("/razorpay")
async def razorpay_webhook(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    signature: Annotated[str | None, Header(alias="X-Razorpay-Signature")] = None,
    event_id: Annotated[str | None, Header(alias="x-razorpay-event-id")] = None,
) -> dict[str, str]:
    if settings.razorpay_webhook_secret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Razorpay is not configured.")
    body = await request.body()
    try:
        payments.verify_razorpay(
            body, signature, settings.razorpay_webhook_secret.get_secret_value()
        )
    except payments.SignatureError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid signature.") from exc
    payload = invoicing.parse_body(body)
    if not event_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing event id.")
    return _record(db, PaymentProvider.RAZORPAY, event_id, body, payments.parse_razorpay(payload))


@webhook_router.post("/stripe")
async def stripe_webhook(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None,
) -> dict[str, str]:
    if settings.stripe_webhook_secret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stripe is not configured.")
    body = await request.body()
    try:
        payments.verify_stripe(
            body,
            signature,
            settings.stripe_webhook_secret.get_secret_value(),
            now=int(time.time()),
            tolerance=settings.payment_webhook_tolerance_seconds,
        )
    except payments.SignatureError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid signature.") from exc
    payload = invoicing.parse_body(body)
    event_id = payload.get("id")
    if not isinstance(event_id, str) or not event_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing event id.")
    return _record(db, PaymentProvider.STRIPE, event_id, body, payments.parse_stripe(payload))
