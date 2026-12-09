"""Dashboard, team workload and analytics responses (APP-02, APP-28, APP-29; ADR 0018)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from azra_api.core.decimals import PlainDecimal
from azra_api.identity.roles import Role
from azra_api.projects.models import ProjectStatus
from azra_api.reviews.models import FindingSeverity, FindingStatus, ReviewStatus

TeamRole = Literal["project_manager", "design_engineer", "qa_checker"]


class ProjectBrief(BaseModel):
    id: uuid.UUID
    project_number: str
    name: str
    status: ProjectStatus
    due_date: date | None
    overdue: bool


class MyProject(ProjectBrief):
    roles: list[TeamRole]


class MyFinding(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_number: str
    finding_number: int
    severity: FindingSeverity
    status: FindingStatus
    description: str
    due_date: date | None
    overdue: bool


class QueueItem(BaseModel):
    review_id: uuid.UUID
    project_id: uuid.UUID
    project_number: str
    project_name: str
    review_number: int
    status: ReviewStatus
    waiting_for: Literal["check", "approval"]
    submitted_at: datetime
    waiting_days: PlainDecimal
    assigned_checker: str | None
    you_can_act: bool


class StageCount(BaseModel):
    status: ProjectStatus
    count: int


class ActivityItem(BaseModel):
    project_id: uuid.UUID
    project_number: str
    summary: str
    actor: str | None
    created_at: datetime


class MonthlyUsage(BaseModel):
    month_start: date
    projects_created: int
    packages_generated: int
    # Only for members who can read billing; None means "not shown", never zero.
    credits_used: int | None


class DashboardOut(BaseModel):
    today: date
    timezone: str
    my_projects: list[MyProject]
    my_findings: list[MyFinding]
    qa_queue: list[QueueItem]
    stage_counts: list[StageCount]
    overdue_projects: list[ProjectBrief]
    overdue_total: int
    recent_activity: list[ActivityItem]
    usage: MonthlyUsage


class MemberWorkload(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    role: Role
    role_label: str
    skills: list[str]
    capacity_active_projects: int | None
    managing: int
    designing: int
    checking: int
    active_projects: int
    open_findings: int
    overdue_projects: int
    # None when no capacity is set: nothing is assumed.
    over_capacity: bool | None


class UnassignedProject(ProjectBrief):
    missing: list[TeamRole]


class WorkloadOut(BaseModel):
    today: date
    members: list[MemberWorkload]
    unassigned: list[UnassignedProject]
    qa_queue: list[QueueItem]


Skill = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class WorkloadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skills: list[Skill] = Field(default_factory=list, max_length=20)
    capacity_active_projects: int | None = Field(default=None, ge=1, le=200)


class MonthRow(BaseModel):
    month_start: date
    projects_created: int
    projects_delivered: int
    revisions_issued: int
    qa_rounds_closed: int


class Duration(BaseModel):
    count: int
    median_days: PlainDecimal | None
    mean_days: PlainDecimal | None
    max_days: PlainDecimal | None


class RevisionStats(BaseModel):
    issued: int
    reissues: int  # issued revisions after R0
    reissue_percent: PlainDecimal | None


class QaStats(BaseModel):
    rounds_closed: int
    approved: int
    returned: int
    first_round_closed: int
    first_round_approved: int
    first_pass_percent: PlainDecimal | None
    findings_by_severity: dict[FindingSeverity, int]


class AnalyticsOut(BaseModel):
    period_start: date
    period_end: date
    timezone: str
    months: list[MonthRow]
    intake_to_delivery: Duration
    engineering_to_first_issue: Duration
    revisions: RevisionStats
    qa: QaStats
    credits_used: int | None
    definitions: dict[str, str]
    not_tracked: list[str]
