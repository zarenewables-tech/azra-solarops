"""Upload inspection, storage and download shared by project files and catalogue files."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO
from urllib.parse import quote

from fastapi import HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from azra_api.files.models import FileCategory, MalwareScanStatus, StoredFile
from azra_api.files.storage import FileStorage, build_key
from azra_api.files.validation import FileType, UnsupportedFileError, clean_filename, detect_type

logger = logging.getLogger(__name__)

CHUNK = 1024 * 1024
# Storage-key segment used in place of a project id for organisation-level files.
ORG_LEVEL_SEGMENT = uuid.UUID(int=0)


@dataclass(frozen=True)
class InspectedUpload:
    filename: str
    file_type: FileType
    size: int
    sha256: str
    source: BinaryIO


def too_large_message(limit: int) -> str:
    return f"The file is larger than the {limit // (1024 * 1024)} MB upload limit."


def inspect_upload(upload: UploadFile, max_bytes: int) -> InspectedUpload:
    """Measure, hash and type-check an upload that FastAPI has spooled to a temporary file."""
    source = upload.file
    digest = hashlib.sha256()
    size = 0
    source.seek(0)
    while chunk := source.read(CHUNK):
        size += len(chunk)
        if size > max_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_large_message(max_bytes))
        digest.update(chunk)
    if size == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The file is empty.")
    filename = clean_filename(upload.filename)
    try:
        file_type = detect_type(filename, source)
    except UnsupportedFileError as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc
    source.seek(0)
    return InspectedUpload(filename, file_type, size, digest.hexdigest(), source)


def store_upload(
    db: Session,
    storage: FileStorage,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
    actor_id: uuid.UUID,
    upload: InspectedUpload,
    category: FileCategory,
    description: str | None = None,
    previous: StoredFile | None = None,
) -> StoredFile:
    """Write the bytes and add the metadata row (flushed, not committed).

    If the caller's transaction fails afterwards it must call `storage.delete(stored.storage_key)`.
    """
    file_id = uuid.uuid4()
    key = build_key(organization_id, project_id or ORG_LEVEL_SEGMENT, file_id)
    storage.save(key, upload.source)
    stored = StoredFile(
        id=file_id,
        organization_id=organization_id,
        project_id=project_id,
        created_by=actor_id,
        storage_key=key,
        original_filename=upload.filename,
        mime_type=upload.file_type.mime,
        size_bytes=upload.size,
        sha256=upload.sha256,
        category=category,
        description=(description or "").strip() or None,
        version=(previous.version + 1) if previous else 1,
        supersedes_file_id=previous.id if previous else None,
        malware_scan_status=MalwareScanStatus.NOT_SCANNED,
    )
    try:
        db.add(stored)
        db.flush()
        if previous is not None:
            previous.superseded_by_file_id = stored.id
            db.flush()
    except Exception:
        storage.delete(key)
        raise
    return stored


def download_response(storage: FileStorage, stored: StoredFile) -> StreamingResponse:
    try:
        handle = storage.open(stored.storage_key)
    except FileNotFoundError as exc:
        logger.error("stored file missing from storage: %s", stored.id)
        raise HTTPException(status.HTTP_410_GONE, "The file is no longer available.") from exc

    def stream() -> Iterator[bytes]:
        with handle:
            while chunk := handle.read(CHUNK):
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
