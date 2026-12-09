"""Render a requested document package (ADR 0009).

The job reads only the package's stored input snapshot, so a retry produces the same documents.
With ``JOB_BACKEND=rq`` an RQ worker (``make worker``) runs ``run_package_job``; with
``inline`` (tests, single-process demos) the API runs it straight after the request commits.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from azra_api.core.config import Settings, get_settings
from azra_api.db import models as all_models  # every table, for a worker process
from azra_api.db.session import build_engine, build_session_factory
from azra_api.documents.models import (
    BackgroundJob,
    DocumentPackage,
    GeneratedDocument,
    JobStatus,
    PackageKind,
    PackageStatus,
)
from azra_api.files.models import FileCategory, MalwareScanStatus, StoredFile
from azra_api.files.storage import FileStorage, LocalFileStorage, build_key
from azra_api.monitoring.recorder import record_error
from azra_api.reviews.models import ReviewSignoff
from document_engine.dxf import render_dxf
from document_engine.model import DocumentType
from document_engine.package import PackageInput, build_package
from document_engine.render import render_csv, render_pdf
from document_engine.sld import to_svg

logger = logging.getLogger(__name__)
# A worker process imports only this module: load every model so foreign keys resolve.
REGISTERED_MODELS = all_models

SCHEDULES = {
    DocumentType.EQUIPMENT_SCHEDULE,
    DocumentType.STRING_SCHEDULE,
    DocumentType.CABLE_SCHEDULE,
    DocumentType.BOQ,
}
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class JobFailedError(Exception):
    """A failure that retrying cannot fix; recorded with a code and a user-safe message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _filename(number: str, revision: str, package_number: int, ext: str) -> str:
    return f"{_SAFE.sub('_', number)}_Rev{_SAFE.sub('_', revision)}_P{package_number}.{ext}"


def _store(
    db: Session,
    storage: FileStorage,
    package: DocumentPackage,
    name: str,
    mime: str,
    data: bytes,
    keys: list[str],
) -> StoredFile:
    import hashlib

    file_id = uuid.uuid4()
    key = build_key(package.organization_id, package.project_id, file_id)
    storage.save(key, io.BytesIO(data))
    keys.append(key)
    stored = StoredFile(
        id=file_id,
        organization_id=package.organization_id,
        project_id=package.project_id,
        created_by=package.created_by,
        storage_key=key,
        original_filename=name,
        mime_type=mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        category=FileCategory.GENERATED_DOCUMENT,
        description=(
            f"Issued package {package.package_number}"
            if package.package_kind == PackageKind.ISSUE
            else f"Draft package {package.package_number}"
        ),
        version=1,
        malware_scan_status=MalwareScanStatus.NOT_SCANNED,
    )
    db.add(stored)
    db.flush()
    return stored


def _snapshot_logo(
    db: Session, storage: FileStorage, package: DocumentPackage, inp: PackageInput
) -> bytes | None:
    """The logo exactly as snapshotted: same organisation and same SHA-256, or the job fails
    rather than drawing a different image."""
    if not inp.logo_file_id:
        return None
    stored = db.get(StoredFile, uuid.UUID(inp.logo_file_id))
    if stored is None or stored.organization_id != package.organization_id:
        raise JobFailedError("logo_missing", "The organisation logo used by this package is gone.")
    try:
        with storage.open(stored.storage_key) as handle:
            data = handle.read()
    except FileNotFoundError as exc:
        raise JobFailedError(
            "logo_missing", "The organisation logo used by this package is gone."
        ) from exc
    if hashlib.sha256(data).hexdigest() != inp.logo_sha256:
        raise JobFailedError("logo_changed", "The organisation logo file does not match.")
    return data


def render_package(db: Session, storage: FileStorage, package: DocumentPackage) -> None:
    """Write every document of the package. Flushes; the caller commits or rolls back and, on
    failure, deletes the keys it was given."""
    try:
        inp = PackageInput.model_validate(package.input_snapshot)
    except ValueError as exc:
        raise JobFailedError("invalid_snapshot", "The stored package snapshot is invalid.") from exc
    logo = _snapshot_logo(db, storage, package, inp)
    # An issued package records the approving engineer's sign-off on every document.
    signoff = (
        db.get(ReviewSignoff, package.approval_signoff_id) if package.approval_signoff_id else None
    )
    if (inp.issue is None) != (signoff is None):
        raise JobFailedError("invalid_snapshot", "The issue record of this package is incomplete.")
    keys: list[str] = []
    try:
        for order, doc in enumerate(build_package(inp)):
            tb = doc.title_block
            pdf = render_pdf(doc, inp.country_code, logo)
            pdf_file = _store(
                db,
                storage,
                package,
                _filename(tb.document_number, tb.revision_code, inp.package_number, "pdf"),
                "application/pdf",
                pdf,
                keys,
            )
            csv_file = None
            if doc.document_type in SCHEDULES and doc.tables:
                csv_file = _store(
                    db,
                    storage,
                    package,
                    _filename(tb.document_number, tb.revision_code, inp.package_number, "csv"),
                    "text/csv",
                    render_csv(doc.tables[0]),
                    keys,
                )
            dxf_file = svg_file = None
            drawing = next((x.drawing for x in doc.sections if x.drawing is not None), None)
            if drawing is not None:
                name = _filename(tb.document_number, tb.revision_code, inp.package_number, "")
                dxf_file = _store(
                    db, storage, package, name + "dxf", "image/vnd.dxf", render_dxf(doc), keys
                )
                svg_file = _store(
                    db,
                    storage,
                    package,
                    name + "svg",
                    "image/svg+xml",
                    to_svg(drawing).encode("utf-8"),
                    keys,
                )
            db.add(
                GeneratedDocument(
                    organization_id=package.organization_id,
                    created_by=package.created_by,
                    project_id=package.project_id,
                    design_revision_id=package.design_revision_id,
                    package_id=package.id,
                    document_type=doc.document_type,
                    template_version=doc.template_version,
                    title=tb.document_title,
                    document_number=tb.document_number,
                    revision_code=tb.revision_code,
                    issue_status="issued" if signoff else "draft",
                    sort_order=order,
                    file_id=pdf_file.id,
                    csv_file_id=csv_file.id if csv_file else None,
                    dxf_file_id=dxf_file.id if dxf_file else None,
                    svg_file_id=svg_file.id if svg_file else None,
                    sha256=pdf_file.sha256,
                    approved_by=signoff.reviewer_id if signoff else None,
                    approved_at=signoff.signed_at if signoff else None,
                )
            )
        db.flush()
    except Exception:
        for key in keys:
            storage.delete(key)
        raise


def execute(
    session_factory: sessionmaker[Session], storage: FileStorage, job_id: uuid.UUID
) -> JobStatus:
    """Run one attempt of a package job and record the outcome. Returns the job's status; a
    retryable failure leaves it QUEUED and re-raises so RQ schedules the retry."""
    with session_factory() as db:
        job = db.scalar(select(BackgroundJob).where(BackgroundJob.id == job_id).with_for_update())
        if job is None or job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
            return job.status if job else JobStatus.FAILED
        package = db.get(DocumentPackage, job.target_id)
        if package is None or package.status != PackageStatus.GENERATING:
            job.status = JobStatus.FAILED
            job.error_code = "package_missing"
            job.error_message = "The package is no longer waiting to be generated."
            job.finished_at = datetime.now(UTC)
            db.commit()
            return job.status
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.started_at = datetime.now(UTC)
        attempt, limit = job.attempts, job.max_attempts
        db.commit()

    with session_factory() as db:
        package = db.get(DocumentPackage, package.id)
        job = db.get(BackgroundJob, job_id)
        if package is None or job is None:  # pragma: no cover - rows locked above
            return JobStatus.FAILED
        try:
            render_package(db, storage, package)
            package.status = PackageStatus.READY
            package.generated_at = datetime.now(UTC)
            job.status = JobStatus.SUCCEEDED
            job.finished_at = package.generated_at
            db.commit()
            return job.status
        except Exception as exc:
            db.rollback()
            code, message = (
                (exc.code, exc.message)
                if isinstance(exc, JobFailedError)
                else ("render_error", "The documents could not be generated.")
            )
            logger.exception("document package job %s failed (attempt %s)", job_id, attempt)
            if not isinstance(exc, JobFailedError):
                record_error(
                    session_factory,
                    exc,
                    source="job",
                    route=f"job {job.job_type}",
                    organization_id=job.organization_id,
                )
            final = isinstance(exc, JobFailedError) or attempt >= limit
            package = db.get(DocumentPackage, package.id)
            job = db.get(BackgroundJob, job_id)
            if package is None or job is None:  # pragma: no cover
                raise
            job.error_code, job.error_message = code, message
            if final:
                job.status = JobStatus.FAILED
                job.finished_at = datetime.now(UTC)
                package.status = PackageStatus.FAILED
                package.failure_message = message
                db.commit()
                return job.status
            job.status = JobStatus.QUEUED
            db.commit()
            raise


_factory: sessionmaker[Session] | None = None


def run_package_job(job_id: str) -> str:
    """RQ entry point. Builds its own database session and file storage from the settings."""
    global _factory
    settings: Settings = get_settings()
    if _factory is None:
        _factory = build_session_factory(build_engine(settings))
    storage = LocalFileStorage(settings.file_storage_path)
    return execute(_factory, storage, uuid.UUID(job_id)).value
