"""Internal QA review workflow (blueprint 6, 7.2 steps 9-11, 19.4; ADR 0011).

Lifecycle of a revision: draft -> in_review (submitted against a ready package that matches the
revision) -> checked (independent checker approves) -> approved (approving engineer signs).
Either reviewer can reject, which returns the revision to draft. Independence is enforced: the
checker can't be the submitter, and the approving engineer can't be the submitter or the
checker. Approval is an internal technical record; it never issues documents to a client and
never stands in for a permit, interconnection or authority approval.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.core.clock import utcnow
from azra_api.design.models import DesignRevision, RevisionStatus
from azra_api.documents import service as documents
from azra_api.documents.models import DocumentPackage, PackageStatus
from azra_api.files.models import StoredFile
from azra_api.identity.models import MembershipStatus, OrganizationMembership, User
from azra_api.identity.roles import INTERNAL_ROLES, ROLE_LABELS, Role
from azra_api.projects.models import Project
from azra_api.projects.service import people_by_id, record_activity
from azra_api.reviews.checklist import BASELINE_DESCRIPTION, BASELINE_NAME, baseline_items
from azra_api.reviews.models import (
    ChecklistResult,
    FindingStatus,
    QaChecklistItem,
    QaChecklistTemplate,
    QaFinding,
    QaReview,
    ReviewSignoff,
    ReviewStatus,
    SignoffDecision,
    SignoffType,
    TemplateStatus,
)
from azra_api.reviews.schemas import (
    ChecklistItemIn,
    ChecklistItemOut,
    FindingIn,
    FindingOut,
    LocationRef,
    ResolveIn,
    ReviewOut,
    ReviewStateOut,
    SignoffOut,
    TemplateIn,
    TemplateItemOut,
    TemplateOut,
)

NOTE_REQUIRED = (ChecklistResult.FAIL, ChecklistResult.WARNING, ChecklistResult.NOT_APPLICABLE)


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _forbidden(message: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, message)


# ---- Templates -----------------------------------------------------------------------------


def list_templates(db: Session, org_id: uuid.UUID, actor: User) -> list[QaChecklistTemplate]:
    """The organisation's templates. The baseline is created the first time it is needed."""
    rows = list(
        db.scalars(
            select(QaChecklistTemplate)
            .where(QaChecklistTemplate.organization_id == org_id)
            .order_by(QaChecklistTemplate.name, QaChecklistTemplate.version.desc())
        )
    )
    if rows:
        return rows
    baseline = QaChecklistTemplate(
        organization_id=org_id,
        created_by=actor.id,
        name=BASELINE_NAME,
        version=1,
        description=BASELINE_DESCRIPTION,
        items=baseline_items(),
    )
    db.add(baseline)
    db.flush()
    return [baseline]


def create_template(
    db: Session, org_id: uuid.UUID, actor: User, body: TemplateIn
) -> QaChecklistTemplate:
    db.execute(
        select(QaChecklistTemplate.id)
        .where(QaChecklistTemplate.organization_id == org_id)
        .with_for_update()
    )
    latest = db.scalar(
        select(func.max(QaChecklistTemplate.version)).where(
            QaChecklistTemplate.organization_id == org_id,
            QaChecklistTemplate.name == body.name.strip(),
        )
    )
    template = QaChecklistTemplate(
        organization_id=org_id,
        created_by=actor.id,
        name=body.name.strip(),
        version=(latest or 0) + 1,
        description=body.description.strip(),
        items=[i.model_dump() for i in body.items],
    )
    db.add(template)
    db.flush()
    return template


def get_template_or_404(
    db: Session, org_id: uuid.UUID, template_id: uuid.UUID
) -> QaChecklistTemplate:
    template = db.scalar(
        select(QaChecklistTemplate).where(
            QaChecklistTemplate.id == template_id,
            QaChecklistTemplate.organization_id == org_id,
        )
    )
    if template is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Checklist template not found.")
    return template


def template_out(db: Session, templates: list[QaChecklistTemplate]) -> list[TemplateOut]:
    people = people_by_id(db, {t.created_by for t in templates})
    return [
        TemplateOut(
            id=t.id,
            name=t.name,
            version=t.version,
            description=t.description,
            items=[TemplateItemOut.model_validate(i) for i in t.items],
            status=t.status,
            created_by=people.get(t.created_by) if t.created_by else None,
            created_at=t.created_at,
        )
        for t in templates
    ]


# ---- Reading -------------------------------------------------------------------------------


def _reviews(db: Session, rev: DesignRevision) -> list[QaReview]:
    return list(
        db.scalars(
            select(QaReview)
            .where(
                QaReview.design_revision_id == rev.id,
                QaReview.organization_id == rev.organization_id,
            )
            .order_by(QaReview.review_number.desc())
        )
    )


def open_review(db: Session, rev: DesignRevision) -> QaReview | None:
    return db.scalar(
        select(QaReview).where(
            QaReview.design_revision_id == rev.id,
            QaReview.organization_id == rev.organization_id,
            QaReview.status.in_([ReviewStatus.IN_CHECK, ReviewStatus.CHECKED]),
        )
    )


def get_review_or_404(db: Session, rev: DesignRevision, review_id: uuid.UUID) -> QaReview:
    review = db.scalar(
        select(QaReview).where(
            QaReview.id == review_id,
            QaReview.design_revision_id == rev.id,
            QaReview.organization_id == rev.organization_id,
        )
    )
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found.")
    return review


def _items(db: Session, review_ids: list[uuid.UUID]) -> list[QaChecklistItem]:
    if not review_ids:
        return []
    return list(
        db.scalars(
            select(QaChecklistItem)
            .where(QaChecklistItem.review_id.in_(review_ids))
            .order_by(QaChecklistItem.position)
        )
    )


def _signoffs(db: Session, review_ids: list[uuid.UUID]) -> list[ReviewSignoff]:
    if not review_ids:
        return []
    return list(
        db.scalars(
            select(ReviewSignoff)
            .where(ReviewSignoff.review_id.in_(review_ids))
            .order_by(ReviewSignoff.signed_at)
        )
    )


def _findings(db: Session, rev: DesignRevision) -> list[QaFinding]:
    return list(
        db.scalars(
            select(QaFinding)
            .where(
                QaFinding.design_revision_id == rev.id,
                QaFinding.organization_id == rev.organization_id,
            )
            .order_by(QaFinding.finding_number)
        )
    )


def get_finding_or_404(db: Session, rev: DesignRevision, finding_id: uuid.UUID) -> QaFinding:
    finding = db.scalar(
        select(QaFinding).where(
            QaFinding.id == finding_id,
            QaFinding.design_revision_id == rev.id,
            QaFinding.organization_id == rev.organization_id,
        )
    )
    if finding is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found.")
    return finding


def latest_ready_package(db: Session, rev: DesignRevision) -> DocumentPackage | None:
    return db.scalar(
        select(DocumentPackage)
        .where(
            DocumentPackage.design_revision_id == rev.id,
            DocumentPackage.organization_id == rev.organization_id,
            DocumentPackage.status == PackageStatus.READY,
        )
        .order_by(DocumentPackage.package_number.desc())
        .limit(1)
    )


def current_content(db: Session, project: Project, rev: DesignRevision, actor: User) -> str:
    snapshot = documents.gather(db, project, rev, actor).model_dump(mode="json")
    return documents.content_sha256(snapshot)


def statement(kind: SignoffType, rev: DesignRevision, package_number: int | None) -> str:
    package = f"draft package {package_number}" if package_number else "its draft package"
    act = "checked" if kind == SignoffType.CHECK else "reviewed for internal technical approval"
    return (
        f"I have {act} revision {rev.revision_code} as shown in {package} and record this "
        "decision under my own name. This is an internal engineering review record. It is not "
        "a permit, interconnection or authority approval, and it does not issue documents to "
        "the client."
    )


def _submit_blockers(db: Session, project: Project, rev: DesignRevision, actor: User) -> list[str]:
    if rev.status != RevisionStatus.DRAFT:
        return [f"Revision {rev.revision_code} is {rev.status.value.replace('_', ' ')}."]
    package = latest_ready_package(db, rev)
    if package is None:
        return ["Generate a draft document package first: reviewers sign against a package."]
    if documents.content_sha256(package.input_snapshot) != current_content(db, project, rev, actor):
        return [
            f"The design or project changed after draft package {package.package_number} was "
            "generated. Generate a new package so the reviewers see the current design."
        ]
    return []


def _check_blockers(
    review: QaReview | None, items: list[QaChecklistItem], findings: list[QaFinding]
) -> list[str]:
    if review is None or review.status != ReviewStatus.IN_CHECK:
        return ["No review is waiting for the checker."]
    out: list[str] = []
    unchecked = [i for i in items if i.result == ChecklistResult.NOT_CHECKED]
    if unchecked:
        out.append(f"{len(unchecked)} checklist item(s) are NOT CHECKED.")
    failed = [i for i in items if i.result == ChecklistResult.FAIL]
    if failed:
        out.append(f"{len(failed)} checklist item(s) are FAIL.")
    still_open = [f for f in findings if f.status != FindingStatus.CLOSED]
    if still_open:
        out.append(f"{len(still_open)} finding(s) are not closed.")
    return out


def _approval_blockers(review: QaReview | None) -> list[str]:
    if review is None or review.status != ReviewStatus.CHECKED:
        return ["The independent check has not been signed yet."]
    return []


def review_state(db: Session, project: Project, rev: DesignRevision, actor: User) -> ReviewStateOut:
    reviews = _reviews(db, rev)
    ids = [r.id for r in reviews]
    items = _items(db, ids)
    signoffs = _signoffs(db, ids)
    findings = _findings(db, rev)
    packages = {
        p.id: p.package_number
        for p in db.scalars(
            select(DocumentPackage).where(
                DocumentPackage.id.in_({r.document_package_id for r in reviews})
            )
        )
    }
    people = people_by_id(
        db,
        {r.created_by for r in reviews}
        | {i.checked_by for i in items}
        | {s.reviewer_id for s in signoffs}
        | {f.created_by for f in findings}
        | {f.assigned_to for f in findings}
        | {f.resolved_by for f in findings}
        | {f.closed_by for f in findings}
        | {rev.approved_by},
    )

    def person(uid: uuid.UUID | None) -> Any:
        return people.get(uid) if uid else None

    titles = {(i.review_id, i.item_key): i.title for i in items}
    numbers = {r.id: r.review_number for r in reviews}
    current = open_review(db, rev)
    current_items = [i for i in items if current and i.review_id == current.id]
    latest = latest_ready_package(db, rev)
    return ReviewStateOut(
        revision_id=rev.id,
        revision_code=rev.revision_code,
        revision_status=rev.status,
        approved_by=person(rev.approved_by),
        approved_at=rev.approved_at,
        reviews=[
            ReviewOut(
                id=r.id,
                review_number=r.review_number,
                status=r.status,
                submitted_by=person(r.created_by),
                submitted_at=r.created_at,
                submission_note=r.submission_note,
                document_package_id=r.document_package_id,
                package_number=packages.get(r.document_package_id, 0),
                content_sha256=r.content_sha256,
                template_name=r.template_name,
                template_version=r.template_version,
                items=[
                    ChecklistItemOut(
                        id=i.id,
                        position=i.position,
                        item_key=i.item_key,
                        title=i.title,
                        guidance=i.guidance,
                        result=i.result,
                        note=i.note,
                        evidence_file_id=i.evidence_file_id,
                        checked_by=person(i.checked_by),
                        checked_at=i.checked_at,
                    )
                    for i in items
                    if i.review_id == r.id
                ],
                signoffs=[
                    SignoffOut(
                        id=s.id,
                        review_type=s.review_type,
                        reviewer=people[s.reviewer_id],
                        reviewer_role=s.reviewer_role,
                        decision=s.decision,
                        comments=s.comments,
                        statement=s.statement,
                        revision_code=s.revision_code,
                        document_package_id=s.document_package_id,
                        content_sha256=s.content_sha256,
                        signed_at=s.signed_at,
                    )
                    for s in signoffs
                    if s.review_id == r.id
                ],
                closed_at=r.closed_at,
            )
            for r in reviews
        ],
        findings=[
            FindingOut(
                id=f.id,
                finding_number=f.finding_number,
                review_id=f.review_id,
                review_number=numbers.get(f.review_id, 0),
                category=f.category,
                category_title=titles.get((f.review_id, f.category), f.category),
                severity=f.severity,
                description=f.description,
                location=LocationRef.model_validate(f.location_reference or {}),
                assigned_to=person(f.assigned_to),
                due_date=f.due_date,
                status=f.status,
                resolution_note=f.resolution_note,
                resolution_evidence_file_id=f.resolution_evidence_file_id,
                resolved_by=person(f.resolved_by),
                resolved_at=f.resolved_at,
                closed_by=person(f.closed_by),
                closed_at=f.closed_at,
                created_by=person(f.created_by),
                created_at=f.created_at,
            )
            for f in findings
        ],
        open_findings=sum(1 for f in findings if f.status != FindingStatus.CLOSED),
        submit_blockers=_submit_blockers(db, project, rev, actor),
        check_blockers=_check_blockers(current, current_items, findings),
        approval_blockers=_approval_blockers(current),
        check_statement=statement(
            SignoffType.CHECK, rev, packages.get(current.document_package_id) if current else None
        ),
        approval_statement=statement(
            SignoffType.APPROVAL,
            rev,
            packages.get(current.document_package_id)
            if current
            else (latest.package_number if latest else None),
        ),
    )


# ---- Checks shared by the actions ----------------------------------------------------------


def _check_file(db: Session, project: Project, file_id: uuid.UUID | None) -> None:
    if file_id is None:
        return
    found = db.scalar(
        select(StoredFile.id).where(
            StoredFile.id == file_id,
            StoredFile.organization_id == project.organization_id,
            StoredFile.project_id == project.id,
        )
    )
    if found is None:
        raise _invalid("The evidence file must be one of this project's files.")


def _check_assignee(db: Session, org_id: uuid.UUID, user_id: uuid.UUID | None) -> None:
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
        raise _invalid("Findings can only be assigned to an active member of your team.")


def _require_checker_not_submitter(review: QaReview, actor: User) -> None:
    if review.created_by == actor.id:
        raise _forbidden("Independent check: the person who submitted this review can't check it.")


def _require_in_check(review: QaReview) -> None:
    if review.status != ReviewStatus.IN_CHECK:
        raise _conflict(f"Review {review.review_number} is not waiting for the checker.")


# ---- Actions -------------------------------------------------------------------------------


def submit(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    template_id: uuid.UUID | None,
    note: str,
    ip: str | None,
) -> QaReview:
    """Call with the revision locked for edit."""
    blockers = _submit_blockers(db, project, rev, actor)
    if blockers:
        raise _conflict(blockers[0])
    package = latest_ready_package(db, rev)
    if package is None:  # pragma: no cover - covered by the blockers above
        raise _conflict("Generate a draft document package first.")
    templates = list_templates(db, project.organization_id, actor)
    if template_id is None:
        active = [t for t in templates if t.status == TemplateStatus.ACTIVE]
        baseline = [t for t in active if t.name == BASELINE_NAME]
        choices = baseline or active
        if not choices:
            raise _invalid("No active checklist template. Ask an admin to create one.")
        template = choices[0]
    else:
        template = get_template_or_404(db, project.organization_id, template_id)
        if template.status != TemplateStatus.ACTIVE:
            raise _invalid("That checklist template is retired. Choose an active one.")
    number = (
        db.scalar(
            select(func.max(QaReview.review_number)).where(QaReview.design_revision_id == rev.id)
        )
        or 0
    ) + 1
    review = QaReview(
        organization_id=project.organization_id,
        created_by=actor.id,
        project_id=project.id,
        design_revision_id=rev.id,
        review_number=number,
        document_package_id=package.id,
        content_sha256=documents.content_sha256(package.input_snapshot),
        template_id=template.id,
        template_name=template.name,
        template_version=template.version,
        submission_note=note.strip(),
    )
    db.add(review)
    db.flush()
    for position, item in enumerate(template.items, start=1):
        db.add(
            QaChecklistItem(
                organization_id=project.organization_id,
                created_by=actor.id,
                review_id=review.id,
                position=position,
                item_key=item["key"],
                title=item["title"],
                guidance=item.get("guidance", ""),
            )
        )
    rev.status = RevisionStatus.IN_REVIEW
    record_activity(
        db,
        project,
        actor,
        "review.submitted",
        f"{rev.revision_code}: submitted for review {number} with draft package "
        f"{package.package_number}",
        {"revision_id": str(rev.id), "review_id": str(review.id), "package_id": str(package.id)},
        ip=ip,
    )
    db.flush()
    return review


def update_item(
    db: Session,
    *,
    project: Project,
    review: QaReview,
    item_id: uuid.UUID,
    actor: User,
    body: ChecklistItemIn,
) -> QaChecklistItem:
    _require_in_check(review)
    _require_checker_not_submitter(review, actor)
    item = db.scalar(
        select(QaChecklistItem).where(
            QaChecklistItem.id == item_id,
            QaChecklistItem.review_id == review.id,
            QaChecklistItem.organization_id == review.organization_id,
        )
    )
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Checklist item not found.")
    note = body.note.strip()
    if body.result in NOTE_REQUIRED and not note:
        raise _invalid(f"Add a note explaining why this item is {body.result.value}.")
    _check_file(db, project, body.evidence_file_id)
    item.result = body.result
    item.note = note
    item.evidence_file_id = body.evidence_file_id
    item.checked_by = actor.id
    item.checked_at = utcnow()
    db.flush()
    return item


def create_finding(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    review: QaReview,
    actor: User,
    body: FindingIn,
    ip: str | None,
) -> QaFinding:
    _require_in_check(review)
    _require_checker_not_submitter(review, actor)
    keys = set(
        db.scalars(select(QaChecklistItem.item_key).where(QaChecklistItem.review_id == review.id))
    )
    if body.category not in keys:
        raise _invalid("Choose a category from this review's checklist.")
    _check_assignee(db, project.organization_id, body.assigned_to)
    db.execute(select(DesignRevision.id).where(DesignRevision.id == rev.id).with_for_update())
    number = (
        db.scalar(
            select(func.max(QaFinding.finding_number)).where(QaFinding.design_revision_id == rev.id)
        )
        or 0
    ) + 1
    finding = QaFinding(
        organization_id=project.organization_id,
        created_by=actor.id,
        project_id=project.id,
        design_revision_id=rev.id,
        review_id=review.id,
        finding_number=number,
        category=body.category,
        severity=body.severity,
        description=body.description.strip(),
        location_reference=body.location.model_dump(),
        assigned_to=body.assigned_to,
        due_date=body.due_date,
    )
    db.add(finding)
    record_activity(
        db,
        project,
        actor,
        "review.finding_created",
        f"{rev.revision_code}: finding {number} ({body.severity.value}) raised",
        {"revision_id": str(rev.id), "finding_number": number},
        ip=ip,
    )
    db.flush()
    return finding


def resolve_finding(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    finding: QaFinding,
    actor: User,
    body: ResolveIn,
    ip: str | None,
) -> QaFinding:
    if finding.status != FindingStatus.OPEN:
        raise _conflict(f"Finding {finding.finding_number} is {finding.status.value}, not open.")
    _check_file(db, project, body.evidence_file_id)
    finding.status = FindingStatus.RESOLVED
    finding.resolution_note = body.note.strip()
    finding.resolution_evidence_file_id = body.evidence_file_id
    finding.resolved_by = actor.id
    finding.resolved_at = utcnow()
    record_activity(
        db,
        project,
        actor,
        "review.finding_resolved",
        f"{rev.revision_code}: finding {finding.finding_number} marked resolved",
        {"revision_id": str(rev.id), "finding_number": finding.finding_number},
        ip=ip,
    )
    db.flush()
    return finding


def close_finding(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    finding: QaFinding,
    actor: User,
    reopen: bool,
    ip: str | None,
) -> QaFinding:
    if finding.status != FindingStatus.RESOLVED:
        raise _conflict(
            f"Finding {finding.finding_number} is {finding.status.value}: only a resolved "
            "finding can be closed or reopened."
        )
    if finding.resolved_by == actor.id:
        raise _forbidden("Independent check: the person who resolved a finding can't close it.")
    if reopen:
        finding.status = FindingStatus.OPEN
        event, verb = "review.finding_reopened", "reopened"
        details: dict[str, Any] = {
            "previous_resolution_note": finding.resolution_note,
            "previous_resolved_by": str(finding.resolved_by),
        }
        finding.resolution_note = ""
        finding.resolution_evidence_file_id = None
        finding.resolved_by = None
        finding.resolved_at = None
    else:
        finding.status = FindingStatus.CLOSED
        finding.closed_by = actor.id
        finding.closed_at = utcnow()
        event, verb, details = "review.finding_closed", "closed", {}
    record_activity(
        db,
        project,
        actor,
        event,
        f"{rev.revision_code}: finding {finding.finding_number} {verb}",
        {"revision_id": str(rev.id), "finding_number": finding.finding_number, **details},
        ip=ip,
    )
    db.flush()
    return finding


def sign(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    review: QaReview,
    actor: User,
    role: Role,
    kind: SignoffType,
    decision: SignoffDecision,
    comments: str,
    confirm: bool,
    ip: str | None,
) -> ReviewSignoff:
    """Record a check or approval decision. Call with the revision locked for edit."""
    if not confirm:
        raise _invalid("Confirm the review statement to record your decision.")
    comments = comments.strip()
    if decision == SignoffDecision.REJECTED and not comments:
        raise _invalid("Say what needs to change when you reject a review.")
    if review.created_by == actor.id:
        raise _forbidden("Independent review: the person who submitted this review can't sign it.")
    signoffs = _signoffs(db, [review.id])
    if kind == SignoffType.CHECK:
        if review.status != ReviewStatus.IN_CHECK:
            raise _conflict(f"Review {review.review_number} is not waiting for the checker.")
        if decision == SignoffDecision.APPROVED:
            items = _items(db, [review.id])
            blockers = _check_blockers(review, items, _findings(db, rev))
            if blockers:
                raise _conflict(" ".join(blockers))
    else:
        if review.status != ReviewStatus.CHECKED:
            raise _conflict("The independent check has not been signed yet.")
        if any(s.reviewer_id == actor.id for s in signoffs):
            raise _forbidden(
                "Independent review: the checker of this review can't also approve it."
            )
    content = current_content(db, project, rev, actor)
    if decision == SignoffDecision.APPROVED and content != review.content_sha256:
        raise _conflict(
            "The project changed after this review was submitted (for example its jurisdiction "
            "profile or rule pack). Reject this review and resubmit with a new package."
        )
    package_number = db.scalar(
        select(DocumentPackage.package_number).where(
            DocumentPackage.id == review.document_package_id
        )
    )
    now = utcnow()
    signoff = ReviewSignoff(
        organization_id=project.organization_id,
        created_by=actor.id,
        project_id=project.id,
        design_revision_id=rev.id,
        review_id=review.id,
        review_type=kind,
        reviewer_id=actor.id,
        reviewer_name=actor.full_name,
        reviewer_role=ROLE_LABELS[role],
        decision=decision,
        comments=comments,
        statement=statement(kind, rev, package_number),
        revision_code=rev.revision_code,
        document_package_id=review.document_package_id,
        content_sha256=review.content_sha256,
        signed_at=now,
    )
    db.add(signoff)
    if decision == SignoffDecision.REJECTED:
        review.status = ReviewStatus.REJECTED
        review.closed_at = now
        rev.status = RevisionStatus.DRAFT
        summary = f"{rev.revision_code}: review {review.review_number} rejected by the {kind.value}"
    elif kind == SignoffType.CHECK:
        review.status = ReviewStatus.CHECKED
        summary = f"{rev.revision_code}: review {review.review_number} checked"
    else:
        review.status = ReviewStatus.APPROVED
        review.closed_at = now
        rev.status = RevisionStatus.APPROVED
        rev.approved_by = actor.id
        rev.approved_at = now
        summary = f"{rev.revision_code}: approved by the approving engineer (internal record)"
    record_activity(
        db,
        project,
        actor,
        f"review.{kind.value}_{decision.value}",
        summary,
        {
            "revision_id": str(rev.id),
            "review_id": str(review.id),
            "decision": decision.value,
            "content_sha256": review.content_sha256,
        },
        ip=ip,
    )
    db.flush()
    return signoff
