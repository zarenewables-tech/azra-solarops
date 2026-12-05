"""Tax rates, quotes and client quote decisions (APP-26; ADR 0016).

Organisation side: /organizations/{org}/tax-rates, /organizations/{org}/quotes and
/organizations/{org}/projects/{project}/quotes. Client portal: /organizations/{org}/portal/quotes.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from azra_api.api.deps import MailerDep
from azra_api.audit import service as audit
from azra_api.billing import service as billing
from azra_api.core.http import client_ip
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.portal.service import require_client_id
from azra_api.projects.service import get_project_or_404
from azra_api.quotes import service
from azra_api.quotes.schemas import (
    PortalDecisionIn,
    PortalQuoteOut,
    ProjectQuotesOut,
    QuoteIn,
    QuoteSummary,
    RecordDecisionIn,
    TaxRateIn,
    TaxRateOut,
)

tax_router = APIRouter(prefix="/organizations/{org_id}/tax-rates", tags=["quotes"])
org_router = APIRouter(prefix="/organizations/{org_id}/quotes", tags=["quotes"])
project_router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/quotes", tags=["quotes"]
)
portal_router = APIRouter(prefix="/organizations/{org_id}/portal/quotes", tags=["portal"])

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.QUOTES_READ))]
CanManage = Annotated[OrgContext, Depends(require_permission(Permission.QUOTES_MANAGE))]
CanTax = Annotated[OrgContext, Depends(require_permission(Permission.TAX_RATES_MANAGE))]
PortalRead = Annotated[OrgContext, Depends(require_permission(Permission.PORTAL_READ))]
PortalDecide = Annotated[OrgContext, Depends(require_permission(Permission.PORTAL_DECIDE))]


# ---- Tax rates -----------------------------------------------------------------------------


@tax_router.get("", response_model=list[TaxRateOut])
def list_tax_rates(ctx: CanRead, db: DbSession) -> list[TaxRateOut]:
    return [service.tax_rate_out(db, r) for r in service.list_tax_rates(db, ctx.organization.id)]


@tax_router.post("", response_model=TaxRateOut, status_code=status.HTTP_201_CREATED)
def create_tax_rate(body: TaxRateIn, request: Request, ctx: CanTax, db: DbSession) -> TaxRateOut:
    rate = service.create_tax_rate(db, ctx.organization.id, ctx.user, body)
    audit.record(
        db,
        "tax_rate.created",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="tax_rate",
        target_id=rate.id,
        details={"code": rate.code, "rate_percent": str(rate.rate_percent)},
        ip_address=client_ip(request),
    )
    db.commit()
    return service.tax_rate_out(db, rate)


@tax_router.post("/{rate_id}/retire", response_model=TaxRateOut)
def retire_tax_rate(rate_id: uuid.UUID, request: Request, ctx: CanTax, db: DbSession) -> TaxRateOut:
    rate = service.retire_tax_rate(service.get_tax_rate_or_404(db, ctx.organization.id, rate_id))
    audit.record(
        db,
        "tax_rate.retired",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="tax_rate",
        target_id=rate.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return service.tax_rate_out(db, rate)


# ---- Quotes --------------------------------------------------------------------------------


@org_router.get("", response_model=list[QuoteSummary])
def list_quotes(ctx: CanRead, db: DbSession) -> list[QuoteSummary]:
    return service.org_quotes(db, ctx.organization)


@project_router.get("", response_model=ProjectQuotesOut)
def project_quotes(project_id: uuid.UUID, ctx: CanRead, db: DbSession) -> ProjectQuotesOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    return service.project_quotes(db, ctx.organization, project)


@project_router.post("", response_model=ProjectQuotesOut, status_code=status.HTTP_201_CREATED)
def create_quote(
    project_id: uuid.UUID, body: QuoteIn, request: Request, ctx: CanManage, db: DbSession
) -> ProjectQuotesOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    service.create_quote(db, ctx.organization, project, ctx.user, body, ip=client_ip(request))
    db.commit()
    return service.project_quotes(db, ctx.organization, project)


@project_router.put("/{quote_id}", response_model=ProjectQuotesOut)
def update_quote(
    project_id: uuid.UUID, quote_id: uuid.UUID, body: QuoteIn, ctx: CanManage, db: DbSession
) -> ProjectQuotesOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    quote = service.get_quote_or_404(db, project, quote_id, for_update=True)
    service.update_quote(db, ctx.organization, project, quote, body)
    db.commit()
    return service.project_quotes(db, ctx.organization, project)


@project_router.delete("/{quote_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quote(
    project_id: uuid.UUID, quote_id: uuid.UUID, request: Request, ctx: CanManage, db: DbSession
) -> Response:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    quote = service.get_quote_or_404(db, project, quote_id, for_update=True)
    service.delete_quote(db, project, quote, ctx.user, ip=client_ip(request))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@project_router.post("/{quote_id}/send", response_model=ProjectQuotesOut)
def send_quote(
    project_id: uuid.UUID,
    quote_id: uuid.UUID,
    request: Request,
    ctx: CanManage,
    db: DbSession,
    settings: AppSettings,
    mailer: MailerDep,
) -> ProjectQuotesOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    quote = service.get_quote_or_404(db, project, quote_id, for_update=True)
    service.send_quote(
        db, mailer, settings, ctx.organization, project, quote, ctx.user, ip=client_ip(request)
    )
    return service.project_quotes(db, ctx.organization, project)


@project_router.post("/{quote_id}/withdraw", response_model=ProjectQuotesOut)
def withdraw_quote(
    project_id: uuid.UUID, quote_id: uuid.UUID, request: Request, ctx: CanManage, db: DbSession
) -> ProjectQuotesOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    quote = service.get_quote_or_404(db, project, quote_id, for_update=True)
    service.withdraw_quote(db, project, quote, ctx.user, ip=client_ip(request))
    db.commit()
    return service.project_quotes(db, ctx.organization, project)


@project_router.post("/{quote_id}/revise", response_model=ProjectQuotesOut)
def revise_quote(
    project_id: uuid.UUID, quote_id: uuid.UUID, request: Request, ctx: CanManage, db: DbSession
) -> ProjectQuotesOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    billing.lock_organization(db, ctx.organization.id)
    quote = service.get_quote_or_404(db, project, quote_id, for_update=True)
    service.revise_quote(db, ctx.organization, project, quote, ctx.user, ip=client_ip(request))
    db.commit()
    return service.project_quotes(db, ctx.organization, project)


@project_router.post("/{quote_id}/decision", response_model=ProjectQuotesOut)
def record_decision(
    project_id: uuid.UUID,
    quote_id: uuid.UUID,
    body: RecordDecisionIn,
    request: Request,
    ctx: CanManage,
    db: DbSession,
) -> ProjectQuotesOut:
    """Record a client decision received outside the software (purchase order, signed letter)."""
    project = get_project_or_404(db, ctx.organization.id, project_id)
    quote = service.get_quote_or_404(db, project, quote_id, for_update=True)
    service.record_decision(
        db,
        ctx.organization,
        project,
        quote,
        ctx.user,
        approved=body.decision == "approved",
        decided_by_name=body.decided_by_name,
        reference=body.reference,
        comment=body.comment,
        confirm=body.confirm,
        ip=client_ip(request),
    )
    db.commit()
    return service.project_quotes(db, ctx.organization, project)


# ---- Client portal -------------------------------------------------------------------------


@portal_router.get("", response_model=list[PortalQuoteOut])
def portal_quotes(ctx: PortalRead, db: DbSession) -> list[PortalQuoteOut]:
    client_id = require_client_id(ctx.membership)
    return service.portal_quotes(db, ctx.organization, client_id)


@portal_router.post("/{quote_id}/decision", response_model=list[PortalQuoteOut])
def portal_decision(
    quote_id: uuid.UUID,
    body: PortalDecisionIn,
    request: Request,
    ctx: PortalDecide,
    db: DbSession,
) -> list[PortalQuoteOut]:
    client_id = require_client_id(ctx.membership)
    service.portal_decide(
        db,
        ctx.organization,
        client_id,
        quote_id,
        ctx.user,
        approved=body.decision == "approved",
        comment=body.comment,
        confirm=body.confirm_statement,
        ip=client_ip(request),
    )
    db.commit()
    return service.portal_quotes(db, ctx.organization, client_id)
