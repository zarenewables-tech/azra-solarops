"""Plans, subscriptions and the project-credit ledger (blueprint 7.2 step 16, 20.7, 28; ADR 0015).

Rules:
- Plans are data entered by platform administrators. A draft plan may be edited; once offered
  (active) it never changes, and a new price is a new version of the same plan code.
- An organisation has at most one live subscription. Starting a subscription period grants the
  plan's included credits once per period.
- Credits are charged when a project starts engineering (the plan's credits per project), and
  when a new design revision is marked as outside the original scope (credits per revision).
  Without a live subscription nothing is charged, and the billing page says so.
- Every ledger entry has an idempotency key that is unique per organisation, so a retried
  request records nothing new. Entries are serialised per organisation (row lock on the
  organisation), carry the balance after them, and can never make the balance negative.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.billing.models import (
    BillingInterval,
    CreditEvent,
    CreditLedgerEntry,
    Plan,
    PlanStatus,
    Subscription,
    SubscriptionStatus,
)
from azra_api.billing.schemas import (
    BillingOut,
    CreditIn,
    LedgerEntryOut,
    LedgerPage,
    OrgBillingSummary,
    PlanIn,
    PlanOut,
    Reconciliation,
    SubscriptionOut,
)
from azra_api.core.clock import utcnow
from azra_api.design.models import DesignRevision
from azra_api.identity.models import Organization, User
from azra_api.projects.models import Project
from azra_api.projects.service import people_by_id

LEDGER_PAGE = 200


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


# ---- Plans ---------------------------------------------------------------------------------


def plan_out(p: Plan) -> PlanOut:
    return PlanOut.model_validate(p, from_attributes=True)


def list_plans(db: Session, *, admin: bool, country: str | None) -> list[Plan]:
    stmt = select(Plan)
    if not admin:
        stmt = stmt.where(Plan.status == PlanStatus.ACTIVE)
    if country:
        stmt = stmt.where(Plan.market_country == country)
    return list(db.scalars(stmt.order_by(Plan.market_country, Plan.plan_code, Plan.version)))


def get_plan_or_404(db: Session, plan_id: uuid.UUID) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found.")
    return plan


def _check_plan(body: PlanIn) -> None:
    if body.effective_to is not None and body.effective_to <= body.effective_from:
        raise _invalid("The end date must be after the start date.")
    expected = {"IN": "INR", "US": "USD"}[body.market_country]
    if body.currency != expected:
        raise _invalid(f"Plans for {body.market_country} are priced in {expected}.")


def create_plan(db: Session, actor: User, body: PlanIn) -> Plan:
    _check_plan(body)
    db.execute(select(Plan.id).where(Plan.plan_code == body.plan_code).with_for_update())
    latest = db.scalar(select(func.max(Plan.version)).where(Plan.plan_code == body.plan_code))
    plan = Plan(
        **body.model_dump(),
        version=(latest or 0) + 1,
        status=PlanStatus.DRAFT,
        created_by=actor.id,
    )
    db.add(plan)
    db.flush()
    return plan


def update_plan(db: Session, plan: Plan, body: PlanIn) -> Plan:
    if plan.status != PlanStatus.DRAFT:
        raise _conflict("Only a draft plan can be edited. Create a new version instead.")
    if body.plan_code != plan.plan_code:
        raise _invalid("The plan code can't change; create a new plan instead.")
    _check_plan(body)
    for key, value in body.model_dump().items():
        setattr(plan, key, value)
    db.flush()
    return plan


def publish_plan(db: Session, plan: Plan) -> Plan:
    if plan.status != PlanStatus.DRAFT:
        raise _conflict("Only a draft plan can be offered.")
    plan.status = PlanStatus.ACTIVE
    db.flush()
    return plan


def retire_plan(db: Session, plan: Plan) -> Plan:
    if plan.status != PlanStatus.ACTIVE:
        raise _conflict("Only an offered plan can be retired.")
    plan.status = PlanStatus.RETIRED
    db.flush()
    return plan


# ---- Ledger --------------------------------------------------------------------------------


def lock_organization(db: Session, org_id: uuid.UUID) -> Organization:
    org = db.scalar(select(Organization).where(Organization.id == org_id).with_for_update())
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def get_org_or_404(db: Session, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def record_credits(
    db: Session, org_id: uuid.UUID, actor: User, event: CreditEvent, body: CreditIn
) -> CreditLedgerEntry:
    """A purchase recorded by Azra (with its payment or invoice reference) or a correction."""
    if event == CreditEvent.PURCHASE and (body.credit_delta <= 0 or not body.provider_reference):
        raise _invalid("A purchase adds credits and needs the payment or invoice reference.")
    return post_entry(
        db,
        org_id=org_id,
        actor=actor,
        event=event,
        delta=body.credit_delta,
        description=body.description,
        key=f"{event.value}:{body.idempotency_key}",
        provider_reference=body.provider_reference,
    )


def balance(db: Session, org_id: uuid.UUID) -> int:
    last = db.scalar(
        select(CreditLedgerEntry.balance_after)
        .where(CreditLedgerEntry.organization_id == org_id)
        .order_by(CreditLedgerEntry.entry_number.desc())
        .limit(1)
    )
    return last or 0


def post_entry(
    db: Session,
    *,
    org_id: uuid.UUID,
    actor: User | None,
    event: CreditEvent,
    delta: int,
    description: str,
    key: str,
    project_id: uuid.UUID | None = None,
    revision_id: uuid.UUID | None = None,
    subscription_id: uuid.UUID | None = None,
    provider_reference: str | None = None,
) -> CreditLedgerEntry:
    """Record one ledger entry, or return the entry already recorded under ``key``."""
    return _post(
        db,
        org_id=org_id,
        actor=actor,
        event=event,
        delta=delta,
        description=description,
        key=key,
        project_id=project_id,
        revision_id=revision_id,
        subscription_id=subscription_id,
        provider_reference=provider_reference,
    )[0]


def _post(
    db: Session,
    *,
    org_id: uuid.UUID,
    actor: User | None,
    event: CreditEvent,
    delta: int,
    description: str,
    key: str,
    project_id: uuid.UUID | None = None,
    revision_id: uuid.UUID | None = None,
    subscription_id: uuid.UUID | None = None,
    provider_reference: str | None = None,
) -> tuple[CreditLedgerEntry, bool]:
    """Like post_entry, and says whether the entry is new (False for an idempotent repeat)."""
    lock_organization(db, org_id)
    existing = db.scalar(
        select(CreditLedgerEntry).where(
            CreditLedgerEntry.organization_id == org_id,
            CreditLedgerEntry.idempotency_key == key,
        )
    )
    if existing is not None:
        return existing, False
    if delta == 0:
        raise _invalid("A credit entry must change the balance.")
    current = balance(db, org_id)
    if current + delta < 0:
        raise _conflict(
            f"Not enough project credits: this needs {-delta} and the balance is {current}. "
            "Ask your organisation owner to add credits."
        )
    number = (
        db.scalar(
            select(func.max(CreditLedgerEntry.entry_number)).where(
                CreditLedgerEntry.organization_id == org_id
            )
        )
        or 0
    ) + 1
    entry = CreditLedgerEntry(
        organization_id=org_id,
        created_by=actor.id if actor else None,
        entry_number=number,
        project_id=project_id,
        design_revision_id=revision_id,
        subscription_id=subscription_id,
        event_type=event,
        credit_delta=delta,
        balance_after=current + delta,
        description=description,
        provider_reference=provider_reference,
        idempotency_key=key,
    )
    db.add(entry)
    db.flush()
    return entry, True


def live_subscription(db: Session, org_id: uuid.UUID) -> Subscription | None:
    return db.scalar(
        select(Subscription).where(
            Subscription.organization_id == org_id,
            Subscription.status != SubscriptionStatus.CANCELLED,
        )
    )


def _charging_plan(db: Session, org_id: uuid.UUID) -> tuple[Subscription, Plan] | None:
    sub = live_subscription(db, org_id)
    if sub is None:
        return None
    plan = db.get(Plan, sub.plan_id)
    return (sub, plan) if plan is not None else None


def charge_project(db: Session, project: Project, actor: User) -> CreditLedgerEntry | None:
    """Charge the plan's credits per project the first time a project starts engineering.

    Returns the new charge, or None when nothing was charged now (no plan, a plan that charges
    nothing, or the project was already charged earlier)."""
    found = _charging_plan(db, project.organization_id)
    if found is None or found[1].credits_per_project == 0:
        return None
    sub, plan = found
    entry, created = _post(
        db,
        org_id=project.organization_id,
        actor=actor,
        event=CreditEvent.PROJECT_CHARGE,
        delta=-plan.credits_per_project,
        description=f"Project {project.project_number} started engineering ({plan.name})",
        key=f"project-charge:{project.id}",
        project_id=project.id,
        subscription_id=sub.id,
    )
    return entry if created else None


def charge_revision(
    db: Session, project: Project, rev: DesignRevision, actor: User
) -> CreditLedgerEntry | None:
    """Charge a new revision that is outside the original scope (None if nothing was charged)."""
    found = _charging_plan(db, project.organization_id)
    if found is None or found[1].credits_per_revision == 0:
        return None
    sub, plan = found
    entry, created = _post(
        db,
        org_id=project.organization_id,
        actor=actor,
        event=CreditEvent.REVISION_CHARGE,
        delta=-plan.credits_per_revision,
        description=(
            f"Project {project.project_number} revision {rev.revision_code} outside the "
            f"original scope ({plan.name})"
        ),
        key=f"revision-charge:{rev.id}",
        project_id=project.id,
        revision_id=rev.id,
        subscription_id=sub.id,
    )
    return entry if created else None


def refund(
    db: Session, org_id: uuid.UUID, entry_id: uuid.UUID, actor: User, reason: str
) -> CreditLedgerEntry:
    lock_organization(db, org_id)
    entry = db.scalar(
        select(CreditLedgerEntry).where(
            CreditLedgerEntry.id == entry_id, CreditLedgerEntry.organization_id == org_id
        )
    )
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ledger entry not found.")
    if entry.event_type not in (CreditEvent.PROJECT_CHARGE, CreditEvent.REVISION_CHARGE):
        raise _conflict("Only a project or revision charge can be refunded.")
    return post_entry(
        db,
        org_id=org_id,
        actor=actor,
        event=CreditEvent.REFUND,
        delta=-entry.credit_delta,
        description=f"Refund of entry {entry.entry_number}: {reason}",
        key=f"refund:{entry.id}",
        project_id=entry.project_id,
        revision_id=entry.design_revision_id,
        subscription_id=entry.subscription_id,
    )


def reconcile(db: Session, org_id: uuid.UUID) -> Reconciliation:
    """Walk the ledger and check every balance follows from the entries before it."""
    running, total, problems, count = 0, 0, [], 0
    expected_number = 1
    for e in db.scalars(
        select(CreditLedgerEntry)
        .where(CreditLedgerEntry.organization_id == org_id)
        .order_by(CreditLedgerEntry.entry_number)
    ):
        count += 1
        if e.entry_number != expected_number:
            problems.append(f"Entry {expected_number} is missing.")
            expected_number = e.entry_number
        expected_number += 1
        running += e.credit_delta
        total += e.credit_delta
        if e.balance_after != running:
            problems.append(
                f"Entry {e.entry_number}: balance {e.balance_after}, expected {running}."
            )
            running = e.balance_after
    charged: dict[str, int] = {}
    for key in db.scalars(
        select(CreditLedgerEntry.idempotency_key).where(
            CreditLedgerEntry.organization_id == org_id,
            CreditLedgerEntry.event_type.in_(
                [CreditEvent.PROJECT_CHARGE, CreditEvent.REVISION_CHARGE]
            ),
        )
    ):
        charged[key] = charged.get(key, 0) + 1
    problems += [f"{k} was charged {n} times." for k, n in charged.items() if n > 1]
    return Reconciliation(
        ok=not problems,
        entries=count,
        total_delta=total,
        balance=balance(db, org_id),
        problems=problems,
    )


# ---- Subscriptions -------------------------------------------------------------------------


def add_interval(start: date, interval: BillingInterval) -> date:
    months = 1 if interval == BillingInterval.MONTH else 12
    month = start.month - 1 + months
    year, month = start.year + month // 12, month % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _grant(db: Session, sub: Subscription, plan: Plan, actor: User) -> None:
    if plan.included_credits == 0:
        return
    post_entry(
        db,
        org_id=sub.organization_id,
        actor=actor,
        event=CreditEvent.PLAN_GRANT,
        delta=plan.included_credits,
        description=(
            f"{plan.name}: included credits for {sub.period_start.isoformat()} to "
            f"{sub.period_end.isoformat()}"
        ),
        key=f"plan-grant:{sub.id}:{sub.period_start.isoformat()}",
        subscription_id=sub.id,
    )


def start_subscription(
    db: Session, org_id: uuid.UUID, plan: Plan, period_start: date, actor: User
) -> Subscription:
    org = lock_organization(db, org_id)
    if plan.status != PlanStatus.ACTIVE:
        raise _conflict("Only an offered plan can be assigned.")
    if plan.market_country != org.registration_country:
        raise _conflict(
            f"This plan is for {plan.market_country}; the organisation is registered in "
            f"{org.registration_country}."
        )
    if period_start < plan.effective_from or (
        plan.effective_to is not None and period_start >= plan.effective_to
    ):
        raise _conflict("The plan is not offered on that start date.")
    if live_subscription(db, org_id) is not None:
        raise _conflict("The organisation already has a plan. Cancel it first.")
    sub = Subscription(
        organization_id=org_id,
        created_by=actor.id,
        plan_id=plan.id,
        provider="manual",
        status=SubscriptionStatus.ACTIVE,
        period_start=period_start,
        period_end=add_interval(period_start, plan.billing_interval),
    )
    db.add(sub)
    db.flush()
    _grant(db, sub, plan, actor)
    return sub


def renew_subscription(db: Session, org_id: uuid.UUID, actor: User) -> Subscription:
    lock_organization(db, org_id)
    sub = live_subscription(db, org_id)
    if sub is None:
        raise _conflict("The organisation has no plan to renew.")
    if sub.cancel_at_period_end:
        raise _conflict("This plan is set to end at the end of the period.")
    plan = db.get(Plan, sub.plan_id)
    if plan is None:  # pragma: no cover - foreign key
        raise _conflict("The plan is missing.")
    sub.period_start = sub.period_end
    sub.period_end = add_interval(sub.period_start, plan.billing_interval)
    sub.status = SubscriptionStatus.ACTIVE
    db.flush()
    _grant(db, sub, plan, actor)
    return sub


def cancel_subscription(db: Session, org_id: uuid.UUID) -> Subscription:
    lock_organization(db, org_id)
    sub = live_subscription(db, org_id)
    if sub is None:
        raise _conflict("The organisation has no plan to cancel.")
    sub.status = SubscriptionStatus.CANCELLED
    sub.cancelled_at = utcnow()
    db.flush()
    return sub


# ---- Reading -------------------------------------------------------------------------------

CHARGING_NONE = (
    "No plan is set up, so project credits are not charged. Azra sets up your plan and "
    "invoices outside the software during the pilot."
)


def charging_text(plan: Plan | None) -> str:
    if plan is None:
        return CHARGING_NONE
    parts = [
        f"{plan.credits_per_project} credit(s) when a project starts engineering"
        if plan.credits_per_project
        else "starting engineering on a project uses no credits",
        f"{plan.credits_per_revision} credit(s) for a new revision outside the original scope"
        if plan.credits_per_revision
        else "revisions use no credits",
    ]
    return f"On {plan.name}: {parts[0]}; {parts[1]}. Each is charged once."


def subscription_out(db: Session, sub: Subscription | None) -> SubscriptionOut | None:
    if sub is None:
        return None
    plan = db.get(Plan, sub.plan_id)
    if plan is None:  # pragma: no cover - foreign key
        return None
    return SubscriptionOut(
        id=sub.id,
        plan=plan_out(plan),
        provider=sub.provider,
        status=sub.status,
        period_start=sub.period_start,
        period_end=sub.period_end,
        cancel_at_period_end=sub.cancel_at_period_end,
        cancelled_at=sub.cancelled_at,
    )


def ledger_page(db: Session, org: Organization, *, before: int | None = None) -> LedgerPage:
    """Newest entries first; ``before`` is an entry number to page back through history."""
    limit = LEDGER_PAGE
    stmt = select(CreditLedgerEntry).where(CreditLedgerEntry.organization_id == org.id)
    if before is not None:
        stmt = stmt.where(CreditLedgerEntry.entry_number < before)
    rows = list(db.scalars(stmt.order_by(CreditLedgerEntry.entry_number.desc()).limit(limit + 1)))
    entries = rows[:limit]
    people = people_by_id(db, {e.created_by for e in entries})
    project_ids = {e.project_id for e in entries if e.project_id}
    projects = (
        {
            p.id: p.project_number
            for p in db.scalars(
                select(Project).where(
                    Project.id.in_(project_ids), Project.organization_id == org.id
                )
            )
        }
        if project_ids
        else {}
    )
    rev_ids = {e.design_revision_id for e in entries if e.design_revision_id}
    revisions = (
        {
            r.id: r.revision_code
            for r in db.scalars(select(DesignRevision).where(DesignRevision.id.in_(rev_ids)))
        }
        if rev_ids
        else {}
    )
    refund_keys = {f"refund:{e.id}" for e in entries}
    refunded = (
        set(
            db.scalars(
                select(CreditLedgerEntry.idempotency_key).where(
                    CreditLedgerEntry.organization_id == org.id,
                    CreditLedgerEntry.idempotency_key.in_(refund_keys),
                )
            )
        )
        if refund_keys
        else set()
    )
    return LedgerPage(
        entries=[
            LedgerEntryOut(
                id=e.id,
                entry_number=e.entry_number,
                event_type=e.event_type,
                credit_delta=e.credit_delta,
                balance_after=e.balance_after,
                description=e.description,
                project_id=e.project_id,
                project_number=projects.get(e.project_id) if e.project_id else None,
                revision_code=revisions.get(e.design_revision_id) if e.design_revision_id else None,
                provider_reference=e.provider_reference,
                created_by=people.get(e.created_by) if e.created_by else None,
                created_at=e.created_at,
                refunded=f"refund:{e.id}" in refunded,
            )
            for e in entries
        ],
        has_more=len(rows) > limit,
    )


def billing(db: Session, org: Organization) -> BillingOut:
    page = ledger_page(db, org)
    sub = live_subscription(db, org.id)
    plan = db.get(Plan, sub.plan_id) if sub else None
    return BillingOut(
        organization_id=org.id,
        organization_name=org.display_name,
        registration_country=org.registration_country,
        subscription=subscription_out(db, sub),
        balance=balance(db, org.id),
        charging=charging_text(plan),
        entries=page.entries,
        has_more_entries=page.has_more,
        reconciliation=reconcile(db, org.id),
    )


def organizations(db: Session) -> list[OrgBillingSummary]:
    out: list[OrgBillingSummary] = []
    for org in db.scalars(select(Organization).order_by(Organization.display_name)):
        sub = live_subscription(db, org.id)
        plan = db.get(Plan, sub.plan_id) if sub else None
        out.append(
            OrgBillingSummary(
                organization_id=org.id,
                organization_name=org.display_name,
                registration_country=org.registration_country,
                plan_name=plan.name if plan else None,
                subscription_status=sub.status if sub else None,
                balance=balance(db, org.id),
            )
        )
    return out
