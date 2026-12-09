"""Project endpoints: /api/v1/organizations/{org_id}/projects (blueprint 21.3, APP-03..05)."""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import Iterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import aliased

from azra_api.clients.models import Client
from azra_api.core.http import client_ip
from azra_api.core.text import escape_like
from azra_api.identity.deps import DbSession, OrgContext, require_permission
from azra_api.identity.models import User
from azra_api.identity.roles import Permission
from azra_api.projects import service
from azra_api.projects.models import (
    CountryCode,
    Project,
    ProjectActivityEvent,
    ProjectStatus,
    ProjectType,
)
from azra_api.projects.schemas import (
    AcknowledgeRequest,
    ActivityOut,
    AuthorityUpdate,
    DeliverablesUpdate,
    IntakeReport,
    JurisdictionProfileLink,
    PersonRef,
    ProjectCreate,
    ProjectOut,
    ProjectPage,
    ProjectSummary,
    ProjectUpdate,
    RulePackSelect,
    StatusChange,
    TeamUpdate,
)

router = APIRouter(prefix="/organizations/{org_id}/projects", tags=["projects"])

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.PROJECTS_READ))]
CanCreate = Annotated[OrgContext, Depends(require_permission(Permission.PROJECTS_CREATE))]
CanUpdate = Annotated[OrgContext, Depends(require_permission(Permission.PROJECTS_UPDATE))]
CanChangeStatus = Annotated[OrgContext, Depends(require_permission(Permission.PROJECTS_STATUS))]
CanAcknowledge = Annotated[
    OrgContext, Depends(require_permission(Permission.JURISDICTION_ACKNOWLEDGE))
]
CanSelectRulePack = Annotated[OrgContext, Depends(require_permission(Permission.RULE_PACK_SELECT))]

SortKey = Literal["updated_desc", "due_asc", "number_asc", "name_asc", "capacity_desc"]
_SORTS: dict[str, tuple[Any, ...]] = {
    "updated_desc": (Project.updated_at.desc(), Project.id),
    "due_asc": (Project.due_date.asc().nulls_last(), Project.id),
    "number_asc": (Project.project_number.asc(), Project.id),
    "name_asc": (Project.name.asc(), Project.id),
    "capacity_desc": (Project.target_dc_capacity_w.desc().nulls_last(), Project.id),
}


def _filtered(
    org_id: uuid.UUID,
    q: str | None,
    statuses: list[ProjectStatus] | None,
    country: CountryCode | None,
    project_type: ProjectType | None,
    client_id: uuid.UUID | None,
    project_manager_id: uuid.UUID | None,
) -> Select[Project, Client]:
    stmt = (
        select(Project, Client)
        .outerjoin(Client, (Client.id == Project.client_id) & (Client.organization_id == org_id))
        .where(Project.organization_id == org_id)
    )
    if q:
        pattern = f"%{escape_like(q)}%"
        stmt = stmt.where(
            or_(
                Project.name.ilike(pattern, escape="\\"),
                Project.project_number.ilike(pattern, escape="\\"),
                Client.company_name.ilike(pattern, escape="\\"),
                Project.city_county.ilike(pattern, escape="\\"),
            )
        )
    if statuses:
        stmt = stmt.where(Project.status.in_(statuses))
    if country:
        stmt = stmt.where(Project.country_code == country)
    if project_type:
        stmt = stmt.where(Project.project_type == project_type)
    if client_id:
        stmt = stmt.where(Project.client_id == client_id)
    if project_manager_id:
        stmt = stmt.where(Project.project_manager_id == project_manager_id)
    return stmt


QueryText = Annotated[str | None, Query(max_length=100)]
StatusFilter = Annotated[list[ProjectStatus] | None, Query(alias="status")]


@router.get("", response_model=ProjectPage)
def list_projects(
    ctx: CanRead,
    db: DbSession,
    q: QueryText = None,
    statuses: StatusFilter = None,
    country: CountryCode | None = None,
    project_type: ProjectType | None = None,
    client_id: uuid.UUID | None = None,
    project_manager_id: uuid.UUID | None = None,
    sort: SortKey = "updated_desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> ProjectPage:
    base = _filtered(
        ctx.organization.id, q, statuses, country, project_type, client_id, project_manager_id
    )
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = db.execute(base.order_by(*_SORTS[sort]).limit(limit).offset(offset)).all()
    people = service.people_by_id(db, {p.project_manager_id for p, _ in rows})
    return ProjectPage(
        items=[service.summary(p, c, people) for p, c in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    # Neutralise spreadsheet formula injection (cells starting with = + - @ tab or CR).
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


@router.get("/export.csv", response_class=StreamingResponse)
def export_projects(
    ctx: CanRead,
    db: DbSession,
    q: QueryText = None,
    statuses: StatusFilter = None,
    country: CountryCode | None = None,
    project_type: ProjectType | None = None,
    client_id: uuid.UUID | None = None,
    project_manager_id: uuid.UUID | None = None,
    sort: SortKey = "updated_desc",
) -> StreamingResponse:
    base = _filtered(
        ctx.organization.id, q, statuses, country, project_type, client_id, project_manager_id
    )
    rows = db.execute(base.order_by(*_SORTS[sort]).limit(10_000)).all()
    people = service.people_by_id(db, {p.project_manager_id for p, _ in rows})
    summaries: list[ProjectSummary] = [service.summary(p, c, people) for p, c in rows]

    def generate() -> Iterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "Project number",
                "Name",
                "Client",
                "Type",
                "Country",
                "State",
                "City / county",
                "Status",
                "Priority",
                "Target DC capacity (kW)",
                "Target AC capacity (kW)",
                "Project manager",
                "Due date",
            ]
        )
        for s in summaries:
            writer.writerow(
                [
                    _csv_cell(v)
                    for v in (
                        s.project_number,
                        s.name,
                        s.client.company_name if s.client else "",
                        s.project_type.value,
                        s.country_code.value,
                        s.state_region,
                        s.city_county,
                        s.status.value,
                        s.priority.value,
                        s.target_dc_capacity_kw,
                        s.target_ac_capacity_kw,
                        s.project_manager.full_name if s.project_manager else "",
                        s.due_date,
                    )
                ]
            )
        yield buffer.getvalue()

    return StreamingResponse(
        generate(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="projects.csv"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreate, request: Request, ctx: CanCreate, db: DbSession
) -> ProjectOut:
    project = service.create_project(
        db, org=ctx.organization, actor=ctx.user, data=body.model_dump(), ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, ctx: CanRead, db: DbSession) -> ProjectOut:
    return service.detail(db, service.get_project_or_404(db, ctx.organization.id, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, request: Request, ctx: CanUpdate, db: DbSession
) -> ProjectOut:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    changes: dict[str, Any] = body.model_dump(exclude_unset=True)
    service.update_project(
        db, project=project, actor=ctx.user, changes=changes, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project)


@router.put("/{project_id}/authority", response_model=ProjectOut)
def update_authority(
    project_id: uuid.UUID, body: AuthorityUpdate, request: Request, ctx: CanUpdate, db: DbSession
) -> ProjectOut:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.update_authority(
        db, project=project, actor=ctx.user, india=body.india, us=body.us, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project)


@router.post("/{project_id}/authority/acknowledge-unverified", response_model=ProjectOut)
def acknowledge_unverified(
    project_id: uuid.UUID,
    body: AcknowledgeRequest,
    request: Request,
    ctx: CanAcknowledge,
    db: DbSession,
) -> ProjectOut:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.acknowledge_unverified(db, project=project, actor=ctx.user, ip=client_ip(request))
    db.commit()
    return service.detail(db, project)


@router.put("/{project_id}/jurisdiction-profile", response_model=ProjectOut)
def link_jurisdiction_profile(
    project_id: uuid.UUID,
    body: JurisdictionProfileLink,
    request: Request,
    ctx: CanAcknowledge,
    db: DbSession,
) -> ProjectOut:
    """Linking a verified profile is an engineering-review act (blueprint 3, 9.1 step 2)."""
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.link_jurisdiction_profile(
        db, project=project, actor=ctx.user, profile_id=body.profile_id, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project)


@router.put("/{project_id}/rule-pack", response_model=ProjectOut)
def select_rule_pack(
    project_id: uuid.UUID,
    body: RulePackSelect,
    request: Request,
    ctx: CanSelectRulePack,
    db: DbSession,
) -> ProjectOut:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.select_rule_pack(
        db, project=project, actor=ctx.user, rule_pack_id=body.rule_pack_id, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project)


@router.put("/{project_id}/deliverables", response_model=ProjectOut)
def replace_deliverables(
    project_id: uuid.UUID,
    body: DeliverablesUpdate,
    request: Request,
    ctx: CanUpdate,
    db: DbSession,
) -> ProjectOut:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.replace_deliverables(
        db,
        project=project,
        actor=ctx.user,
        items=[d.model_dump() for d in body.deliverables],
        ip=client_ip(request),
    )
    db.commit()
    return service.detail(db, project)


@router.post("/{project_id}/intake/validate", response_model=IntakeReport)
def validate_intake(
    project_id: uuid.UUID, request: Request, ctx: CanRead, db: DbSession
) -> IntakeReport:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    result = service.evaluate(db, project)
    missing = len(result.required_missing)
    service.record_activity(
        db,
        project,
        ctx.user,
        "project.intake_checked",
        "Intake check: all required items complete"
        if missing == 0
        else f"Intake check: {missing} required item(s) missing",
        {"required_missing": [i.key for i in result.required_missing]},
        ip=client_ip(request),
        audit_too=False,
    )
    db.commit()
    return service.intake_report(result)


@router.post("/{project_id}/status", response_model=ProjectOut)
def change_status(
    project_id: uuid.UUID,
    body: StatusChange,
    request: Request,
    ctx: CanChangeStatus,
    db: DbSession,
) -> ProjectOut:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.change_status(
        db,
        project=project,
        actor=ctx.user,
        new_status=body.status,
        note=body.note,
        ip=client_ip(request),
    )
    db.commit()
    return service.detail(db, project)


@router.put("/{project_id}/team", response_model=ProjectOut)
def update_team(
    project_id: uuid.UUID,
    body: TeamUpdate,
    request: Request,
    ctx: CanChangeStatus,
    db: DbSession,
) -> ProjectOut:
    """Assign the project manager, design engineer and QA checker (blueprint 7.3)."""
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    service.update_team(
        db,
        project=project,
        actor=ctx.user,
        project_manager_id=body.project_manager_id,
        design_engineer_id=body.design_engineer_id,
        qa_checker_id=body.qa_checker_id,
        ip=client_ip(request),
    )
    db.commit()
    return service.detail(db, project)


@router.get("/{project_id}/activity", response_model=list[ActivityOut])
def list_activity(
    project_id: uuid.UUID,
    ctx: CanRead,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[ActivityOut]:
    project = service.get_project_or_404(db, ctx.organization.id, project_id)
    actor = aliased(User)
    rows = db.execute(
        select(ProjectActivityEvent, actor)
        .outerjoin(actor, actor.id == ProjectActivityEvent.actor_user_id)
        .where(
            ProjectActivityEvent.project_id == project.id,
            ProjectActivityEvent.organization_id == ctx.organization.id,
        )
        .order_by(ProjectActivityEvent.created_at.desc(), ProjectActivityEvent.id.desc())
        .limit(limit)
    ).all()
    return [
        ActivityOut(
            id=e.id,
            event_type=e.event_type,
            summary=e.summary,
            actor=PersonRef(id=u.id, full_name=u.full_name) if u else None,
            details=e.details,
            created_at=e.created_at,
        )
        for e, u in rows
    ]
