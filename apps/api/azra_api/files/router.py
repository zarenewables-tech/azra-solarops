"""Project file endpoints: /api/v1/organizations/{org_id}/projects/{project_id}/files."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from azra_api.api.deps import RateLimiterDep
from azra_api.audit import service as audit
from azra_api.core.http import client_ip
from azra_api.files.models import FileCategory, MalwareScanStatus, StoredFile
from azra_api.files.storage import FileStorage, build_key, get_storage
from azra_api.files.validation import UnsupportedFileError, clean_filename, detect_type
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.models import User
from azra_api.identity.roles import Permission
from azra_api.projects import service as projects
from azra_api.projects.schemas import PersonRef

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/organizations/{org_id}/projects/{project_id}/files", tags=["files"])

CanReadFiles = Annotated[OrgContext, Depends(require_permission(Permission.FILES_READ))]
CanUpload = Annotated[OrgContext, Depends(require_permission(Permission.FILES_UPLOAD))]
StorageDep = Annotated[FileStorage, Depends(get_storage)]

_CHUNK = 1024 * 1024
# Multipart framing and form fields add a little to the body beyond the file itself.
_MULTIPART_OVERHEAD = 64 * 1024


class FileOut(BaseModel):
    id: uuid.UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    category: FileCategory
    description: str | None
    version: int
    supersedes_file_id: uuid.UUID | None
    superseded_by_file_id: uuid.UUID | None
    malware_scan_status: MalwareScanStatus
    uploaded_by: PersonRef | None
    uploaded_at: datetime


def _out(f: StoredFile, uploader: User | None) -> FileOut:
    return FileOut(
        id=f.id,
        original_filename=f.original_filename,
        mime_type=f.mime_type,
        size_bytes=f.size_bytes,
        sha256=f.sha256,
        category=f.category,
        description=f.description,
        version=f.version,
        supersedes_file_id=f.supersedes_file_id,
        superseded_by_file_id=f.superseded_by_file_id,
        malware_scan_status=f.malware_scan_status,
        uploaded_by=PersonRef(id=uploader.id, full_name=uploader.full_name) if uploader else None,
        uploaded_at=f.created_at,
    )


def _file_or_404(
    db: Session,
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    *,
    lock: bool = False,
) -> StoredFile:
    stmt = select(StoredFile).where(
        StoredFile.id == file_id,
        StoredFile.project_id == project_id,
        StoredFile.organization_id == org_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    stored = db.scalar(stmt)
    if stored is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    return stored


def check_upload_size(request: Request, settings: AppSettings) -> None:
    """Refuse an oversized body before it is read, when the client declares its length."""
    declared = request.headers.get("content-length")
    if (
        declared
        and declared.isdigit()
        and int(declared) > settings.max_upload_bytes + _MULTIPART_OVERHEAD
    ):
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, _too_large(settings.max_upload_bytes)
        )


def _too_large(limit: int) -> str:
    return f"The file is larger than the {limit // (1024 * 1024)} MB upload limit."


@router.get("", response_model=list[FileOut])
def list_files(
    project_id: uuid.UUID,
    ctx: CanReadFiles,
    db: DbSession,
    include_superseded: bool = False,
    category: Annotated[FileCategory | None, Query()] = None,
) -> list[FileOut]:
    project = projects.get_project_or_404(db, ctx.organization.id, project_id)
    uploader = aliased(User)
    stmt = (
        select(StoredFile, uploader)
        .outerjoin(uploader, uploader.id == StoredFile.created_by)
        .where(
            StoredFile.project_id == project.id,
            StoredFile.organization_id == ctx.organization.id,
        )
    )
    if not include_superseded:
        stmt = stmt.where(StoredFile.superseded_by_file_id.is_(None))
    if category is not None:
        stmt = stmt.where(StoredFile.category == category)
    rows = db.execute(stmt.order_by(StoredFile.created_at.desc(), StoredFile.id)).all()
    return [_out(f, u) for f, u in rows]


@router.post(
    "",
    response_model=FileOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(check_upload_size)],
)
def upload_file(
    project_id: uuid.UUID,
    request: Request,
    ctx: CanUpload,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    limiter: RateLimiterDep,
    file: Annotated[UploadFile, File()],
    category: Annotated[FileCategory, Form()],
    description: Annotated[str | None, Form(max_length=300)] = None,
    supersedes_file_id: Annotated[uuid.UUID | None, Form()] = None,
) -> FileOut:
    limiter.hit("upload", str(ctx.user.id), settings.rate_limit_upload_per_hour, 3600)
    project = projects.get_project_or_404(db, ctx.organization.id, project_id)

    previous: StoredFile | None = None
    if supersedes_file_id is not None:
        # Row lock: two concurrent "new version of X" uploads cannot both supersede X.
        previous = _file_or_404(db, ctx.organization.id, project.id, supersedes_file_id, lock=True)
        if previous.superseded_by_file_id is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "That file has already been replaced. Upload a new version of the latest one.",
            )

    # The upload is already spooled to a temporary file; hash and measure it in one pass.
    source = file.file
    digest = hashlib.sha256()
    size = 0
    source.seek(0)
    while chunk := source.read(_CHUNK):
        size += len(chunk)
        if size > settings.max_upload_bytes:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, _too_large(settings.max_upload_bytes)
            )
        digest.update(chunk)
    if size == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The file is empty.")

    filename = clean_filename(file.filename)
    try:
        file_type = detect_type(filename, source)
    except UnsupportedFileError as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc

    file_id = uuid.uuid4()
    key = build_key(ctx.organization.id, project.id, file_id)
    source.seek(0)
    storage.save(key, source)
    try:
        stored = StoredFile(
            id=file_id,
            organization_id=ctx.organization.id,
            project_id=project.id,
            created_by=ctx.user.id,
            storage_key=key,
            original_filename=filename,
            mime_type=file_type.mime,
            size_bytes=size,
            sha256=digest.hexdigest(),
            category=category,
            description=(description or "").strip() or None,
            version=(previous.version + 1) if previous else 1,
            supersedes_file_id=previous.id if previous else None,
            malware_scan_status=MalwareScanStatus.NOT_SCANNED,
        )
        db.add(stored)
        db.flush()
        if previous is not None:
            previous.superseded_by_file_id = stored.id
        details = {
            "file_id": str(stored.id),
            "filename": filename,
            "category": category.value,
            "size_bytes": size,
            "sha256": stored.sha256,
            "version": stored.version,
        }
        summary = (
            f"Uploaded {filename} (version {stored.version})"
            if previous
            else f"Uploaded {filename}"
        )
        projects.record_activity(
            db, project, ctx.user, "file.uploaded", summary, details, ip=client_ip(request)
        )
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    db.refresh(stored)
    return _out(stored, ctx.user)


@router.get("/{file_id}/download")
def download_file(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    ctx: CanReadFiles,
    db: DbSession,
    storage: StorageDep,
) -> StreamingResponse:
    project = projects.get_project_or_404(db, ctx.organization.id, project_id)
    stored = _file_or_404(db, ctx.organization.id, project.id, file_id)
    try:
        handle = storage.open(stored.storage_key)
    except FileNotFoundError as exc:
        logger.error("stored file missing from storage: %s", stored.id)
        raise HTTPException(status.HTTP_410_GONE, "The file is no longer available.") from exc
    audit.record(
        db,
        "file.downloaded",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="file",
        target_id=stored.id,
        details={"project_id": str(project.id), "filename": stored.original_filename},
        ip_address=client_ip(request),
    )
    db.commit()

    def stream() -> Iterator[bytes]:
        with handle:
            while chunk := handle.read(_CHUNK):
                yield chunk

    ascii_name = stored.original_filename.encode("ascii", "ignore").decode() or "download"
    ascii_name = ascii_name.replace('"', "").replace("\\", "")
    disposition = (
        f'attachment; filename="{ascii_name}"; '
        f"filename*=UTF-8''{quote(stored.original_filename, safe='')}"
    )
    return StreamingResponse(
        stream(),
        media_type=stored.mime_type,
        headers={
            "Content-Disposition": disposition,
            "Content-Length": str(stored.size_bytes),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
