"""Client reviews, comments and client decisions (blueprint 6, 7 step 12, APP-25; ADR 0013).

Tenant and client isolation: every query filters by the organisation, and every portal query
also by the caller's own client company (``organization_memberships.client_id``). A client user
sees only projects of their own client, and only packages that were shared with that client and
not withdrawn. Internal-only comments are never returned to the portal.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.clients.models import Client
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.core.email import Mailer, OutgoingEmail
from azra_api.design.models import DesignRevision, RevisionStatus
from azra_api.documents.models import (
    DocumentPackage,
    GeneratedDocument,
    PackageKind,
    PackageStatus,
)
from azra_api.files.models import StoredFile
from azra_api.identity.models import (
    MembershipStatus,
    OrganizationMembership,
    User,
    UserStatus,
)
from azra_api.identity.roles import CLIENT_ROLES
from azra_api.portal.models import (
    AuthorSide,
    ClientDecision,
    ClientReview,
    ClientReviewStatus,
    Comment,
    CommentStatus,
    CommentVisibility,
)
from azra_api.portal.schemas import (
    ClientRef,
    ClientReviewOut,
    CommentIn,
    CommentOut,
    DecisionIn,
    InternalCommentIn,
    IssuedPackageOut,
    PortalProjectOut,
    PortalProjectSummary,
    ProjectClientReviewsOut,
    RevisionRef,
    SharedDocumentOut,
)
from azra_api.projects.models import Project
from azra_api.projects.service import people_by_id, record_activity
from azra_api.reviews.models import QaReview, ReviewStatus
from document_engine.model import ISSUE_PURPOSES

# Shown wherever a shared package or a client decision appears (CLAUDE.md rule 11).
NOTICE = (
    "Shared for client review. These documents are not issued for construction or submission. "
    "A client decision records the client's review only: it is not a permit, utility, DISCOM or "
    "authority approval, and it does not replace engineering sign-off."
)

DECISION_STATEMENTS: dict[ClientDecision, str] = {
    ClientDecision.ACCEPTED: (
        "I have reviewed these documents for {company} and accept them on behalf of the client. "
        "I understand this records the client's review only. It is not a permit, utility, "
        "DISCOM or authority approval, and it does not replace engineering sign-off."
    ),
    ClientDecision.CHANGES_REQUESTED: (
        "I request a revision of these documents on behalf of {company}. My comments describe "
        "the changes needed."
    ),
}


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def decision_statement(decision: ClientDecision, company: str) -> str:
    return DECISION_STATEMENTS[decision].format(company=company)


# ---- Lookups -------------------------------------------------------------------------------


def _client_of(db: Session, project: Project) -> Client | None:
    if project.client_id is None:
        return None
    return db.scalar(
        select(Client).where(
            Client.id == project.client_id, Client.organization_id == project.organization_id
        )
    )


def _reviews(db: Session, project: Project, *, client_view: bool) -> list[ClientReview]:
    stmt = select(ClientReview).where(
        ClientReview.project_id == project.id,
        ClientReview.organization_id == project.organization_id,
    )
    if client_view:
        # Only shares made to the project's current client, and never withdrawn ones.
        stmt = stmt.where(
            ClientReview.client_id == project.client_id,
            ClientReview.status != ClientReviewStatus.WITHDRAWN,
        )
    return list(db.scalars(stmt.order_by(ClientReview.review_number.desc())))


def get_client_review_or_404(
    db: Session, project: Project, review_id: uuid.UUID, *, client_view: bool = False
) -> ClientReview:
    for review in _reviews(db, project, client_view=client_view):
        if review.id == review_id:
            return review
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Client review not found.")


def _approved_qa_review(db: Session, rev: DesignRevision) -> QaReview | None:
    return db.scalar(
        select(QaReview)
        .where(
            QaReview.design_revision_id == rev.id,
            QaReview.organization_id == rev.organization_id,
            QaReview.status == ReviewStatus.APPROVED,
        )
        .order_by(QaReview.review_number.desc())
        .limit(1)
    )


def _client_user_count(db: Session, project: Project) -> int:
    if project.client_id is None:
        return 0
    return int(
        db.scalar(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == project.organization_id,
                OrganizationMembership.client_id == project.client_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
        )
        or 0
    )


def _documents(db: Session, package_ids: list[uuid.UUID]) -> list[GeneratedDocument]:
    if not package_ids:
        return []
    return list(
        db.scalars(
            select(GeneratedDocument)
            .where(GeneratedDocument.package_id.in_(package_ids))
            .order_by(GeneratedDocument.sort_order)
        )
    )


def _comments(db: Session, review_ids: list[uuid.UUID], *, client_view: bool) -> list[Comment]:
    if not review_ids:
        return []
    stmt = select(Comment).where(Comment.client_review_id.in_(review_ids))
    if client_view:
        stmt = stmt.where(Comment.visibility == CommentVisibility.CLIENT)
    return list(db.scalars(stmt.order_by(Comment.created_at)))


# ---- Output --------------------------------------------------------------------------------


def _doc_out(d: GeneratedDocument) -> SharedDocumentOut:
    return SharedDocumentOut(
        id=d.id,
        document_type=d.document_type,
        title=d.title,
        document_number=d.document_number,
        revision_code=d.revision_code,
        file_id=d.file_id,
        csv_file_id=d.csv_file_id,
        dxf_file_id=d.dxf_file_id,
        svg_file_id=d.svg_file_id,
        sha256=d.sha256,
    )


def _issued_packages(db: Session, reviews: list[ClientReview]) -> list[DocumentPackage]:
    """Issued packages of revisions the client reviewed (shares not withdrawn). The client sees
    the final documents of what they were shown, and nothing else (ADR 0014)."""
    revision_ids = {r.design_revision_id for r in reviews}
    if not revision_ids:
        return []
    return list(
        db.scalars(
            select(DocumentPackage)
            .where(
                DocumentPackage.design_revision_id.in_(revision_ids),
                DocumentPackage.organization_id == reviews[0].organization_id,
                DocumentPackage.package_kind == PackageKind.ISSUE,
                DocumentPackage.status == PackageStatus.READY,
            )
            .order_by(DocumentPackage.package_number.desc())
        )
    )


def _issued_out(db: Session, reviews: list[ClientReview]) -> list[IssuedPackageOut]:
    packages = _issued_packages(db, reviews)
    docs = _documents(db, [p.id for p in packages])
    return [
        IssuedPackageOut(
            id=p.id,
            package_number=p.package_number,
            revision_code=p.revision_code,
            purpose=ISSUE_PURPOSES.get(p.issue_purpose or "", ""),
            issued_at=p.created_at,  # when the approving engineer issued it
            documents=[_doc_out(d) for d in docs if d.package_id == p.id],
        )
        for p in packages
    ]


def _reviews_out(
    db: Session, project: Project, reviews: list[ClientReview], *, client_view: bool
) -> list[ClientReviewOut]:
    review_ids = [r.id for r in reviews]
    docs = _documents(db, [r.document_package_id for r in reviews])
    comments = _comments(db, review_ids, client_view=client_view)
    revisions = {
        r.id: r
        for r in db.scalars(
            select(DesignRevision).where(
                DesignRevision.id.in_({r.design_revision_id for r in reviews}),
                DesignRevision.organization_id == project.organization_id,
            )
        )
    }
    people = people_by_id(
        db,
        {r.created_by for r in reviews}
        | {r.withdrawn_by for r in reviews}
        | {c.created_by for c in comments}
        | {c.resolved_by for c in comments},
    )
    out: list[ClientReviewOut] = []
    for r in reviews:
        own_comments = [c for c in comments if c.client_review_id == r.id]
        out.append(
            ClientReviewOut(
                id=r.id,
                review_number=r.review_number,
                design_revision_id=r.design_revision_id,
                revision_code=r.revision_code,
                revision_status=revisions[r.design_revision_id].status,
                package_id=r.document_package_id,
                package_number=r.package_number,
                message=r.message,
                status=r.status,
                shared_by=people.get(r.created_by) if r.created_by else None,
                shared_at=r.created_at,
                decided_by_name=r.decided_by_name,
                decided_at=r.decided_at,
                decision_comment=r.decision_comment,
                decision_statement=r.decision_statement,
                withdrawn_by=people.get(r.withdrawn_by) if r.withdrawn_by else None,
                withdrawn_at=r.withdrawn_at,
                withdraw_reason=r.withdraw_reason,
                documents=[_doc_out(d) for d in docs if d.package_id == r.document_package_id],
                comments=[_comment_out(c, people) for c in own_comments],
                open_comment_count=sum(1 for c in own_comments if c.status == CommentStatus.OPEN),
            )
        )
    return out


def _comment_out(c: Comment, people: dict[uuid.UUID, Any]) -> CommentOut:
    return CommentOut(
        id=c.id,
        client_review_id=c.client_review_id,
        document_id=c.document_id,
        reply_to_id=c.reply_to_id,
        author=people.get(c.created_by) if c.created_by else None,
        author_side=c.author_side,
        text=c.comment_text,
        location=str(c.anchor_json.get("location", "")),
        visibility=c.visibility,
        status=c.status,
        resolved_by=people.get(c.resolved_by) if c.resolved_by else None,
        resolved_at=c.resolved_at,
        created_at=c.created_at,
    )


def _shareable_revisions(
    db: Session, project: Project, reviews: list[ClientReview]
) -> list[DesignRevision]:
    """Approved revisions not yet shared with the project's client (withdrawn shares aside)."""
    shared = {
        r.design_revision_id
        for r in reviews
        if r.client_id == project.client_id and r.status != ClientReviewStatus.WITHDRAWN
    }
    revisions = db.scalars(
        select(DesignRevision)
        .where(
            DesignRevision.project_id == project.id,
            DesignRevision.organization_id == project.organization_id,
            DesignRevision.status == RevisionStatus.APPROVED,
        )
        .order_by(DesignRevision.revision_number.desc())
    )
    return [r for r in revisions if r.id not in shared]


def _share_blockers(
    project: Project, reviews: list[ClientReview], shareable: list[DesignRevision]
) -> list[str]:
    blockers: list[str] = []
    if project.client_id is None:
        blockers.append("Link the project to a client before sharing documents.")
    if any(r.status == ClientReviewStatus.OPEN for r in reviews):
        blockers.append("A package is already waiting for the client's decision.")
    elif not shareable:
        blockers.append(
            "No revision is ready to share. Only a design revision approved in internal review, "
            "and not already shared with this client, can be shared."
        )
    return blockers


def project_reviews(db: Session, project: Project) -> ProjectClientReviewsOut:
    client = _client_of(db, project)
    reviews = _reviews(db, project, client_view=False)
    shareable = _shareable_revisions(db, project, reviews)
    return ProjectClientReviewsOut(
        client=ClientRef(id=client.id, company_name=client.company_name) if client else None,
        client_user_count=_client_user_count(db, project),
        share_blockers=_share_blockers(project, reviews, shareable),
        shareable_revisions=[
            RevisionRef(id=r.id, revision_code=r.revision_code) for r in shareable
        ],
        reviews=_reviews_out(db, project, reviews, client_view=False),
        notice=NOTICE,
    )


# ---- Organisation actions ------------------------------------------------------------------


def _notify_client_users(
    db: Session,
    mailer: Mailer,
    settings: Settings,
    project: Project,
    org_name: str,
    subject: str,
    body: str,
) -> None:
    emails = db.scalars(
        select(User.email_normalized)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == project.organization_id,
            OrganizationMembership.client_id == project.client_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            OrganizationMembership.role.in_(CLIENT_ROLES),
            User.status == UserStatus.ACTIVE,
        )
    ).all()
    link = f"{settings.web_base_url.rstrip('/')}/portal"
    for email in emails:
        mailer.send(
            OutgoingEmail(
                to=email,
                subject=subject,
                text=f"{body}\n\nOpen the client portal of {org_name}:\n\n{link}\n",
            )
        )


def share(
    db: Session,
    mailer: Mailer,
    settings: Settings,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    org_name: str,
    message: str,
    ip: str,
) -> ClientReview:
    client = _client_of(db, project)
    if client is None:
        raise _conflict("Link the project to a client before sharing documents.")
    if rev.status != RevisionStatus.APPROVED:
        raise _conflict(
            f"Revision {rev.revision_code} is {rev.status.value.replace('_', ' ')}. Only a "
            "revision approved in internal review can be shared with the client."
        )
    qa = _approved_qa_review(db, rev)
    if qa is None:  # pragma: no cover - an approved revision always has its approved review
        raise _conflict("No approved internal review was found for this revision.")
    package = db.scalar(
        select(DocumentPackage).where(
            DocumentPackage.id == qa.document_package_id,
            DocumentPackage.organization_id == project.organization_id,
            DocumentPackage.status == PackageStatus.READY,
        )
    )
    if package is None:  # pragma: no cover - reviews are only submitted on ready packages
        raise _conflict("The approved package is not available.")
    # Serialise shares of one project (also the first one, when no review row exists to lock).
    db.scalar(select(Project.id).where(Project.id == project.id).with_for_update())
    existing = db.scalars(
        select(ClientReview)
        .where(
            ClientReview.project_id == project.id,
            ClientReview.organization_id == project.organization_id,
        )
        .with_for_update()
    ).all()
    if any(r.status == ClientReviewStatus.OPEN for r in existing):
        raise _conflict("A package is already waiting for the client's decision.")
    if any(
        r.document_package_id == package.id
        and r.client_id == client.id
        and r.status != ClientReviewStatus.WITHDRAWN
        for r in existing
    ):
        raise _conflict(
            f"Package {package.package_number} was already shared with this client. Start a new "
            "revision to share changed documents."
        )
    review = ClientReview(
        organization_id=project.organization_id,
        created_by=actor.id,
        project_id=project.id,
        client_id=client.id,
        design_revision_id=rev.id,
        document_package_id=package.id,
        qa_review_id=qa.id,
        review_number=max((r.review_number for r in existing), default=0) + 1,
        revision_code=rev.revision_code,
        package_number=package.package_number,
        message=message.strip(),
        status=ClientReviewStatus.OPEN,
    )
    db.add(review)
    db.flush()
    record_activity(
        db,
        project,
        actor,
        "client_review.shared",
        f"Package {package.package_number} of revision {rev.revision_code} shared with "
        f"{client.company_name} for review",
        {"client_review_id": str(review.id), "package_id": str(package.id)},
        ip=ip,
    )
    db.commit()
    _notify_client_users(
        db,
        mailer,
        settings,
        project,
        org_name,
        f"Documents ready for your review: {project.project_number}",
        f"{org_name} shared revision {rev.revision_code} of {project.name} "
        f"({project.project_number}) for your review.",
    )
    return review


def withdraw(
    db: Session, *, project: Project, review: ClientReview, actor: User, reason: str, ip: str
) -> None:
    if review.status != ClientReviewStatus.OPEN:
        raise _conflict("Only a review waiting for the client's decision can be withdrawn.")
    review.status = ClientReviewStatus.WITHDRAWN
    review.withdrawn_by = actor.id
    review.withdrawn_at = utcnow()
    review.withdraw_reason = reason.strip()
    record_activity(
        db,
        project,
        actor,
        "client_review.withdrawn",
        f"Client review {review.review_number} withdrawn",
        {"client_review_id": str(review.id)},
        ip=ip,
    )


def _check_comment_refs(
    db: Session, review: ClientReview, body: CommentIn, *, client_view: bool
) -> None:
    if body.document_id is not None and not any(
        d.id == body.document_id for d in _documents(db, [review.document_package_id])
    ):
        raise _invalid("The document is not part of this shared package.")
    if body.reply_to_id is not None:
        parent = db.scalar(
            select(Comment).where(
                Comment.id == body.reply_to_id, Comment.client_review_id == review.id
            )
        )
        if parent is None or (client_view and parent.visibility != CommentVisibility.CLIENT):
            raise _invalid("The comment you are replying to was not found in this review.")


def add_comment(
    db: Session,
    *,
    project: Project,
    review: ClientReview,
    actor: User,
    body: CommentIn,
    side: AuthorSide,
    ip: str,
) -> Comment:
    client_view = side == AuthorSide.CLIENT
    if review.status == ClientReviewStatus.WITHDRAWN:
        raise _conflict("This review was withdrawn.")
    if client_view and review.status != ClientReviewStatus.OPEN:
        raise _conflict("This review is closed. Comments are accepted while a decision is open.")
    _check_comment_refs(db, review, body, client_view=client_view)
    visibility = (
        body.visibility if isinstance(body, InternalCommentIn) else CommentVisibility.CLIENT
    )
    comment = Comment(
        organization_id=project.organization_id,
        created_by=actor.id,
        project_id=project.id,
        design_revision_id=review.design_revision_id,
        client_review_id=review.id,
        document_id=body.document_id,
        reply_to_id=body.reply_to_id,
        author_side=side,
        comment_text=body.text.strip(),
        anchor_json={"location": body.location.strip()} if body.location.strip() else {},
        visibility=visibility,
        status=CommentStatus.OPEN,
    )
    db.add(comment)
    db.flush()
    record_activity(
        db,
        project,
        actor,
        "comment.added",
        f"{'Client' if client_view else 'Team'} comment on client review {review.review_number}",
        {"comment_id": str(comment.id), "visibility": visibility.value},
        ip=ip,
    )
    return comment


def set_comment_status(
    db: Session,
    *,
    project: Project,
    review: ClientReview,
    comment_id: uuid.UUID,
    actor: User,
    resolved: bool,
    ip: str,
) -> None:
    comment = db.scalar(
        select(Comment).where(
            Comment.id == comment_id,
            Comment.client_review_id == review.id,
            Comment.organization_id == project.organization_id,
        )
    )
    if comment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found.")
    target = CommentStatus.RESOLVED if resolved else CommentStatus.OPEN
    if comment.status == target:
        raise _conflict(f"The comment is already {target.value}.")
    comment.status = target
    comment.resolved_by = actor.id if resolved else None
    comment.resolved_at = utcnow() if resolved else None
    record_activity(
        db,
        project,
        actor,
        f"comment.{'resolved' if resolved else 'reopened'}",
        f"Comment on client review {review.review_number} {target.value}",
        {"comment_id": str(comment.id)},
        ip=ip,
    )


# ---- Portal (client users) -----------------------------------------------------------------


def require_client_id(membership: OrganizationMembership) -> uuid.UUID:
    if membership.client_id is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Your account is not linked to a client company."
        )
    return membership.client_id


def portal_project_or_404(
    db: Session, org_id: uuid.UUID, client_id: uuid.UUID, project_id: uuid.UUID
) -> Project:
    """A project of the caller's client that has at least one visible shared package."""
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.organization_id == org_id,
            Project.client_id == client_id,
        )
    )
    if project is None or not _reviews(db, project, client_view=True):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return project


def _location(project: Project) -> str:
    parts = [project.city_county, project.state_region]
    return ", ".join(p for p in parts if p)


def _summary(project: Project, reviews: list[ClientReview]) -> PortalProjectSummary:
    return PortalProjectSummary(
        id=project.id,
        project_number=project.project_number,
        name=project.name,
        country_code=project.country_code,
        location=_location(project),
        status=project.status,
        awaiting_decision=any(r.status == ClientReviewStatus.OPEN for r in reviews),
        latest_shared_at=max(r.created_at for r in reviews),
    )


def portal_projects(
    db: Session, org_id: uuid.UUID, client_id: uuid.UUID
) -> list[PortalProjectSummary]:
    projects = db.scalars(
        select(Project)
        .where(Project.organization_id == org_id, Project.client_id == client_id)
        .order_by(Project.created_at.desc())
    ).all()
    out: list[PortalProjectSummary] = []
    for project in projects:
        reviews = _reviews(db, project, client_view=True)
        if reviews:
            out.append(_summary(project, reviews))
    return out


def portal_project(db: Session, project: Project) -> PortalProjectOut:
    client = _client_of(db, project)
    if client is None:  # pragma: no cover - portal_project_or_404 matched the client
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    reviews = _reviews(db, project, client_view=True)
    return PortalProjectOut(
        **_summary(project, reviews).model_dump(),
        client=ClientRef(id=client.id, company_name=client.company_name),
        reviews=_reviews_out(db, project, reviews, client_view=True),
        issued_packages=_issued_out(db, reviews),
        decision_statements={
            d.value: decision_statement(d, client.company_name) for d in ClientDecision
        },
        notice=NOTICE,
    )


def portal_file_or_404(db: Session, project: Project, file_id: uuid.UUID) -> StoredFile:
    """Only files of documents in a package shared with this client and not withdrawn, or of
    the issued package of a revision they reviewed."""
    reviews = _reviews(db, project, client_view=True)
    allowed: set[uuid.UUID] = set()
    package_ids = [r.document_package_id for r in reviews]
    package_ids += [p.id for p in _issued_packages(db, reviews)]
    for d in _documents(db, package_ids):
        allowed |= {f for f in (d.file_id, d.csv_file_id, d.dxf_file_id, d.svg_file_id) if f}
    stored = (
        db.scalar(
            select(StoredFile).where(
                StoredFile.id == file_id,
                StoredFile.project_id == project.id,
                StoredFile.organization_id == project.organization_id,
            )
        )
        if file_id in allowed
        else None
    )
    if stored is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    return stored


def decide(
    db: Session,
    mailer: Mailer,
    settings: Settings,
    *,
    project: Project,
    review: ClientReview,
    actor: User,
    body: DecisionIn,
    ip: str,
) -> None:
    if review.status != ClientReviewStatus.OPEN:
        raise _conflict("This review already has a decision or was withdrawn.")
    if not body.confirm_statement:
        raise _invalid("Confirm the statement to record your decision.")
    comment = body.comment.strip()
    if body.decision == ClientDecision.CHANGES_REQUESTED and len(comment) < 3:
        raise _invalid("Describe the changes you need.")
    client = _client_of(db, project)
    if client is None:  # pragma: no cover - portal_project_or_404 matched the client
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    review.status = (
        ClientReviewStatus.ACCEPTED
        if body.decision == ClientDecision.ACCEPTED
        else ClientReviewStatus.CHANGES_REQUESTED
    )
    review.decided_by = actor.id
    review.decided_by_name = actor.full_name
    review.decided_at = utcnow()
    review.decision_comment = comment or None
    review.decision_statement = decision_statement(body.decision, client.company_name)
    label = "accepted" if body.decision == ClientDecision.ACCEPTED else "requested changes to"
    record_activity(
        db,
        project,
        actor,
        f"client_review.{review.status.value}",
        f"{client.company_name} {label} package {review.package_number} "
        f"(revision {review.revision_code})",
        {"client_review_id": str(review.id)},
        ip=ip,
    )
    db.commit()
    sharer = db.get(User, review.created_by) if review.created_by else None
    if sharer is not None and sharer.status == UserStatus.ACTIVE:
        mailer.send(
            OutgoingEmail(
                to=sharer.email_normalized,
                subject=f"Client decision on {project.project_number}",
                text=(
                    f"{client.company_name} {label} package {review.package_number} of "
                    f"{project.name} (revision {review.revision_code}).\n\n"
                    "This is the client's review record. It is not a permit, utility, DISCOM or "
                    "authority approval.\n\n"
                    f"{settings.web_base_url.rstrip('/')}/projects/{project.id}\n"
                ),
            )
        )
