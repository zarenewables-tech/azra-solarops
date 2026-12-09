"""Main dashboard, team workload and management analytics (APP-02, APP-28, APP-29; ADR 0018).

Everything here is read-only and scoped to one organisation. Figures are counts and elapsed
days from the organisation's own records; nothing is estimated or filled in.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.billing.models import CreditEvent, CreditLedgerEntry
from azra_api.core.clock import utcnow
from azra_api.dashboards import metrics
from azra_api.dashboards.schemas import (
    ActivityItem,
    AnalyticsOut,
    DashboardOut,
    Duration,
    MemberWorkload,
    MonthlyUsage,
    MonthRow,
    MyFinding,
    MyProject,
    ProjectBrief,
    QaStats,
    QueueItem,
    RevisionStats,
    StageCount,
    TeamRole,
    UnassignedProject,
    WorkloadOut,
    WorkloadUpdate,
)
from azra_api.design.models import DesignRevision
from azra_api.documents.models import DocumentPackage
from azra_api.identity.models import (
    MembershipStatus,
    Organization,
    OrganizationMembership,
    User,
)
from azra_api.identity.roles import INTERNAL_ROLES, ROLE_LABELS, Permission, Role, has_permission
from azra_api.projects.models import Project, ProjectActivityEvent, ProjectStatus
from azra_api.reviews.models import (
    FindingSeverity,
    FindingStatus,
    QaFinding,
    QaReview,
    ReviewStatus,
)

# Work on these projects has ended; they never count as active or overdue.
FINISHED: frozenset[ProjectStatus] = frozenset(
    {ProjectStatus.DELIVERED, ProjectStatus.CLOSED, ProjectStatus.CANCELLED}
)
# Before engineering starts nobody needs to be assigned as engineer or checker yet.
PRE_ENGINEERING: frozenset[ProjectStatus] = frozenset({ProjectStatus.LEAD})
OPEN_FINDINGS = (FindingStatus.OPEN, FindingStatus.RESOLVED)
ACTIVE_REVIEWS = (ReviewStatus.IN_CHECK, ReviewStatus.CHECKED)
_TEAM_FIELDS: tuple[tuple[TeamRole, str], ...] = (
    ("project_manager", "project_manager_id"),
    ("design_engineer", "design_engineer_id"),
    ("qa_checker", "qa_checker_id"),
)
DEFINITIONS = {
    "intake_to_delivery": (
        "Days from project creation to the first time its status was set to Delivered, for "
        "projects first delivered in the period."
    ),
    "engineering_to_first_issue": (
        "Days from the first time the project entered Engineering in progress to the issue of "
        "its first design revision, for first issues in the period."
    ),
    "reissue": "An issued design revision after R0 (R1, R2 ...): a re-issue or rework.",
    "first_pass": (
        "First QA rounds closed in the period that were approved without being returned."
    ),
    "credits_used": "Project and revision charges in the period, less refunds.",
}
NOT_TRACKED = [
    "Engineering hours are not recorded by the platform yet, so hours per project and "
    "cost per project are not shown.",
    "Margin and outsourcing spend are not recorded by the platform.",
]


def org_zone(org: Organization) -> ZoneInfo:
    try:
        return ZoneInfo(org.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _local_midnight_utc(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)


def _overdue(project: Project, today: date) -> bool:
    return (
        project.due_date is not None and project.due_date < today and project.status not in FINISHED
    )


def _brief(project: Project, today: date) -> ProjectBrief:
    return ProjectBrief(
        id=project.id,
        project_number=project.project_number,
        name=project.name,
        status=project.status,
        due_date=project.due_date,
        overdue=_overdue(project, today),
    )


def _active_projects(db: Session, org_id: uuid.UUID) -> list[Project]:
    return list(
        db.scalars(
            select(Project)
            .where(Project.organization_id == org_id, Project.status.not_in(FINISHED))
            .order_by(Project.due_date.asc().nulls_last(), Project.project_number)
        )
    )


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def qa_queue(
    db: Session, org_id: uuid.UUID, viewer_id: uuid.UUID, viewer_role: Role, now: datetime
) -> list[QueueItem]:
    """Open QA rounds, oldest first, flagging the ones the viewer may act on."""
    rows = db.execute(
        select(QaReview, Project)
        .join(Project, Project.id == QaReview.project_id)
        .where(QaReview.organization_id == org_id, QaReview.status.in_(ACTIVE_REVIEWS))
        .order_by(QaReview.created_at)
    ).all()
    names = _names(db, {p.qa_checker_id for _, p in rows if p.qa_checker_id})
    can_check = has_permission(viewer_role, Permission.QA_CHECK)
    can_approve = has_permission(viewer_role, Permission.REVIEW_APPROVE)
    items = []
    for review, project in rows:
        waiting_for = "check" if review.status == ReviewStatus.IN_CHECK else "approval"
        # The review service refuses a checker who submitted the round; mirror that here.
        can_act = (
            can_check and review.created_by != viewer_id if waiting_for == "check" else can_approve
        )
        items.append(
            QueueItem(
                review_id=review.id,
                project_id=project.id,
                project_number=project.project_number,
                project_name=project.name,
                review_number=review.review_number,
                status=review.status,
                waiting_for=waiting_for,
                submitted_at=review.created_at,
                waiting_days=metrics.days_between(review.created_at, now),
                assigned_checker=names.get(project.qa_checker_id)
                if project.qa_checker_id
                else None,
                you_can_act=can_act,
            )
        )
    return items


# ---- Main dashboard (APP-02) ---------------------------------------------------------------


def dashboard(
    db: Session, org: Organization, membership: OrganizationMembership, user: User
) -> DashboardOut:
    tz = org_zone(org)
    now = utcnow()
    today = metrics.local_date(now, tz)
    active = _active_projects(db, org.id)

    mine: list[MyProject] = []
    for project in active:
        roles = [role for role, field in _TEAM_FIELDS if getattr(project, field) == user.id]
        if roles:
            mine.append(MyProject(**_brief(project, today).model_dump(), roles=roles))

    finding_rows = db.execute(
        select(QaFinding, Project.project_number)
        .join(Project, Project.id == QaFinding.project_id)
        .where(
            QaFinding.organization_id == org.id,
            QaFinding.assigned_to == user.id,
            QaFinding.status.in_(OPEN_FINDINGS),
        )
        .order_by(QaFinding.due_date.asc().nulls_last(), QaFinding.created_at)
        .limit(50)
    ).all()
    my_findings = [
        MyFinding(
            id=f.id,
            project_id=f.project_id,
            project_number=number,
            finding_number=f.finding_number,
            severity=f.severity,
            status=f.status,
            description=f.description[:200],
            due_date=f.due_date,
            overdue=f.due_date is not None and f.due_date < today,
        )
        for f, number in finding_rows
    ]

    counts = Counter(p.status for p in active)
    stage_counts = [StageCount(status=s, count=counts[s]) for s in ProjectStatus if counts[s]]
    overdue = [p for p in active if _overdue(p, today)]

    events = db.execute(
        select(ProjectActivityEvent, Project.project_number)
        .join(Project, Project.id == ProjectActivityEvent.project_id)
        .where(ProjectActivityEvent.organization_id == org.id)
        .order_by(ProjectActivityEvent.created_at.desc())
        .limit(15)
    ).all()
    actors = _names(db, {e.actor_user_id for e, _ in events if e.actor_user_id})
    recent = [
        ActivityItem(
            project_id=e.project_id,
            project_number=number,
            summary=e.summary,
            actor=actors.get(e.actor_user_id) if e.actor_user_id else None,
            created_at=e.created_at,
        )
        for e, number in events
    ]

    first = metrics.month_start(today)
    since = _local_midnight_utc(first, tz)
    projects_created = db.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.organization_id == org.id, Project.created_at >= since)
    )
    packages = db.scalar(
        select(func.count())
        .select_from(DocumentPackage)
        .where(DocumentPackage.organization_id == org.id, DocumentPackage.created_at >= since)
    )
    credits = (
        credits_used(db, org.id, since, None)
        if has_permission(membership.role, Permission.BILLING_READ)
        else None
    )
    return DashboardOut(
        today=today,
        timezone=str(tz),
        my_projects=mine[:50],
        my_findings=my_findings,
        qa_queue=qa_queue(db, org.id, user.id, membership.role, now),
        stage_counts=stage_counts,
        overdue_projects=[_brief(p, today) for p in overdue[:20]],
        overdue_total=len(overdue),
        recent_activity=recent,
        usage=MonthlyUsage(
            month_start=first,
            projects_created=projects_created or 0,
            packages_generated=packages or 0,
            credits_used=credits,
        ),
    )


def credits_used(db: Session, org_id: uuid.UUID, since: datetime, until: datetime | None) -> int:
    stmt = select(func.coalesce(func.sum(CreditLedgerEntry.credit_delta), 0)).where(
        CreditLedgerEntry.organization_id == org_id,
        CreditLedgerEntry.event_type.in_(
            (CreditEvent.PROJECT_CHARGE, CreditEvent.REVISION_CHARGE, CreditEvent.REFUND)
        ),
        CreditLedgerEntry.created_at >= since,
    )
    if until is not None:
        stmt = stmt.where(CreditLedgerEntry.created_at < until)
    # Charges are negative deltas and refunds positive, so usage is the negated sum.
    return max(-int(db.scalar(stmt) or 0), 0)


# ---- Team & workload (APP-28) --------------------------------------------------------------


def workload(
    db: Session, org: Organization, membership: OrganizationMembership, user: User
) -> WorkloadOut:
    tz = org_zone(org)
    now = utcnow()
    today = metrics.local_date(now, tz)
    active = _active_projects(db, org.id)
    members = db.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == org.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            OrganizationMembership.role.in_(INTERNAL_ROLES),
        )
        .order_by(User.full_name)
    ).all()
    findings = dict(
        db.execute(
            select(QaFinding.assigned_to, func.count())
            .where(
                QaFinding.organization_id == org.id,
                QaFinding.status.in_(OPEN_FINDINGS),
                QaFinding.assigned_to.is_not(None),
            )
            .group_by(QaFinding.assigned_to)
        ).all()
    )
    per_role: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    projects_of: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    overdue_of: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for project in active:
        for role, field in _TEAM_FIELDS:
            person = getattr(project, field)
            if person is None:
                continue
            per_role[person][role] += 1
            projects_of[person].add(project.id)
            if _overdue(project, today):
                overdue_of[person].add(project.id)
    rows = []
    for m, u in members:
        count = len(projects_of[u.id])
        cap = m.capacity_active_projects
        rows.append(
            MemberWorkload(
                membership_id=m.id,
                user_id=u.id,
                full_name=u.full_name,
                role=m.role,
                role_label=ROLE_LABELS[m.role],
                skills=list(m.skills or []),
                capacity_active_projects=cap,
                managing=per_role[u.id]["project_manager"],
                designing=per_role[u.id]["design_engineer"],
                checking=per_role[u.id]["qa_checker"],
                active_projects=count,
                open_findings=int(findings.get(u.id, 0)),
                overdue_projects=len(overdue_of[u.id]),
                over_capacity=None if cap is None else count > cap,
            )
        )
    eligible: dict[TeamRole, set[uuid.UUID]] = {
        "project_manager": {u.id for _, u in members},
        "design_engineer": {
            u.id for m, u in members if has_permission(m.role, Permission.DESIGN_EDIT)
        },
        "qa_checker": {u.id for m, u in members if has_permission(m.role, Permission.QA_CHECK)},
    }
    unassigned = []
    for project in active:
        if project.status in PRE_ENGINEERING:
            continue
        # An assignee who was suspended, removed or moved to a role that can't do the work
        # counts as missing, so the project is not lost from everyone's view.
        missing = [
            role for role, field in _TEAM_FIELDS if getattr(project, field) not in eligible[role]
        ]
        if missing:
            unassigned.append(
                UnassignedProject(**_brief(project, today).model_dump(), missing=missing)
            )
    return WorkloadOut(
        today=today,
        members=rows,
        unassigned=unassigned,
        qa_queue=qa_queue(db, org.id, user.id, membership.role, now),
    )


def clean_skills(skills: list[str]) -> list[str]:
    """Strip, drop duplicates (case-insensitive) and keep the order given."""
    seen: set[str] = set()
    out = []
    for skill in skills:
        key = skill.casefold()
        if key not in seen:
            seen.add(key)
            out.append(skill)
    return out


def update_member_workload(
    db: Session,
    org: Organization,
    actor: User,
    membership_id: uuid.UUID,
    body: WorkloadUpdate,
    ip: str | None,
) -> None:
    member = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == org.id,
        )
    )
    if member is None or member.role not in INTERNAL_ROLES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team member not found.")
    skills = clean_skills(body.skills)
    before = {"skills": list(member.skills or []), "capacity": member.capacity_active_projects}
    member.skills = skills
    member.capacity_active_projects = body.capacity_active_projects
    audit.record(
        db,
        "member.workload_updated",
        actor_user_id=actor.id,
        organization_id=org.id,
        target_type="membership",
        target_id=member.id,
        details={
            "before": before,
            "after": {"skills": skills, "capacity": body.capacity_active_projects},
        },
        ip_address=ip,
    )


# ---- Analytics (APP-29) --------------------------------------------------------------------


def _first_status_times(
    db: Session, org_id: uuid.UUID, to_status: ProjectStatus
) -> dict[uuid.UUID, datetime]:
    rows = db.execute(
        select(ProjectActivityEvent.project_id, func.min(ProjectActivityEvent.created_at))
        .where(
            ProjectActivityEvent.organization_id == org_id,
            ProjectActivityEvent.event_type == "project.status_changed",
            ProjectActivityEvent.details["to"].astext == to_status.value,
        )
        .group_by(ProjectActivityEvent.project_id)
    ).all()
    return dict(rows)


def analytics(
    db: Session, org: Organization, membership: OrganizationMembership, months: int
) -> AnalyticsOut:
    tz = org_zone(org)
    now = utcnow()
    today = metrics.local_date(now, tz)
    keys = metrics.month_keys(today, months)
    start = _local_midnight_utc(keys[0], tz)
    end = _local_midnight_utc(metrics.add_months(keys[-1], 1), tz)

    def bucket(moment: datetime) -> date:
        return metrics.month_start(metrics.local_date(moment, tz))

    def in_period(moment: datetime | None) -> bool:
        return moment is not None and start <= moment < end

    created: Counter[date] = Counter()
    created_at: dict[uuid.UUID, datetime] = {}
    for pid, moment in db.execute(
        select(Project.id, Project.created_at).where(Project.organization_id == org.id)
    ).all():
        created_at[pid] = moment
        if in_period(moment):
            created[bucket(moment)] += 1

    delivered_first = _first_status_times(db, org.id, ProjectStatus.DELIVERED)
    delivered: Counter[date] = Counter()
    to_delivery: list[Decimal] = []
    for pid, moment in delivered_first.items():
        if in_period(moment):
            delivered[bucket(moment)] += 1
            to_delivery.append(metrics.days_between(created_at[pid], moment))

    issued_rows = db.execute(
        select(DesignRevision.project_id, DesignRevision.revision_number, DesignRevision.issued_at)
        .where(DesignRevision.organization_id == org.id, DesignRevision.issued_at.is_not(None))
        .order_by(DesignRevision.issued_at)
    ).all()
    issued: Counter[date] = Counter()
    first_issue: dict[uuid.UUID, datetime] = {}
    issued_total = reissues = 0
    for pid, number, issued_at in issued_rows:
        if issued_at is None:
            continue
        first_issue.setdefault(pid, issued_at)
        if in_period(issued_at):
            issued[bucket(issued_at)] += 1
            issued_total += 1
            reissues += 1 if number > 0 else 0
    engineering_first = _first_status_times(db, org.id, ProjectStatus.ENGINEERING_IN_PROGRESS)
    to_issue = [
        metrics.days_between(engineering_first[pid], moment)
        for pid, moment in first_issue.items()
        if in_period(moment) and pid in engineering_first and engineering_first[pid] <= moment
    ]

    closed_rows = db.execute(
        select(QaReview.review_number, QaReview.status, QaReview.closed_at).where(
            QaReview.organization_id == org.id,
            QaReview.closed_at >= start,
            QaReview.closed_at < end,
            QaReview.status.in_((ReviewStatus.APPROVED, ReviewStatus.REJECTED)),
        )
    ).all()
    qa_closed: Counter[date] = Counter()
    approved = returned = first_closed = first_approved = 0
    for number, review_status, closed_at in closed_rows:
        if closed_at is None:
            continue
        qa_closed[bucket(closed_at)] += 1
        ok = review_status == ReviewStatus.APPROVED
        approved += ok
        returned += not ok
        if number == 1:
            first_closed += 1
            first_approved += ok
    severity_counts = dict(
        db.execute(
            select(QaFinding.severity, func.count())
            .where(
                QaFinding.organization_id == org.id,
                QaFinding.created_at >= start,
                QaFinding.created_at < end,
            )
            .group_by(QaFinding.severity)
        ).all()
    )

    def stats(values: list[Decimal]) -> Duration:
        s = metrics.duration_stats(values)
        return Duration(
            count=s.count, median_days=s.median_days, mean_days=s.mean_days, max_days=s.max_days
        )

    return AnalyticsOut(
        period_start=keys[0],
        period_end=today,
        timezone=str(tz),
        months=[
            MonthRow(
                month_start=k,
                projects_created=created[k],
                projects_delivered=delivered[k],
                revisions_issued=issued[k],
                qa_rounds_closed=qa_closed[k],
            )
            for k in keys
        ],
        intake_to_delivery=stats(to_delivery),
        engineering_to_first_issue=stats(to_issue),
        revisions=RevisionStats(
            issued=issued_total,
            reissues=reissues,
            reissue_percent=metrics.percent(reissues, issued_total),
        ),
        qa=QaStats(
            rounds_closed=approved + returned,
            approved=approved,
            returned=returned,
            first_round_closed=first_closed,
            first_round_approved=first_approved,
            first_pass_percent=metrics.percent(first_approved, first_closed),
            findings_by_severity={s: int(severity_counts.get(s, 0)) for s in FindingSeverity},
        ),
        credits_used=credits_used(db, org.id, start, end)
        if has_permission(membership.role, Permission.BILLING_READ)
        else None,
        definitions=DEFINITIONS,
        not_tracked=NOT_TRACKED,
    )
