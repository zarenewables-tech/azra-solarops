"""Issue an approved design revision, and compare two packages (Sprint 8 part 3; ADR 0014).

Issuing re-renders the draft package that the QA review approved, unchanged, as a new
``issue`` package. Its title block carries the purpose the approving engineer chose and the
names recorded in the review sign-offs; the software never adds a seal or signature. The
revision becomes ``issued`` at once, which locks it for good (database trigger). An issue is
never a permit, interconnection, utility, DISCOM or authority approval.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.audit.describe import field_label
from azra_api.core.clock import utcnow
from azra_api.design.models import DesignRevision, RevisionStatus
from azra_api.documents import service as documents
from azra_api.documents.models import (
    DocumentPackage,
    GeneratedDocument,
    PackageKind,
    PackageStatus,
)
from azra_api.documents.schemas import (
    ChangeOut,
    CompareOut,
    IssueStateOut,
    PackageRef,
    PackageSummary,
)
from azra_api.identity.models import User
from azra_api.portal.models import ClientReview, ClientReviewStatus
from azra_api.projects.models import Project
from azra_api.projects.service import record_activity
from azra_api.reviews import service as reviews
from azra_api.reviews.models import (
    QaReview,
    ReviewSignoff,
    ReviewStatus,
    SignoffDecision,
    SignoffType,
)
from document_engine import DOCUMENT_ENGINE_VERSION
from document_engine.model import ISSUE_PURPOSES
from document_engine.package import TEMPLATE_VERSION, IssueInfo, PackageInput, package_notices

MAX_CHANGES = 500


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def statement(rev: DesignRevision, purpose: str, package_number: int | None) -> str:
    what = f"for the purpose {purpose} - {ISSUE_PURPOSES[purpose]}"
    package = f"draft package {package_number}" if package_number else "the approved package"
    return (
        f"I issue revision {rev.revision_code} {what}, exactly as shown in {package} that passed "
        "the internal check and approval. The issued documents carry the names recorded in the "
        "review sign-offs; the software adds no seal or signature. This issue is not a permit, "
        "interconnection, utility, DISCOM or authority approval."
    )


# ---- Reading -------------------------------------------------------------------------------


def _approved_review(db: Session, rev: DesignRevision) -> QaReview | None:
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


def _signoff(db: Session, review: QaReview, kind: SignoffType) -> ReviewSignoff | None:
    return db.scalar(
        select(ReviewSignoff).where(
            ReviewSignoff.review_id == review.id,
            ReviewSignoff.review_type == kind,
            ReviewSignoff.decision == SignoffDecision.APPROVED,
        )
    )


def issue_packages(db: Session, rev: DesignRevision) -> list[DocumentPackage]:
    return list(
        db.scalars(
            select(DocumentPackage)
            .where(
                DocumentPackage.design_revision_id == rev.id,
                DocumentPackage.organization_id == rev.organization_id,
                DocumentPackage.package_kind == PackageKind.ISSUE,
            )
            .order_by(DocumentPackage.package_number.desc())
        )
    )


def _client_blockers(db: Session, rev: DesignRevision) -> list[str]:
    shared = list(
        db.scalars(
            select(ClientReview)
            .where(
                ClientReview.design_revision_id == rev.id,
                ClientReview.organization_id == rev.organization_id,
            )
            .order_by(ClientReview.review_number.desc())
        )
    )
    if any(r.status == ClientReviewStatus.OPEN for r in shared):
        return ["The client is still reviewing this revision. Wait for their decision."]
    decided = [
        r
        for r in shared
        if r.status in (ClientReviewStatus.ACCEPTED, ClientReviewStatus.CHANGES_REQUESTED)
    ]
    if decided and decided[0].status == ClientReviewStatus.CHANGES_REQUESTED:
        return [
            "The client requested changes to this revision. Start a new revision for the "
            "changes instead of issuing this one."
        ]
    return []


class _Basis:
    """The approved review, its sign-offs and package, and anything that stops an issue."""

    def __init__(self, db: Session, project: Project, rev: DesignRevision, actor: User) -> None:
        self.review = _approved_review(db, rev)
        self.check = _signoff(db, self.review, SignoffType.CHECK) if self.review else None
        self.approval = _signoff(db, self.review, SignoffType.APPROVAL) if self.review else None
        self.package = (
            db.get(DocumentPackage, self.review.document_package_id) if self.review else None
        )
        self.existing = issue_packages(db, rev)
        self.blockers: list[str] = []
        self.warnings: list[str] = []
        live = [p for p in self.existing if p.status != PackageStatus.FAILED]
        self.retry = rev.status == RevisionStatus.ISSUED and bool(self.existing) and not live
        if rev.status == RevisionStatus.ISSUED:
            if not self.retry:
                self.blockers.append(f"Revision {rev.revision_code} is already issued.")
            return
        if rev.status != RevisionStatus.APPROVED:
            self.blockers.append(
                f"Only an approved revision can be issued. Revision {rev.revision_code} is "
                f"{rev.status.value.replace('_', ' ')}."
            )
            return
        if (
            self.review is None
            or self.check is None
            or self.approval is None
            or self.package is None
            or self.package.status != PackageStatus.READY
        ):
            self.blockers.append("No complete approval record was found for this revision.")
            return
        if reviews.current_content(db, project, rev, actor) != self.review.content_sha256:
            self.blockers.append(
                "The project changed after approval (for example its jurisdiction profile or "
                "rule pack), so the approved package no longer shows it. Start a new revision."
            )
        self.blockers.extend(_client_blockers(db, rev))
        self.warnings = list(self.package.notices)


def issue_state(db: Session, project: Project, rev: DesignRevision, actor: User) -> IssueStateOut:
    basis = _Basis(db, project, rev, actor)
    people = documents._people(
        db, {p.created_by for p in basis.existing} | {p.issued_by for p in basis.existing}
    )
    summaries: list[PackageSummary] = [
        documents.package_summary(db, p, people) for p in basis.existing
    ]
    return IssueStateOut(
        revision_id=rev.id,
        revision_code=rev.revision_code,
        revision_status=rev.status,
        issued_at=rev.issued_at,
        purposes=ISSUE_PURPOSES,
        approved_package_number=basis.package.package_number if basis.package else None,
        approved_by=basis.approval.reviewer_name if basis.approval else None,
        checked_by=basis.check.reviewer_name if basis.check else None,
        statements={
            code: statement(rev, code, basis.package.package_number if basis.package else None)
            for code in ISSUE_PURPOSES
        },
        blockers=basis.blockers,
        warnings=basis.warnings,
        issue_packages=summaries,
        can_retry=basis.retry,
    )


# ---- Issuing -------------------------------------------------------------------------------


def issue(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    purpose: str,
    note: str,
    confirm: bool,
    git_commit: str,
    package_id: uuid.UUID,
    job_id: uuid.UUID,
    ip: str | None,
) -> DocumentPackage:
    """Create the issue package (status generating) and mark the revision issued. Call with the
    revision locked for edit; the caller adds the job row first and dispatches it after the
    commit. A retry after a failed render keeps the original purpose and leaves the revision
    as it is."""
    if not confirm:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Confirm the issue statement to issue."
        )
    basis = _Basis(db, project, rev, actor)
    if basis.blockers:
        raise _conflict(basis.blockers[0])
    review, check, approval, source = basis.review, basis.check, basis.approval, basis.package
    if review is None or check is None or approval is None or source is None:
        raise _conflict("No complete approval record was found for this revision.")
    if basis.retry and basis.existing[0].issue_purpose != purpose:
        raise _conflict(
            "This revision was already issued for another purpose; a retry keeps that purpose."
        )
    if review.created_by == actor.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Independent review: the person who submitted the revision for review can't issue it.",
        )
    number = (
        db.scalar(
            select(func.max(DocumentPackage.package_number)).where(
                DocumentPackage.project_id == project.id
            )
        )
        or 0
    ) + 1
    now = utcnow()
    src = PackageInput.model_validate(source.input_snapshot)
    inp = src.model_copy(
        update={
            "package_number": number,
            "generated_by": actor.full_name,
            "issue_date": now.date(),
            "revision_status": RevisionStatus.ISSUED.value,
            "issue": IssueInfo(
                purpose_code=purpose,
                prepared_by=src.generated_by,
                checked_by=check.reviewer_name,
                approved_by=approval.reviewer_name,
                approved_on=approval.signed_at.date(),
                issued_by=actor.full_name,
                source_package_number=source.package_number,
                note=note.strip(),
            ),
        }
    )
    snapshot = PackageInput.model_validate(inp.model_dump(mode="json")).model_dump(mode="json")
    package = DocumentPackage(
        id=package_id,
        organization_id=project.organization_id,
        created_by=actor.id,
        project_id=project.id,
        design_revision_id=rev.id,
        package_number=number,
        revision_code=rev.revision_code,
        status=PackageStatus.GENERATING,
        document_engine_version=DOCUMENT_ENGINE_VERSION,
        template_version=TEMPLATE_VERSION,
        git_commit=git_commit,
        input_snapshot=snapshot,
        input_sha256=documents.snapshot_sha256(snapshot),
        notices=package_notices(inp),
        job_id=job_id,
        package_kind=PackageKind.ISSUE,
        source_package_id=source.id,
        approval_signoff_id=approval.id,
        issue_purpose=purpose,
        issued_by=actor.id,
    )
    db.add(package)
    if not basis.retry:
        rev.status = RevisionStatus.ISSUED
        rev.issued_at = now
    record_activity(
        db,
        project,
        actor,
        "documents.package_issued",
        f"{rev.revision_code}: issued as package {number} ({ISSUE_PURPOSES[purpose].lower()})"
        + (" - retry after a failed render" if basis.retry else ""),
        {
            "revision_id": str(rev.id),
            "package_id": str(package.id),
            "source_package_id": str(source.id),
            "purpose": ISSUE_PURPOSES[purpose],
        },
        ip=ip,
    )
    db.flush()
    return package


# ---- Compare -------------------------------------------------------------------------------

_PROJECT_FIELDS = (
    ("organization_name", "organisation"),
    ("client_name", "client"),
    ("project_number", "project number"),
    ("project_name", "project name"),
    ("site_address", "site address"),
    ("location", "coordinates"),
    ("country_code", "country"),
    ("unit_system", "unit system"),
    ("currency", "currency"),
    ("revision_code", "design revision"),
    ("jurisdiction_label", "jurisdiction"),
    ("jurisdiction_verified", "jurisdiction verified"),
    ("rule_pack", "rule pack"),
    ("logo_sha256", "organisation logo"),
)
_RUN_SKIP = {"run_id", "created_at", "created_by", "git_commit", "results", "inputs", "module_key"}


def _text(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _flat(data: Any) -> dict[str, str]:
    rows: list[tuple[str, str]] = []
    documents._flatten("", data, rows)
    return dict(rows)


def _label(path: str) -> str:
    return ".".join(field_label(part) for part in path.split("."))


class _Diff:
    def __init__(self) -> None:
        self.changes: list[ChangeOut] = []

    def add(self, section: str, item: str, field: str, before: Any, after: Any) -> None:
        self.changes.append(
            ChangeOut(
                section=section,
                item=item,
                field=field,
                before=None if before is None else _text(before),
                after=None if after is None else _text(after),
            )
        )

    def items(
        self,
        section: str,
        base: dict[str, dict[str, Any]],
        other: dict[str, dict[str, Any]],
        skip: frozenset[str] = frozenset(),
    ) -> None:
        for key in sorted(set(base) | set(other)):
            a, b = base.get(key), other.get(key)
            if a is None:
                self.add(section, key, "", None, "added")
            elif b is None:
                self.add(section, key, "", "removed", None)
            else:
                fa = _flat({k: v for k, v in a.items() if k not in skip})
                fb = _flat({k: v for k, v in b.items() if k not in skip})
                for path in sorted(set(fa) | set(fb)):
                    if fa.get(path) != fb.get(path):
                        self.add(section, key, _label(path), fa.get(path), fb.get(path))


def _keyed(rows: list[dict[str, Any]], key: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        name = str(key(row)) or "(untitled)"
        n, unique = 2, name
        while unique in out:
            unique, n = f"{name} ({n})", n + 1
        out[unique] = row
    return out


def _equipment_rows(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = []
    for e in snapshot.get("equipment", []):
        row = {k: v for k, v in e.items() if k != "ratings"}
        row.update({str(name): value for name, value in e.get("ratings", [])})
        rows.append(row)
    return _keyed(rows, lambda e: e.get("tag") or f"{e.get('manufacturer')} {e.get('model')}")


def _run_rows(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = []
    for r in snapshot.get("runs", []):
        row = {k: v for k, v in r.items() if k not in _RUN_SKIP}
        for res in r.get("results", []):
            name = " ".join(x for x in (res.get("key"), res.get("scope")) if x)
            unit = f" {res['unit']}" if res.get("unit") else ""
            value = res.get("value")
            row[f"result {name}"] = f"{'-' if value is None else value}{unit}" + (
                f" ({res['status']})" if res.get("status") else ""
            )
        for path, value in r.get("inputs", []):
            row[f"input {path}"] = value
        rows.append(row)
    return _keyed(rows, lambda r: r.get("module_title"))


def compare(db: Session, base: DocumentPackage, other: DocumentPackage) -> CompareOut:
    a, b = base.input_snapshot, other.input_snapshot
    diff = _Diff()
    for key, name in _PROJECT_FIELDS:
        if a.get(key) != b.get(key):
            if key == "logo_sha256":
                diff.add("Project", "Title block", name, "previous logo", "changed")
            else:
                diff.add("Project", "Project", name, a.get(key), b.get(key))
    diff.items("Equipment", _equipment_rows(a), _equipment_rows(b))
    diff.items(
        "Strings",
        _keyed(a.get("strings", []), lambda s: f"{s.get('inverter')} MPPT {s.get('mppt_number')}"),
        _keyed(b.get("strings", []), lambda s: f"{s.get('inverter')} MPPT {s.get('mppt_number')}"),
    )
    diff.items(
        "Cables",
        _keyed(a.get("cables", []), lambda c: c.get("tag")),
        _keyed(b.get("cables", []), lambda c: c.get("tag")),
    )
    diff.items("Calculations", _run_rows(a), _run_rows(b))
    ia, ib = a.get("issue") or {}, b.get("issue") or {}
    if ia or ib:
        for key in sorted(set(ia) | set(ib)):
            if ia.get(key) != ib.get(key):
                diff.add("Issue", "Issue", field_label(key), ia.get(key), ib.get(key))

    def titles(package: DocumentPackage) -> list[str]:
        return [
            f"{d.document_number} {d.title}"
            for d in db.scalars(
                select(GeneratedDocument)
                .where(GeneratedDocument.package_id == package.id)
                .order_by(GeneratedDocument.sort_order)
            )
        ]

    da, dbb = titles(base), titles(other)
    na, nb = list(base.notices), list(other.notices)
    return CompareOut(
        base=_ref(base),
        other=_ref(other),
        same_content=documents.content_sha256(a) == documents.content_sha256(b),
        changes=diff.changes[:MAX_CHANGES],
        truncated=len(diff.changes) > MAX_CHANGES,
        documents_added=[d for d in dbb if d not in da],
        documents_removed=[d for d in da if d not in dbb],
        notices_added=[n for n in nb if n not in na],
        notices_removed=[n for n in na if n not in nb],
    )


def _ref(p: DocumentPackage) -> PackageRef:
    return PackageRef(
        id=p.id,
        package_number=p.package_number,
        revision_code=p.revision_code,
        package_kind=p.package_kind,
        issue_purpose_label=ISSUE_PURPOSES.get(p.issue_purpose or ""),
        created_at=p.created_at,
    )


def get_project_package_or_404(
    db: Session, project: Project, package_id: uuid.UUID
) -> DocumentPackage:
    package = db.scalar(
        select(DocumentPackage).where(
            DocumentPackage.id == package_id,
            DocumentPackage.project_id == project.id,
            DocumentPackage.organization_id == project.organization_id,
        )
    )
    if package is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document package not found.")
    return package
