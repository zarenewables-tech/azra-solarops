"""Project workflow logic. Callers commit; every query is scoped to one organisation."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.audit.describe import field_label
from azra_api.clients.models import Client
from azra_api.core.clock import utcnow
from azra_api.files.models import StoredFile
from azra_api.identity.models import (
    MembershipStatus,
    Organization,
    OrganizationMembership,
    User,
)
from azra_api.identity.roles import INTERNAL_ROLES, Permission, has_permission
from azra_api.projects import intake as intake_policy
from azra_api.projects.models import (
    CountryCode,
    Project,
    ProjectActivityEvent,
    ProjectAuthorityProfile,
    ProjectDeliverable,
    ProjectStatus,
    VerifiedStatus,
)
from azra_api.projects.schemas import (
    AuthorityOut,
    ClientRef,
    DeliverableOut,
    EquipmentIntake,
    IndiaAuthorityDetails,
    IntakeItemOut,
    IntakeReport,
    JurisdictionState,
    LinkedProfile,
    PersonRef,
    ProjectOut,
    ProjectRulePack,
    ProjectSummary,
    USAuthorityDetails,
)
from azra_api.rules import service as rules
from azra_api.rules.models import JurisdictionProfile

UNVERIFIED_LABEL = "Engineering worksheet — jurisdiction compliance not verified"
VERIFIED_LABEL = "Jurisdiction profile verified — engineer review still required before issue"
ACKNOWLEDGEMENT_STATEMENT = (
    "I understand that no verified jurisdiction profile exists for this project. Outputs will "
    f"be labelled “{UNVERIFIED_LABEL}”, and local authority, utility and code-edition "
    "requirements must be verified manually by the responsible engineer."
)
_UNVERIFIED_MESSAGE = {
    CountryCode.IN: (
        "No verified state/DISCOM profile exists for this project. Local approvals, DISCOM "
        "checklists and electrical-inspector applicability need manual verification."
    ),
    CountryCode.US: (
        "No verified AHJ/utility profile exists for this project. The adopted NEC edition, local "
        "amendments and utility requirements must be confirmed manually; the latest published "
        "edition is never assumed."
    ),
}

# Statuses that need the approving-engineer sign-off workflow (Sprint 8). Until it exists the
# software must not let anyone mark work approved or delivered (CLAUDE.md rules 11 and 14).
SIGNOFF_REQUIRED = frozenset({ProjectStatus.APPROVED_FOR_ISSUE, ProjectStatus.DELIVERED})
# Statuses that start engineering work and therefore need a complete intake.
INTAKE_GATED = frozenset(
    {
        ProjectStatus.READY_FOR_ENGINEERING,
        ProjectStatus.ENGINEERING_IN_PROGRESS,
        ProjectStatus.INTERNAL_QA,
        ProjectStatus.CLIENT_REVIEW,
    }
)

_KW = Decimal(1000)
_NON_NULLABLE = frozenset(
    {
        "name",
        "project_number",
        "project_type",
        "pm_surya_ghar_scheme",
        "currency",
        "unit_system",
        "timezone",
        "grid_connection",
        "service_phase",
        "equipment_intake",
        "priority",
        "wizard_step",
    }
)


# ---- Lookups -------------------------------------------------------------------------------


def get_project_or_404(db: Session, org_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.organization_id == org_id)
    )
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return project


def _check_client(db: Session, org_id: uuid.UUID, client_id: uuid.UUID | None) -> None:
    if client_id is None:
        return
    found = db.scalar(
        select(Client.id).where(Client.id == client_id, Client.organization_id == org_id)
    )
    if found is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Client not found.")


def _check_project_manager(db: Session, org_id: uuid.UUID, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    )
    if membership is None or membership.role not in INTERNAL_ROLES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The project manager must be an active member of your organisation's team.",
        )


def _team_member(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID, needs: Permission, label: str
) -> None:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    )
    if membership is None or not has_permission(membership.role, needs):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The {label} must be an active team member whose role allows that work.",
        )


def update_team(
    db: Session,
    *,
    project: Project,
    actor: User,
    project_manager_id: uuid.UUID | None,
    design_engineer_id: uuid.UUID | None,
    qa_checker_id: uuid.UUID | None,
    ip: str | None,
) -> list[str]:
    """Plan who manages, designs and checks the project (blueprint 7.3, ADR 0018).

    The engineer needs design-edit rights and the checker needs QA-check rights. The checker
    must not be the planned engineer, because a check must be independent of the design. This is
    planning data: the review workflow still enforces independence on every review round.
    """
    org_id = project.organization_id
    _check_project_manager(db, org_id, project_manager_id)
    if design_engineer_id is not None:
        _team_member(db, org_id, design_engineer_id, Permission.DESIGN_EDIT, "design engineer")
    if qa_checker_id is not None:
        _team_member(db, org_id, qa_checker_id, Permission.QA_CHECK, "QA checker")
        if qa_checker_id == design_engineer_id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The QA checker must be a different person from the design engineer.",
            )
    wanted = {
        "project_manager_id": project_manager_id,
        "design_engineer_id": design_engineer_id,
        "qa_checker_id": qa_checker_id,
    }
    changed = [k for k, v in wanted.items() if getattr(project, k) != v]
    if not changed:
        return []
    people = people_by_id(db, set(wanted.values()))
    details: dict[str, Any] = {}
    parts: list[str] = []
    for key in changed:
        value = wanted[key]
        setattr(project, key, value)
        name = people[value].full_name if value is not None and value in people else "nobody"
        details[key] = str(value) if value else None
        parts.append(f"{_TEAM_LABELS[key]}: {name}")
    record_activity(
        db,
        project,
        actor,
        "project.team_updated",
        "Team updated. " + "; ".join(parts),
        details,
        ip=ip,
    )
    return changed


_TEAM_LABELS = {
    "project_manager_id": "Project manager",
    "design_engineer_id": "Design engineer",
    "qa_checker_id": "QA checker",
}


def _check_number_free(
    db: Session, org_id: uuid.UUID, number: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = select(Project.id).where(
        Project.organization_id == org_id, func.lower(Project.project_number) == number.lower()
    )
    if exclude is not None:
        stmt = stmt.where(Project.id != exclude)
    if db.scalar(stmt) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That project number is already in use.")


def next_project_number(db: Session, org: Organization) -> str:
    """PRJ-0001, PRJ-0002 ... per organisation. Caller must hold the organisation row lock."""
    highest = db.scalar(
        select(
            func.max(cast(func.substring(Project.project_number, r"^PRJ-(\d{1,9})$"), Integer))
        ).where(Project.organization_id == org.id)
    )
    return f"PRJ-{(int(highest or 0) + 1):04d}"


def _lock_org(db: Session, org: Organization) -> None:
    db.execute(select(Organization.id).where(Organization.id == org.id).with_for_update())


# ---- Activity ------------------------------------------------------------------------------


def record_activity(
    db: Session,
    project: Project,
    actor: User | None,
    event_type: str,
    summary: str,
    details: dict[str, Any] | None = None,
    *,
    ip: str | None = None,
    audit_too: bool = True,
) -> None:
    db.add(
        ProjectActivityEvent(
            organization_id=project.organization_id,
            project_id=project.id,
            actor_user_id=actor.id if actor else None,
            event_type=event_type,
            summary=summary[:300],
            details=details or {},
            # Wall-clock time (not transaction start) keeps same-request events in order.
            created_at=utcnow(),
        )
    )
    if audit_too:
        audit.record(
            db,
            event_type,
            actor_user_id=actor.id if actor else None,
            organization_id=project.organization_id,
            target_type="project",
            target_id=project.id,
            # The activity sentence travels with the audit record, so the audit log reads as
            # plain sentences.
            details={**(details or {}), "summary": summary[:300]},
            ip_address=ip,
        )


# ---- Create / update -----------------------------------------------------------------------


def create_project(
    db: Session,
    *,
    org: Organization,
    actor: User,
    data: dict[str, Any],
    ip: str | None,
) -> Project:
    country = CountryCode(data["country_code"])
    if data.get("pm_surya_ghar_scheme") and country != CountryCode.IN:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The PM Surya Ghar scheme flag applies only to India projects.",
        )
    _check_client(db, org.id, data.get("client_id"))
    _check_project_manager(db, org.id, data.get("project_manager_id"))
    _lock_org(db, org)
    number = data.get("project_number")
    if number:
        _check_number_free(db, org.id, number)
    else:
        number = next_project_number(db, org)
    project = Project(
        organization_id=org.id,
        created_by=actor.id,
        project_number=number,
        name=data["name"],
        client_id=data.get("client_id"),
        project_type=data["project_type"],
        country_code=country,
        pm_surya_ghar_scheme=bool(data.get("pm_surya_ghar_scheme")),
        currency=data["currency"],
        unit_system=data["unit_system"],
        timezone=data.get("timezone") or org.timezone,
        status=ProjectStatus(data.get("status") or ProjectStatus.INTAKE),
        priority=data["priority"],
        project_manager_id=data.get("project_manager_id"),
        due_date=data.get("due_date"),
        equipment_intake={},
        wizard_step=1,
    )
    db.add(project)
    db.flush()
    db.add(
        ProjectAuthorityProfile(
            organization_id=org.id,
            project_id=project.id,
            created_by=actor.id,
            country_code=country,
            details=_empty_details(country),
        )
    )
    record_activity(
        db,
        project,
        actor,
        "project.created",
        f"Project {project.project_number} created ({country.value} country pack)",
        {"project_number": project.project_number, "country_code": country.value},
        ip=ip,
    )
    return project


def _empty_details(country: CountryCode) -> dict[str, Any]:
    model = IndiaAuthorityDetails() if country == CountryCode.IN else USAuthorityDetails()
    return model.model_dump(mode="json")


def update_project(
    db: Session,
    *,
    project: Project,
    actor: User,
    changes: dict[str, Any],
    ip: str | None,
) -> list[str]:
    for key in list(changes):
        if changes[key] is None and key in _NON_NULLABLE:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} cannot be empty.")
    if changes.get("pm_surya_ghar_scheme") and project.country_code != CountryCode.IN:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The PM Surya Ghar scheme flag applies only to India projects.",
        )
    if "client_id" in changes:
        _check_client(db, project.organization_id, changes["client_id"])
        if changes["client_id"] != project.client_id:
            from azra_api.quotes.models import (
                Quote,
                QuoteStatus,
            )  # import cycle: quotes read projects

            pending = db.scalar(
                select(Quote.quote_number).where(
                    Quote.project_id == project.id, Quote.status == QuoteStatus.SENT
                )
            )
            if pending is not None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Quote {pending} is waiting for the client's decision. Withdraw it before "
                    "changing the project's client.",
                )
    if "project_manager_id" in changes:
        _check_project_manager(db, project.organization_id, changes["project_manager_id"])
    if "project_number" in changes:
        _check_number_free(db, project.organization_id, changes["project_number"], project.id)
    for kw_key, w_key in (
        ("target_dc_capacity_kw", "target_dc_capacity_w"),
        ("target_ac_capacity_kw", "target_ac_capacity_w"),
    ):
        if kw_key in changes:
            value = changes.pop(kw_key)
            changes[w_key] = None if value is None else Decimal(value) * _KW
    if "equipment_intake" in changes:
        equipment = EquipmentIntake.model_validate(changes["equipment_intake"])
        _check_datasheets(db, project, equipment)
        changes["equipment_intake"] = equipment.model_dump(mode="json")
    changed: list[str] = []
    for key, value in changes.items():
        if getattr(project, key) != value:
            setattr(project, key, value)
            changed.append(key)
    # Moving between wizard steps alone is not worth a timeline entry.
    meaningful = [c for c in changed if c != "wizard_step"]
    if meaningful:
        record_activity(
            db,
            project,
            actor,
            "project.updated",
            "Project details updated: " + ", ".join(_label(c) for c in sorted(meaningful)),
            {"fields": sorted(meaningful)},
            ip=ip,
        )
    return changed


def _check_datasheets(db: Session, project: Project, equipment: EquipmentIntake) -> None:
    ids = {
        entry.datasheet_file_id
        for entry in (equipment.module, equipment.inverter, equipment.battery)
        if entry is not None and entry.datasheet_file_id is not None
    }
    if not ids:
        return
    found = set(
        db.scalars(
            select(StoredFile.id).where(
                StoredFile.id.in_(ids),
                StoredFile.project_id == project.id,
                StoredFile.organization_id == project.organization_id,
            )
        )
    )
    if found != ids:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A linked datasheet is not a file of this project.",
        )


def _label(field: str) -> str:
    return field_label(field.replace("_capacity_w", "_capacity_kw"))


# ---- Authority / jurisdiction --------------------------------------------------------------


def get_authority(db: Session, project: Project) -> ProjectAuthorityProfile:
    profile = db.scalar(
        select(ProjectAuthorityProfile).where(
            ProjectAuthorityProfile.project_id == project.id,
            ProjectAuthorityProfile.organization_id == project.organization_id,
        )
    )
    if profile is None:  # pragma: no cover - created with every project
        profile = ProjectAuthorityProfile(
            organization_id=project.organization_id,
            project_id=project.id,
            country_code=project.country_code,
            details=_empty_details(project.country_code),
        )
        db.add(profile)
        db.flush()
    return profile


def update_authority(
    db: Session,
    *,
    project: Project,
    actor: User,
    india: IndiaAuthorityDetails | None,
    us: USAuthorityDetails | None,
    ip: str | None,
) -> ProjectAuthorityProfile:
    profile = get_authority(db, project)
    if project.country_code == CountryCode.IN:
        if us is not None or india is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "This is an India project: send India authority details only.",
            )
        details = india.model_dump(mode="json")
    else:
        if india is not None or us is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "This is a US project: send US authority details only.",
            )
        details = us.model_dump(mode="json")
    if details == profile.details:
        return profile
    profile.details = details
    summary = "Authority details updated"
    if profile.profile_id is not None:
        # The linked profile was confirmed for the previous details; link it again after review.
        profile.profile_id = None
        profile.profile_version = None
        profile.verified_status = VerifiedStatus.UNVERIFIED
        profile.verified_by = None
        profile.verified_at = None
        summary += " (jurisdiction profile unlinked for re-review)"
    if profile.unverified_acknowledged_at is not None:
        # The acknowledgement covered the previous data; a reviewer must look again.
        profile.unverified_acknowledged_at = None
        profile.unverified_acknowledged_by = None
        summary += " (jurisdiction acknowledgement cleared for re-review)"
    record_activity(db, project, actor, "project.authority_updated", summary, ip=ip)
    return profile


def acknowledge_unverified(
    db: Session, *, project: Project, actor: User, ip: str | None
) -> ProjectAuthorityProfile:
    profile = get_authority(db, project)
    if effective_status(db, profile) == VerifiedStatus.VERIFIED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This project already uses a verified jurisdiction profile."
        )
    profile.unverified_acknowledged_by = actor.id
    profile.unverified_acknowledged_at = utcnow()
    record_activity(
        db,
        project,
        actor,
        "project.jurisdiction_acknowledged",
        "Unverified jurisdiction acknowledged by engineering reviewer",
        {"statement": ACKNOWLEDGEMENT_STATEMENT},
        ip=ip,
    )
    return profile


LINK_STATEMENT = (
    "I confirm that this verified jurisdiction profile covers this project's site, authority and"
    " utility. Software checks are not authority approval; final issue still needs authorised"
    " engineer review."
)
_EXPIRED_MESSAGE = (
    "The linked jurisdiction profile is no longer current (withdrawn or past its re-review date)."
    " Outputs are labelled as unverified until a current profile is linked."
)


def linked_profile(db: Session, profile: ProjectAuthorityProfile) -> JurisdictionProfile | None:
    return db.get(JurisdictionProfile, profile.profile_id) if profile.profile_id else None


def effective_status(db: Session, profile: ProjectAuthorityProfile) -> VerifiedStatus:
    """The stored status, except that a link to a profile that is no longer current (withdrawn
    or past its re-review date) counts as expired (blueprint 3: "missing, expired or not
    verified")."""
    if profile.verified_status != VerifiedStatus.VERIFIED:
        return profile.verified_status
    linked = linked_profile(db, profile)
    if linked is None or not rules.profile_current(linked):
        return VerifiedStatus.EXPIRED
    return VerifiedStatus.VERIFIED


def jurisdiction_state(
    db: Session, profile: ProjectAuthorityProfile, people: dict[uuid.UUID, PersonRef]
) -> JurisdictionState:
    current = effective_status(db, profile)
    verified = current == VerifiedStatus.VERIFIED
    ack_by = profile.unverified_acknowledged_by
    linked = linked_profile(db, profile)
    message = ""
    if current == VerifiedStatus.EXPIRED:
        message = _EXPIRED_MESSAGE
    elif not verified:
        message = _UNVERIFIED_MESSAGE[profile.country_code]
    return JurisdictionState(
        verified_status=current,
        label=VERIFIED_LABEL if verified else UNVERIFIED_LABEL,
        message=message,
        acknowledged=profile.unverified_acknowledged_at is not None,
        acknowledged_by=people.get(ack_by) if ack_by else None,
        acknowledged_at=profile.unverified_acknowledged_at,
        acknowledgement_statement=ACKNOWLEDGEMENT_STATEMENT,
        profile=LinkedProfile(
            id=linked.id,
            label=f"{linked.name} v{linked.profile_version}",
            status=linked.status.value,
            review_due_at=linked.review_due_at,
            linked_by=people.get(profile.verified_by) if profile.verified_by else None,
            linked_at=profile.verified_at,
            problem=None if verified else _EXPIRED_MESSAGE,
        )
        if linked
        else None,
        link_statement=LINK_STATEMENT,
    )


def link_jurisdiction_profile(
    db: Session,
    *,
    project: Project,
    actor: User,
    profile_id: uuid.UUID | None,
    ip: str | None,
) -> None:
    authority = get_authority(db, project)
    if profile_id is None:
        if authority.profile_id is None:
            return
        authority.profile_id = None
        authority.profile_version = None
        authority.verified_status = VerifiedStatus.UNVERIFIED
        authority.verified_by = None
        authority.verified_at = None
        record_activity(
            db, project, actor, "project.jurisdiction_profile_unlinked",
            "Jurisdiction profile unlinked; outputs are labelled unverified", ip=ip,
        )  # fmt: skip
        return
    linked = rules.get_profile_or_404(db, profile_id, admin=False)
    problem = rules.profile_problem(linked, project)
    if problem:
        raise HTTPException(status.HTTP_409_CONFLICT, problem)
    authority.profile_id = linked.id
    authority.profile_version = linked.profile_version
    authority.verified_status = VerifiedStatus.VERIFIED
    authority.verified_by = actor.id
    authority.verified_at = utcnow()
    record_activity(
        db,
        project,
        actor,
        "project.jurisdiction_profile_linked",
        f"Verified jurisdiction profile {linked.name} v{linked.profile_version} linked",
        {
            "profile_id": str(linked.id),
            "version": linked.profile_version,
            "review_due_at": linked.review_due_at.isoformat() if linked.review_due_at else None,
            "statement": LINK_STATEMENT,
        },
        ip=ip,
    )


# ---- Rule pack -----------------------------------------------------------------------------

RULE_PACK_STATEMENT = (
    "I confirm that this rule pack applies to this project's country, jurisdiction and permit"
    " date. Its values come from the cited sources; checks that use them are calculation checks,"
    " not approvals."
)


def project_rule_pack(
    db: Session,
    project: Project,
    profile: ProjectAuthorityProfile,
    people: dict[uuid.UUID, PersonRef],
) -> ProjectRulePack | None:
    pack = rules.selected_pack(db, profile)
    if pack is None:
        return None
    problem = rules.pack_problem(pack, project)
    selected_by = profile.rule_pack_selected_by
    return ProjectRulePack(
        id=pack.id,
        pack_key=pack.pack_key,
        name=pack.name,
        version=pack.version,
        label=f"{pack.name} v{pack.version}",
        country_code=pack.country_code,
        jurisdiction_level=pack.jurisdiction_level.value,
        jurisdiction_key=pack.jurisdiction_key,
        effective_from=pack.effective_from,
        effective_to=pack.effective_to,
        status=pack.status.value,
        content_sha256=pack.content_sha256,
        selected_by=people.get(selected_by) if selected_by else None,
        selected_at=profile.rule_pack_selected_at,
        reference_date=rules.reference_date(project),
        usable=problem is None,
        problem=problem,
    )


def select_rule_pack(
    db: Session,
    *,
    project: Project,
    actor: User,
    rule_pack_id: uuid.UUID | None,
    ip: str | None,
) -> None:
    profile = get_authority(db, project)
    if rule_pack_id is None:
        if profile.rule_pack_id is None:
            return
        profile.rule_pack_id = None
        profile.rule_pack_selected_by = None
        profile.rule_pack_selected_at = None
        record_activity(db, project, actor, "project.rule_pack_cleared", "Rule pack cleared", ip=ip)
        return
    pack = rules.get_pack_or_404(db, rule_pack_id, admin=False)
    problem = rules.pack_problem(pack, project)
    if problem:
        raise HTTPException(status.HTTP_409_CONFLICT, problem)
    profile.rule_pack_id = pack.id
    profile.rule_pack_selected_by = actor.id
    profile.rule_pack_selected_at = utcnow()
    record_activity(
        db,
        project,
        actor,
        "project.rule_pack_selected",
        f"Rule pack {pack.name} v{pack.version} selected and confirmed applicable",
        {
            "rule_pack_id": str(pack.id),
            "version": pack.version,
            "content_sha256": pack.content_sha256,
            "statement": RULE_PACK_STATEMENT,
        },
        ip=ip,
    )


# ---- Deliverables --------------------------------------------------------------------------


def replace_deliverables(
    db: Session,
    *,
    project: Project,
    actor: User,
    items: list[dict[str, Any]],
    ip: str | None,
) -> None:
    existing = list(
        db.scalars(
            select(ProjectDeliverable).where(
                ProjectDeliverable.project_id == project.id,
                ProjectDeliverable.organization_id == project.organization_id,
            )
        )
    )
    if any(d.issued_document_id is not None for d in existing):  # pragma: no cover - Sprint 8
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Issued deliverables cannot be replaced; add a revision."
        )
    for d in existing:
        db.delete(d)
    db.flush()
    for position, item in enumerate(items):
        db.add(
            ProjectDeliverable(
                organization_id=project.organization_id,
                project_id=project.id,
                created_by=actor.id,
                position=position,
                **item,
            )
        )
    record_activity(
        db,
        project,
        actor,
        "project.deliverables_updated",
        f"Deliverables updated ({len(items)} listed)",
        {"types": [str(i["deliverable_type"]) for i in items]},
        ip=ip,
    )


# ---- Intake --------------------------------------------------------------------------------


def evaluate(db: Session, project: Project) -> intake_policy.IntakeResult:
    profile = get_authority(db, project)
    categories = set(
        db.scalars(
            select(StoredFile.category).where(
                StoredFile.project_id == project.id,
                StoredFile.organization_id == project.organization_id,
                StoredFile.superseded_by_file_id.is_(None),
            )
        )
    )
    required_deliverables = int(
        db.scalar(
            select(func.count())
            .select_from(ProjectDeliverable)
            .where(
                ProjectDeliverable.project_id == project.id,
                ProjectDeliverable.organization_id == project.organization_id,
                ProjectDeliverable.required.is_(True),
            )
        )
        or 0
    )
    return intake_policy.evaluate_intake(
        intake_policy.IntakeSnapshot(
            country_code=project.country_code,
            project_type=project.project_type,
            has_client=project.client_id is not None,
            address=project.address,
            city_county=project.city_county,
            state_region=project.state_region,
            latitude=project.latitude,
            longitude=project.longitude,
            utility_or_discom=project.utility_or_discom,
            ahj_name=project.ahj_name,
            grid_connection=project.grid_connection,
            service_voltage_v=project.service_voltage_v,
            service_phase=project.service_phase,
            frequency_hz=project.frequency_hz,
            target_dc_capacity_w=project.target_dc_capacity_w,
            target_ac_capacity_w=project.target_ac_capacity_w,
            due_date_set=project.due_date is not None,
            required_deliverable_count=required_deliverables,
            file_categories=categories,
            authority_details=profile.details,
            verified_status=effective_status(db, profile),
            unverified_acknowledged=profile.unverified_acknowledged_at is not None,
        )
    )


def intake_report(result: intake_policy.IntakeResult) -> IntakeReport:
    return IntakeReport(
        policy_version=result.policy_version,
        ready_for_engineering=result.ready_for_engineering,
        required_missing=len(result.required_missing),
        recommended_missing=len(result.recommended_missing),
        items=[
            IntakeItemOut(key=i.key, label=i.label, level=i.level, complete=i.complete, hint=i.hint)
            for i in result.items
        ],
    )


# ---- Status --------------------------------------------------------------------------------


def change_status(
    db: Session,
    *,
    project: Project,
    actor: User,
    new_status: ProjectStatus,
    note: str | None,
    ip: str | None,
) -> None:
    if new_status == project.status:
        raise HTTPException(status.HTTP_409_CONFLICT, "The project already has that status.")
    if new_status in SIGNOFF_REQUIRED:
        _require_signoff(db, project, new_status)
    if new_status in INTAKE_GATED:
        result = evaluate(db, project)
        if not result.ready_for_engineering:
            missing = [i.label for i in result.required_missing]
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "message": "Intake is incomplete. Complete the required items first.",
                    "missing": missing,
                },
            )
    old = project.status
    project.status = new_status
    details: dict[str, Any] = {"from": old.value, "to": new_status.value}
    if new_status == ProjectStatus.ENGINEERING_IN_PROGRESS:
        from azra_api.billing.service import charge_project  # import cycle: billing reads projects

        charge = charge_project(db, project, actor)
        if charge is not None:
            details["credits_used"] = -charge.credit_delta
    if note:
        details["note"] = note
    record_activity(
        db,
        project,
        actor,
        "project.status_changed",
        f"Status changed from {_status_label(old)} to {_status_label(new_status)}",
        details,
        ip=ip,
    )


def _require_signoff(db: Session, project: Project, new_status: ProjectStatus) -> None:
    """Approved for issue needs an internally approved (or issued) latest revision; delivered
    needs an issued one with its issued package ready (ADR 0011, ADR 0014)."""
    from azra_api.design.models import DesignRevision, RevisionStatus
    from azra_api.documents.models import (
        DocumentPackage,
        PackageKind,
        PackageStatus,
    )

    latest = db.scalar(
        select(DesignRevision)
        .where(
            DesignRevision.project_id == project.id,
            DesignRevision.organization_id == project.organization_id,
        )
        .order_by(DesignRevision.revision_number.desc())
        .limit(1)
    )
    if new_status == ProjectStatus.APPROVED_FOR_ISSUE:
        if latest is None or latest.status not in (
            RevisionStatus.APPROVED,
            RevisionStatus.ISSUED,
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Approved for issue needs the latest design revision approved by an approving "
                "engineer in internal review.",
            )
        return
    issued = (
        latest is not None
        and latest.status == RevisionStatus.ISSUED
        and db.scalar(
            select(DocumentPackage.id).where(
                DocumentPackage.design_revision_id == latest.id,
                DocumentPackage.package_kind == PackageKind.ISSUE,
                DocumentPackage.status == PackageStatus.READY,
            )
        )
        is not None
    )
    if not issued:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Delivered needs the latest design revision issued by an approving engineer, with "
            "its issued package ready.",
        )


def _status_label(value: ProjectStatus) -> str:
    return value.value.replace("_", " ").capitalize()


# ---- Output builders -----------------------------------------------------------------------


def people_by_id(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(wanted)))
    }


def _kw(value: Decimal | None) -> Decimal | None:
    """W -> kW for the API, without trailing zeros or exponent notation (10, not 1E+1)."""
    if value is None:
        return None
    kw = (value / _KW).normalize()
    exponent = kw.as_tuple().exponent
    return kw.quantize(Decimal(1)) if isinstance(exponent, int) and exponent > 0 else kw


def summary(
    project: Project, client: Client | None, people: dict[uuid.UUID, PersonRef]
) -> ProjectSummary:
    return ProjectSummary(
        id=project.id,
        project_number=project.project_number,
        name=project.name,
        client=ClientRef(id=client.id, company_name=client.company_name) if client else None,
        project_type=project.project_type,
        country_code=project.country_code,
        state_region=project.state_region,
        city_county=project.city_county,
        status=project.status,
        priority=project.priority,
        target_dc_capacity_kw=_kw(project.target_dc_capacity_w),
        target_ac_capacity_kw=_kw(project.target_ac_capacity_w),
        project_manager=people.get(project.project_manager_id)
        if project.project_manager_id
        else None,
        due_date=project.due_date,
        wizard_step=project.wizard_step,
        updated_at=project.updated_at,
    )


def detail(db: Session, project: Project) -> ProjectOut:
    db.refresh(project)
    profile = get_authority(db, project)
    client = (
        db.scalar(
            select(Client).where(
                Client.id == project.client_id, Client.organization_id == project.organization_id
            )
        )
        if project.client_id
        else None
    )
    deliverables = db.scalars(
        select(ProjectDeliverable)
        .where(
            ProjectDeliverable.project_id == project.id,
            ProjectDeliverable.organization_id == project.organization_id,
        )
        .order_by(ProjectDeliverable.position, ProjectDeliverable.id)
    ).all()
    people = people_by_id(
        db,
        {
            project.project_manager_id,
            project.design_engineer_id,
            project.qa_checker_id,
            project.created_by,
            profile.unverified_acknowledged_by,
            profile.rule_pack_selected_by,
            profile.verified_by,
        },
    )
    india = us = None
    if profile.country_code == CountryCode.IN:
        india = IndiaAuthorityDetails.model_validate(profile.details)
    else:
        us = USAuthorityDetails.model_validate(profile.details)
    return ProjectOut(
        id=project.id,
        project_number=project.project_number,
        name=project.name,
        client=ClientRef(id=client.id, company_name=client.company_name) if client else None,
        project_type=project.project_type,
        country_code=project.country_code,
        pm_surya_ghar_scheme=project.pm_surya_ghar_scheme,
        currency=project.currency,
        unit_system=project.unit_system,
        timezone=project.timezone,
        address=project.address,
        city_county=project.city_county,
        district=project.district,
        state_region=project.state_region,
        postal_code=project.postal_code,
        latitude=project.latitude,
        longitude=project.longitude,
        utility_or_discom=project.utility_or_discom,
        ahj_name=project.ahj_name,
        grid_connection=project.grid_connection,
        service_voltage_v=project.service_voltage_v,
        service_phase=project.service_phase,
        frequency_hz=project.frequency_hz,
        target_dc_capacity_kw=_kw(project.target_dc_capacity_w),
        target_ac_capacity_kw=_kw(project.target_ac_capacity_w),
        existing_service_notes=project.existing_service_notes,
        equipment_intake=EquipmentIntake.model_validate(project.equipment_intake or {}),
        status=project.status,
        priority=project.priority,
        project_manager=people.get(project.project_manager_id)
        if project.project_manager_id
        else None,
        design_engineer=people.get(project.design_engineer_id)
        if project.design_engineer_id
        else None,
        qa_checker=people.get(project.qa_checker_id) if project.qa_checker_id else None,
        due_date=project.due_date,
        permit_submission_date=project.permit_submission_date,
        wizard_step=project.wizard_step,
        notes=project.notes,
        authority=AuthorityOut(
            country_code=profile.country_code,
            india=india,
            us=us,
            profile_id=profile.profile_id,
            profile_version=profile.profile_version,
        ),
        jurisdiction=jurisdiction_state(db, profile, people),
        rule_pack=project_rule_pack(db, project, profile, people),
        rule_pack_statement=RULE_PACK_STATEMENT,
        deliverables=[DeliverableOut.model_validate(d) for d in deliverables],
        intake=intake_report(evaluate(db, project)),
        created_by=people.get(project.created_by) if project.created_by else None,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )
