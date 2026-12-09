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

from azra_api.core.config import Settings
from azra_api.files import scanner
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
    scan_status: MalwareScanStatus = MalwareScanStatus.NOT_SCANNED


def too_large_message(limit: int) -> str:
    return f"The file is larger than the {limit // (1024 * 1024)} MB upload limit."


def inspect_upload(upload: UploadFile, settings: Settings) -> InspectedUpload:
    """Measure, hash, type-check and (when switched on) malware-scan a spooled upload."""
    max_bytes = settings.max_upload_bytes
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
    sha256 = digest.hexdigest()
    scan_status = _malware_scan(source, sha256, settings)
    return InspectedUpload(filename, file_type, size, sha256, source, scan_status)


def _malware_scan(source: BinaryIO, sha256: str, settings: Settings) -> MalwareScanStatus:
    """Scan with clamd when configured; refuse the upload if infected or if no answer (ADR 0021)."""
    if settings.malware_scanner == "none":
        return MalwareScanStatus.NOT_SCANNED
    try:
        result = scanner.scan(
            source, settings.clamav_host, settings.clamav_port, settings.clamav_timeout_seconds
        )
    except scanner.ScannerUnavailableError as exc:
        logger.error("malware scanner unavailable: %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The malware scanner is not answering, so the file was not saved. "
            "Please try again in a few minutes.",
        ) from exc
    if result.verdict == "infected":
        # The hash and signature identify the file for Azra support; no name or content logged.
        logger.warning("upload blocked by malware scanner: %s sha256=%s", result.signature, sha256)
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The malware scanner blocked this file ({result.signature}). It was not saved.",
        )
    return MalwareScanStatus.CLEAN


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
        malware_scan_status=upload.scan_status,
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
