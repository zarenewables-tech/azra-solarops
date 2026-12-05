"""Plans, subscriptions and credits (blueprint 21: billing; APP-27; ADR 0015).

Organisation owners and admins read their own billing. Plans, subscriptions and credit
corrections are platform-administrator actions (Azra), audited.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.billing import service
from azra_api.billing.models import CreditEvent
from azra_api.billing.schemas import (
    BillingOut,
    CreditIn,
    LedgerPage,
    OrgBillingSummary,
    PlanIn,
    PlanOut,
    RefundIn,
    SubscriptionIn,
)
from azra_api.core.http import client_ip
from azra_api.identity.deps import (
    AuthenticatedUser,
    DbSession,
    OrgContext,
    PlatformAdmin,
    require_permission,
)
from azra_api.identity.models import Organization, User
from azra_api.identity.roles import Permission

plans_router = APIRouter(prefix="/billing/plans", tags=["billing"])
org_router = APIRouter(prefix="/organizations/{org_id}/billing", tags=["billing"])
admin_router = APIRouter(prefix="/admin/billing", tags=["billing"])

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.BILLING_READ))]


def _audit(
    db: Session,
    request: Request,
    actor: User,
    event: str,
    org_id: uuid.UUID | None,
    target: str,
    target_id: uuid.UUID,
    details: dict[str, Any],
) -> None:
    audit.record(
        db,
        event,
        actor_user_id=actor.id,
        organization_id=org_id,
        target_type=target,
        target_id=target_id,
        details=details,
        ip_address=client_ip(request),
    )


# ---- Plans ---------------------------------------------------------------------------------


@plans_router.get("", response_model=list[PlanOut])
def list_plans(
    current: AuthenticatedUser,
    db: DbSession,
    country: Annotated[Literal["IN", "US"] | None, Query()] = None,
) -> list[PlanOut]:
    """Offered plans; platform administrators also see drafts and retired plans."""
    rows = service.list_plans(db, admin=current.user.is_platform_admin, country=country)
    return [service.plan_out(p) for p in rows]


@plans_router.post("", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(body: PlanIn, request: Request, admin: PlatformAdmin, db: DbSession) -> PlanOut:
    plan = service.create_plan(db, admin.user, body)
    _audit(
        db,
        request,
        admin.user,
        "billing.plan_created",
        None,
        "plan",
        plan.id,
        {"plan_code": plan.plan_code, "version": plan.version, "name": plan.name},
    )
    db.commit()
    return service.plan_out(plan)


@plans_router.put("/{plan_id}", response_model=PlanOut)
def update_plan(
    plan_id: uuid.UUID, body: PlanIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> PlanOut:
    plan = service.update_plan(db, service.get_plan_or_404(db, plan_id), body)
    _audit(
        db,
        request,
        admin.user,
        "billing.plan_updated",
        None,
        "plan",
        plan.id,
        {"plan_code": plan.plan_code, "version": plan.version, **body.model_dump(mode="json")},
    )
    db.commit()
    return service.plan_out(plan)


@plans_router.post("/{plan_id}/publish", response_model=PlanOut)
def publish_plan(
    plan_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> PlanOut:
    plan = service.publish_plan(db, service.get_plan_or_404(db, plan_id))
    _audit(
        db,
        request,
        admin.user,
        "billing.plan_published",
        None,
        "plan",
        plan.id,
        {"plan_code": plan.plan_code, "version": plan.version},
    )
    db.commit()
    return service.plan_out(plan)


@plans_router.post("/{plan_id}/retire", response_model=PlanOut)
def retire_plan(
    plan_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> PlanOut:
    plan = service.retire_plan(db, service.get_plan_or_404(db, plan_id))
    _audit(
        db,
        request,
        admin.user,
        "billing.plan_retired",
        None,
        "plan",
        plan.id,
        {"plan_code": plan.plan_code, "version": plan.version},
    )
    db.commit()
    return service.plan_out(plan)


# ---- An organisation's billing -------------------------------------------------------------


@org_router.get("", response_model=BillingOut)
def get_billing(ctx: CanRead, db: DbSession) -> BillingOut:
    return service.billing(db, ctx.organization)


Before = Annotated[int | None, Query(ge=1, description="Entries numbered below this")]


@org_router.get("/ledger", response_model=LedgerPage)
def get_ledger(ctx: CanRead, db: DbSession, before: Before = None) -> LedgerPage:
    """Every credit movement, newest first, a page at a time."""
    return service.ledger_page(db, ctx.organization, before=before)


# ---- Platform administration ---------------------------------------------------------------


def _org_or_404(db: Session, org_id: uuid.UUID) -> Organization:
    return service.get_org_or_404(db, org_id)


@admin_router.get("/organizations", response_model=list[OrgBillingSummary])
def list_organizations(admin: PlatformAdmin, db: DbSession) -> list[OrgBillingSummary]:
    return service.organizations(db)


@admin_router.get("/organizations/{org_id}", response_model=BillingOut)
def organization_billing(org_id: uuid.UUID, admin: PlatformAdmin, db: DbSession) -> BillingOut:
    return service.billing(db, _org_or_404(db, org_id))


@admin_router.get("/organizations/{org_id}/ledger", response_model=LedgerPage)
def organization_ledger(
    org_id: uuid.UUID, admin: PlatformAdmin, db: DbSession, before: Before = None
) -> LedgerPage:
    return service.ledger_page(db, _org_or_404(db, org_id), before=before)


@admin_router.post(
    "/organizations/{org_id}/subscription",
    response_model=BillingOut,
    status_code=status.HTTP_201_CREATED,
)
def start_subscription(
    org_id: uuid.UUID,
    body: SubscriptionIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
) -> BillingOut:
    plan = service.get_plan_or_404(db, body.plan_id)
    sub = service.start_subscription(db, org_id, plan, body.period_start, admin.user)
    _audit(
        db,
        request,
        admin.user,
        "billing.subscription_started",
        org_id,
        "subscription",
        sub.id,
        {"plan": plan.name, "period_start": body.period_start.isoformat()},
    )
    db.commit()
    return service.billing(db, _org_or_404(db, org_id))


@admin_router.post("/organizations/{org_id}/subscription/renew", response_model=BillingOut)
def renew_subscription(
    org_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> BillingOut:
    sub = service.renew_subscription(db, org_id, admin.user)
    _audit(
        db,
        request,
        admin.user,
        "billing.subscription_renewed",
        org_id,
        "subscription",
        sub.id,
        {"period_start": sub.period_start.isoformat()},
    )
    db.commit()
    return service.billing(db, _org_or_404(db, org_id))


@admin_router.post("/organizations/{org_id}/subscription/cancel", response_model=BillingOut)
def cancel_subscription(
    org_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> BillingOut:
    sub = service.cancel_subscription(db, org_id)
    _audit(
        db,
        request,
        admin.user,
        "billing.subscription_cancelled",
        org_id,
        "subscription",
        sub.id,
        {},
    )
    db.commit()
    return service.billing(db, _org_or_404(db, org_id))


@admin_router.post(
    "/organizations/{org_id}/credits",
    response_model=BillingOut,
    status_code=status.HTTP_201_CREATED,
)
def add_credits(
    org_id: uuid.UUID, body: CreditIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> BillingOut:
    """A credit purchase recorded by Azra (with its payment reference) or a correction."""
    event = CreditEvent(body.event_type)
    entry = service.record_credits(db, org_id, admin.user, event, body)
    _audit(
        db,
        request,
        admin.user,
        f"billing.credits_{event.value}",
        org_id,
        "credit_ledger",
        entry.id,
        {"credit_delta": entry.credit_delta, "description": entry.description},
    )
    db.commit()
    return service.billing(db, _org_or_404(db, org_id))


@admin_router.post(
    "/organizations/{org_id}/credits/{entry_id}/refund",
    response_model=BillingOut,
    status_code=status.HTTP_201_CREATED,
)
def refund_charge(
    org_id: uuid.UUID,
    entry_id: uuid.UUID,
    body: RefundIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
) -> BillingOut:
    entry = service.refund(db, org_id, entry_id, admin.user, body.reason)
    _audit(
        db,
        request,
        admin.user,
        "billing.credits_refunded",
        org_id,
        "credit_ledger",
        entry.id,
        {"credit_delta": entry.credit_delta, "reason": body.reason},
    )
    db.commit()
    return service.billing(db, _org_or_404(db, org_id))
