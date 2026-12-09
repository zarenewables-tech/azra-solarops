"""System health overview, problem detection and operator alerts (ADR 0019).

A *problem* is something an operator must look at: a dependency that does not answer, no
background worker, a job stuck or failed, or an unexpected error. ``run_alerts`` emails each
problem once (conditions that persist are repeated every ``ALERT_REPEAT_MINUTES``) and records
when it clears. Emails name the problem and where to look; they never carry customer data.
"""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException, status
from pydantic import BaseModel
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.core.email import Mailer, OutgoingEmail
from azra_api.documents.models import BackgroundJob, JobStatus
from azra_api.health import DependencyCheck, DependencyStatus
from azra_api.identity.models import Organization, User, UserStatus
from azra_api.monitoring.models import ErrorGroup, MonitoringAlert

logger = logging.getLogger(__name__)

QUEUE_NAME = "documents"  # documents/router.py enqueues here
CONDITION_PREFIXES = ("ready:", "queue:", "workers:", "job_stuck:")


class QueueStatus(BaseModel):
    backend: Literal["rq", "inline"]
    reachable: bool
    queued: int | None
    failed: int | None
    workers: int | None


class JobRow(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    job_type: str
    status: JobStatus
    attempts: int
    max_attempts: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ErrorGroupOut(BaseModel):
    id: uuid.UUID
    source: str
    exception_type: str
    location: str
    route: str
    occurrences: int
    first_seen_at: datetime
    last_seen_at: datetime
    last_request_id: str | None
    resolved_at: datetime | None
    resolution_note: str


class AlertOut(BaseModel):
    alert_key: str
    summary: str
    first_sent_at: datetime
    last_sent_at: datetime
    send_count: int
    cleared_at: datetime | None


class ProblemOut(BaseModel):
    key: str
    summary: str


class MonitoringOut(BaseModel):
    generated_at: datetime
    healthy: bool
    checks: list[DependencyStatus]
    queue: QueueStatus
    jobs_last_24h: dict[JobStatus, int]
    stuck_jobs: list[JobRow]
    failed_jobs: list[JobRow]
    open_errors: list[ErrorGroupOut]
    recently_resolved_errors: list[ErrorGroupOut]
    problems: list[ProblemOut]
    alerts: list[AlertOut]
    alert_recipients: int
    thresholds: dict[str, int]


class AlertRunOut(BaseModel):
    problems: list[ProblemOut]
    sent: list[str]
    cleared: list[str]
    recipients: int
    # True when there was something to send but no email got through; it is retried.
    delivery_failed: bool = False


@dataclass(frozen=True)
class Problem:
    key: str
    summary: str
    # Conditions (a dependency down, a stuck job) are repeated while they last; events (a failed
    # job, a new error) are sent once.
    repeat: bool


# ---- Inputs ---------------------------------------------------------------------------------


def queue_status(settings: Settings, redis: Redis | None) -> QueueStatus:
    if settings.job_backend == "inline":
        return QueueStatus(backend="inline", reachable=True, queued=0, failed=0, workers=None)
    if redis is None:
        return QueueStatus(backend="rq", reachable=False, queued=None, failed=None, workers=None)
    try:
        from rq import Queue, Worker
        from rq.registry import FailedJobRegistry

        queue = Queue(QUEUE_NAME, connection=redis)
        return QueueStatus(
            backend="rq",
            reachable=True,
            queued=queue.count,
            failed=FailedJobRegistry(queue=queue).count,
            workers=Worker.count(queue=queue),
        )
    except Exception as exc:  # noqa: BLE001 - an unreachable queue is a reported state
        logger.warning("queue status unavailable (%s)", type(exc).__name__)
        return QueueStatus(backend="rq", reachable=False, queued=None, failed=None, workers=None)


def _job_rows(db: Session, jobs: list[BackgroundJob]) -> list[JobRow]:
    names = dict(
        db.execute(
            select(Organization.id, Organization.display_name).where(
                Organization.id.in_({j.organization_id for j in jobs})
            )
        ).all()
    )
    return [
        JobRow(
            id=j.id,
            organization_id=j.organization_id,
            organization_name=names.get(j.organization_id, "?"),
            job_type=j.job_type,
            status=j.status,
            attempts=j.attempts,
            max_attempts=j.max_attempts,
            error_code=j.error_code,
            error_message=j.error_message,
            created_at=j.created_at,
            started_at=j.started_at,
            finished_at=j.finished_at,
        )
        for j in jobs
    ]


def stuck_jobs(db: Session, settings: Settings, now: datetime) -> list[BackgroundJob]:
    queued_before = now - timedelta(minutes=settings.job_queued_alert_minutes)
    running_before = now - timedelta(minutes=settings.job_running_alert_minutes)
    return list(
        db.scalars(
            select(BackgroundJob)
            .where(
                (
                    (BackgroundJob.status == JobStatus.QUEUED)
                    & (BackgroundJob.updated_at < queued_before)
                )
                | (
                    (BackgroundJob.status == JobStatus.RUNNING)
                    & (BackgroundJob.started_at < running_before)
                )
            )
            .order_by(BackgroundJob.created_at)
            .limit(100)
        )
    )


def failed_jobs(db: Session, since: datetime, limit: int = 50) -> list[BackgroundJob]:
    return list(
        db.scalars(
            select(BackgroundJob)
            .where(BackgroundJob.status == JobStatus.FAILED, BackgroundJob.finished_at >= since)
            .order_by(BackgroundJob.finished_at.desc())
            .limit(limit)
        )
    )


def open_errors(db: Session) -> list[ErrorGroup]:
    return list(
        db.scalars(
            select(ErrorGroup)
            .where(ErrorGroup.resolved_at.is_(None))
            .order_by(ErrorGroup.last_seen_at.desc())
            .limit(100)
        )
    )


def find_problems(
    db: Session,
    settings: Settings,
    checks: list[DependencyStatus],
    queue: QueueStatus,
    now: datetime,
) -> list[Problem]:
    problems = [
        Problem(
            f"ready:{c.name}",
            f"The {c.name} health check is failing ({c.detail or 'no answer'}).",
            repeat=True,
        )
        for c in checks
        if c.status != "ok"
    ]
    if queue.backend == "rq" and not queue.reachable:
        problems.append(
            Problem("queue:unreachable", "The background job queue cannot be reached.", True)
        )
    elif queue.backend == "rq" and queue.workers == 0:
        problems.append(
            Problem(
                "workers:none",
                "No background worker is running, so document packages are not being generated.",
                repeat=True,
            )
        )
    for job in stuck_jobs(db, settings, now):
        problems.append(
            Problem(
                f"job_stuck:{job.id}",
                f"A {job.job_type} job has been {job.status.value} for too long (job {job.id}).",
                repeat=True,
            )
        )
    for job in failed_jobs(db, now - timedelta(hours=24)):
        problems.append(
            Problem(
                f"job_failed:{job.id}",
                f"A {job.job_type} job failed: {job.error_code or 'unknown'} (job {job.id}).",
                repeat=False,
            )
        )
    for group in open_errors(db):
        problems.append(
            Problem(
                f"error:{group.fingerprint}",
                f"Unexpected {group.exception_type.rsplit('.', 1)[-1]} on {group.route} "
                f"({group.occurrences} time(s), last request {group.last_request_id or '-'}).",
                repeat=False,
            )
        )
    return problems


def _group_out(g: ErrorGroup) -> ErrorGroupOut:
    return ErrorGroupOut(
        id=g.id,
        source=g.source,
        exception_type=g.exception_type,
        location=g.location,
        route=g.route,
        occurrences=g.occurrences,
        first_seen_at=g.first_seen_at,
        last_seen_at=g.last_seen_at,
        last_request_id=g.last_request_id,
        resolved_at=g.resolved_at,
        resolution_note=g.resolution_note,
    )


def recipients(db: Session, settings: Settings) -> list[str]:
    if settings.alert_emails:
        return list(settings.alert_emails)
    return list(
        db.scalars(
            select(User.email_normalized).where(
                User.is_platform_admin.is_(True), User.status == UserStatus.ACTIVE
            )
        )
    )


# ---- Overview -------------------------------------------------------------------------------


def overview(
    db: Session, settings: Settings, checks: list[DependencyCheck], redis: Redis | None
) -> MonitoringOut:
    now = utcnow()
    results = [check() for check in checks]
    queue = queue_status(settings, redis)
    counts = Counter(
        db.scalars(
            select(BackgroundJob.status).where(
                BackgroundJob.created_at >= now - timedelta(hours=24)
            )
        )
    )
    problems = find_problems(db, settings, results, queue, now)
    resolved = db.scalars(
        select(ErrorGroup)
        .where(ErrorGroup.resolved_at.is_not(None))
        .order_by(ErrorGroup.resolved_at.desc())
        .limit(10)
    )
    alerts = db.scalars(
        select(MonitoringAlert).order_by(MonitoringAlert.last_sent_at.desc()).limit(20)
    )
    return MonitoringOut(
        generated_at=now,
        healthy=not problems,
        checks=results,
        queue=queue,
        jobs_last_24h={s: counts[s] for s in JobStatus},
        stuck_jobs=_job_rows(db, stuck_jobs(db, settings, now)),
        failed_jobs=_job_rows(db, failed_jobs(db, now - timedelta(days=7))),
        open_errors=[_group_out(g) for g in open_errors(db)],
        recently_resolved_errors=[_group_out(g) for g in resolved],
        problems=[ProblemOut(key=p.key, summary=p.summary) for p in problems],
        alerts=[
            AlertOut(
                alert_key=a.alert_key,
                summary=a.summary,
                first_sent_at=a.first_sent_at,
                last_sent_at=a.last_sent_at,
                send_count=a.send_count,
                cleared_at=a.cleared_at,
            )
            for a in alerts
        ],
        alert_recipients=len(recipients(db, settings)),
        thresholds={
            "job_queued_alert_minutes": settings.job_queued_alert_minutes,
            "job_running_alert_minutes": settings.job_running_alert_minutes,
            "alert_repeat_minutes": settings.alert_repeat_minutes,
        },
    )


def resolve_error(
    db: Session, admin: User, group_id: uuid.UUID, note: str, ip: str | None
) -> ErrorGroupOut:
    group = db.get(ErrorGroup, group_id)
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Error record not found.")
    if group.resolved_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This error is already marked resolved.")
    group.resolved_at = utcnow()
    group.resolved_by = admin.id
    group.resolution_note = note
    audit.record(
        db,
        "monitoring.error_resolved",
        actor_user_id=admin.id,
        target_type="error_group",
        target_id=group.id,
        details={"route": group.route, "exception_type": group.exception_type},
        ip_address=ip,
    )
    return _group_out(group)


# ---- Alerts ---------------------------------------------------------------------------------


def run_alerts(
    db: Session,
    settings: Settings,
    mailer: Mailer,
    checks: list[DependencyCheck],
    redis: Redis | None,
) -> AlertRunOut:
    """Detect problems, email the new (and due repeat) ones in one message, record clears.

    A problem is recorded as alerted only after the email reached at least one recipient, so
    when mail fails (or no recipient is set) it is tried again on the next check instead of
    being lost. The caller commits."""
    now = utcnow()
    results = [check() for check in checks]
    problems = find_problems(db, settings, results, queue_status(settings, redis), now)
    rows = {a.alert_key: a for a in db.scalars(select(MonitoringAlert))}
    repeat_after = timedelta(minutes=settings.alert_repeat_minutes)
    to_send = [
        p
        for p in problems
        if (row := rows.get(p.key)) is None
        or row.cleared_at is not None
        or (p.repeat and now - row.last_sent_at >= repeat_after)
    ]
    current = {p.key for p in problems}
    cleared = []
    for key, row in rows.items():
        if row.cleared_at is None and key not in current:
            row.cleared_at = now
            # Only conditions are announced as cleared; an old failed job or a resolved error
            # simply drops off.
            if key.startswith(CONDITION_PREFIXES):
                cleared.append(row.summary)
    to = recipients(db, settings)
    delivered = False
    if (to_send or cleared) and not to:
        logger.warning("monitoring found problems but no alert recipient is configured")
    if (to_send or cleared) and to:
        lines = [f"Azra SolarOps ({settings.app_env}) system monitor", ""]
        if to_send:
            lines += ["Needs attention:", *[f"- {p.summary}" for p in to_send], ""]
        if cleared:
            lines += ["Cleared since the last check:", *[f"- {c}" for c in cleared], ""]
        lines.append("Details: the System health page (platform admins) in Azra SolarOps.")
        subject = (
            f"[Azra SolarOps {settings.app_env}] {len(to_send)} problem(s) need attention"
            if to_send
            else f"[Azra SolarOps {settings.app_env}] problems cleared"
        )
        results_sent = [
            mailer.send(OutgoingEmail(to=address, subject=subject, text="\n".join(lines)))
            for address in to
        ]
        delivered = any(results_sent)
        if not delivered:
            logger.warning("monitoring alert email could not be delivered; will retry")
    if delivered:
        for p in to_send:
            row = rows.get(p.key)
            if row is None:
                db.add(
                    MonitoringAlert(
                        alert_key=p.key,
                        summary=p.summary[:300],
                        first_sent_at=now,
                        last_sent_at=now,
                        send_count=1,
                    )
                )
            else:
                row.cleared_at = None
                row.last_sent_at = now
                row.send_count += 1
                row.summary = p.summary[:300]
    return AlertRunOut(
        problems=[ProblemOut(key=p.key, summary=p.summary) for p in problems],
        sent=[p.key for p in to_send] if delivered else [],
        cleared=cleared,
        recipients=len(to),
        delivery_failed=bool(to_send) and not delivered,
    )
