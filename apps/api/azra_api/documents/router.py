"""Document package endpoints under a design revision (blueprint 19, APP-22)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from redis import Redis
from rq import Queue, Retry
from sqlalchemy.orm import Session, sessionmaker

from azra_api.core.http import client_ip
from azra_api.design import service as design
from azra_api.design.models import RevisionStatus
from azra_api.documents import issue as issuing
from azra_api.documents import jobs, service
from azra_api.documents.models import BackgroundJob, DocumentPackage, JobStatus, PackageStatus
from azra_api.documents.schemas import (
    CompareOut,
    IssueIn,
    IssueStateOut,
    PackageOut,
    PackageSummary,
)
from azra_api.files.storage import FileStorage
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.projects.service import get_project_or_404, record_activity
from document_engine import DOCUMENT_ENGINE_VERSION
from document_engine.package import TEMPLATE_VERSION, package_notices

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/design-revisions/{revision_id}"
    "/document-packages",
    tags=["documents"],
)

revision_router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/design-revisions/{revision_id}/issue",
    tags=["documents"],
)
project_router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/document-packages",
    tags=["documents"],
)

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.DOCUMENTS_READ))]
CanGenerate = Annotated[OrgContext, Depends(require_permission(Permission.DOCUMENTS_GENERATE))]
CanIssue = Annotated[OrgContext, Depends(require_permission(Permission.DOCUMENTS_ISSUE))]
QUEUE_NAME = "documents"


@router.get("", response_model=list[PackageSummary])
def list_packages(
    project_id: uuid.UUID, revision_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> list[PackageSummary]:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    return service.list_packages(db, rev)


@router.post("", response_model=PackageOut, status_code=status.HTTP_202_ACCEPTED)
def generate_package(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    request: Request,
    ctx: CanGenerate,
    db: DbSession,
    settings: AppSettings,
) -> PackageOut:
    """Snapshot the revision now and render the documents in the background. The result is a
    draft for engineering review; it never issues or approves anything."""
    project = get_project_or_404(db, ctx.organization.id, project_id)
    # Same lock as design edits, so the snapshot is consistent.
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    if rev.status in (RevisionStatus.ISSUED, RevisionStatus.SUPERSEDED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Revision {rev.revision_code} is {rev.status.value}: its packages are final. "
            "Start a new revision to make changes.",
        )
    inp = service.gather(db, project, rev, ctx.user)
    snapshot = inp.model_dump(mode="json")
    package_id = uuid.uuid4()
    job = service.new_job(project.organization_id, ctx.user.id, package_id)
    db.add(job)
    db.flush()
    package = DocumentPackage(
        id=package_id,
        organization_id=project.organization_id,
        created_by=ctx.user.id,
        project_id=project.id,
        design_revision_id=rev.id,
        package_number=inp.package_number,
        revision_code=rev.revision_code,
        status=PackageStatus.GENERATING,
        document_engine_version=DOCUMENT_ENGINE_VERSION,
        template_version=TEMPLATE_VERSION,
        git_commit=settings.git_commit,
        input_snapshot=snapshot,
        input_sha256=service.snapshot_sha256(snapshot),
        notices=package_notices(inp),
        job_id=job.id,
    )
    db.add(package)
    record_activity(
        db,
        project,
        ctx.user,
        "documents.package_requested",
        f"{rev.revision_code}: draft document package {inp.package_number} requested",
        {"package_id": str(package.id), "job_id": str(job.id)},
        ip=client_ip(request),
    )
    db.commit()
    _dispatch(request, settings.job_backend, db, job.id, package.id)
    db.expire_all()  # the job ran (or failed) in another session
    return service.package_detail(db, package)


@router.get("/{package_id}", response_model=PackageOut)
def get_package(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    package_id: uuid.UUID,
    ctx: CanRead,
    db: DbSession,
) -> PackageOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    return service.package_detail(db, service.get_package_or_404(db, rev, package_id))


@revision_router.get("", response_model=IssueStateOut)
def get_issue_state(
    project_id: uuid.UUID, revision_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> IssueStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    return issuing.issue_state(db, project, rev, ctx.user)


@revision_router.post("", response_model=IssueStateOut, status_code=status.HTTP_202_ACCEPTED)
def issue_revision(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: IssueIn,
    request: Request,
    ctx: CanIssue,
    db: DbSession,
    settings: AppSettings,
) -> IssueStateOut:
    """Issue the approved revision: re-render its approved package as issued, in the
    background. The revision is issued (and locked) at once; a failed render can be retried."""
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    package_id = uuid.uuid4()
    job = service.new_job(project.organization_id, ctx.user.id, package_id)
    db.add(job)
    db.flush()
    package = issuing.issue(
        db,
        project=project,
        rev=rev,
        actor=ctx.user,
        purpose=body.purpose,
        note=body.note,
        confirm=body.confirm,
        git_commit=settings.git_commit,
        package_id=package_id,
        job_id=job.id,
        ip=client_ip(request),
    )
    db.commit()
    _dispatch(request, settings.job_backend, db, job.id, package.id)
    db.expire_all()
    return issuing.issue_state(db, project, rev, ctx.user)


@project_router.get("", response_model=list[PackageSummary])
def list_project_packages(
    project_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> list[PackageSummary]:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    return service.project_packages(db, project)


@project_router.get("/compare", response_model=CompareOut)
def compare_packages(
    project_id: uuid.UUID,
    ctx: CanRead,
    db: DbSession,
    base: Annotated[uuid.UUID, Query(description="The earlier package")],
    other: Annotated[uuid.UUID, Query(description="The package to compare with it")],
) -> CompareOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    a = issuing.get_project_package_or_404(db, project, base)
    b = issuing.get_project_package_or_404(db, project, other)
    return issuing.compare(db, a, b)


def _dispatch(
    request: Request, backend: str, db: Session, job_id: uuid.UUID, package_id: uuid.UUID
) -> None:
    state = request.app.state
    if backend == "inline":
        try:
            jobs.execute(
                cast(sessionmaker[Session], state.session_factory),
                cast(FileStorage, state.file_storage),
                job_id,
            )
        except Exception:  # noqa: BLE001 - the outcome is recorded on the job row
            logger.warning("inline document job %s will not be retried", job_id)
            _fail(db, job_id, package_id, "render_error", "The documents could not be generated.")
        return
    try:
        Queue(QUEUE_NAME, connection=cast(Redis, state.redis)).enqueue(
            "azra_api.documents.jobs.run_package_job",
            str(job_id),
            job_id=str(job_id),
            retry=Retry(max=2, interval=[15, 60]),
            job_timeout=600,
        )
    except Exception:
        logger.exception("could not queue document job %s", job_id)
        _fail(
            db,
            job_id,
            package_id,
            "queue_unavailable",
            "The document worker could not be reached. Try again in a few minutes.",
        )


def _fail(db: Session, job_id: uuid.UUID, package_id: uuid.UUID, code: str, message: str) -> None:
    db.rollback()
    job = db.get(BackgroundJob, job_id)
    package = db.get(DocumentPackage, package_id)
    if job is None or package is None or package.status != PackageStatus.GENERATING:
        return
    job.status = JobStatus.FAILED
    job.error_code, job.error_message = code, message
    job.finished_at = datetime.now(UTC)
    package.status = PackageStatus.FAILED
    package.failure_message = message
    db.commit()
