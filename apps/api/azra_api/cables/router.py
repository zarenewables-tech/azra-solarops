"""Cable table endpoints (/organizations/{org_id}/equipment/cable-tables) and cable run
endpoints under a design revision."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from azra_api.api.deps import RateLimiterDep
from azra_api.audit import service as audit
from azra_api.cables import service
from azra_api.cables.models import CableTable, CableTableRow
from azra_api.cables.schemas import (
    CableRunIn,
    CableTableCopy,
    CableTableImportFile,
    CableTableImportResult,
    CableTableIn,
    CableTableOut,
    CableTableSummary,
    CableTableUpdate,
    RowIn,
    VerifyRequest,
)
from azra_api.core.clock import utcnow
from azra_api.core.http import client_ip
from azra_api.design import service as design
from azra_api.design.schemas import RevisionOut
from azra_api.equipment.models import VerificationStatus
from azra_api.files import service as file_service
from azra_api.files.models import FileCategory, StoredFile
from azra_api.files.router import check_upload_size
from azra_api.files.storage import FileStorage, get_storage
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.projects.service import get_project_or_404

tables_router = APIRouter(prefix="/organizations/{org_id}/equipment/cable-tables", tags=["cables"])
runs_router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/design-revisions/{revision_id}"
    "/cable-runs",
    tags=["cables"],
)

# Cable tables are catalogue reference data: the equipment permissions apply.
CanRead = Annotated[OrgContext, Depends(require_permission(Permission.EQUIPMENT_READ))]
CanManage = Annotated[OrgContext, Depends(require_permission(Permission.EQUIPMENT_MANAGE))]
CanVerify = Annotated[OrgContext, Depends(require_permission(Permission.EQUIPMENT_VERIFY))]
CanEditDesign = Annotated[OrgContext, Depends(require_permission(Permission.DESIGN_EDIT))]
StorageDep = Annotated[FileStorage, Depends(get_storage)]

_DUPLICATE_NAME = "A cable table with this name already exists."
_DUPLICATE_SIZE = "That size is already in this table."


def _audit(
    db: Session, ctx: OrgContext, event: str, target: uuid.UUID, request: Request, **details: Any
) -> None:
    audit.record(
        db,
        event,
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="cable_table",
        target_id=target,
        details=details,
        ip_address=client_ip(request),
    )


def _commit_unique(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from exc


# ---- tables -------------------------------------------------------------------------------


@tables_router.get("", response_model=list[CableTableSummary])
def list_tables(
    ctx: CanRead,
    db: DbSession,
    country: Annotated[Literal["IN", "US"] | None, Query()] = None,
    include_archived: bool = False,
) -> list[CableTableSummary]:
    return service.summaries(
        db, ctx.organization.id, country=country, include_archived=include_archived
    )


@tables_router.post("", response_model=CableTableOut, status_code=status.HTTP_201_CREATED)
def create_table(
    body: CableTableIn, request: Request, ctx: CanManage, db: DbSession
) -> CableTableOut:
    table = CableTable(
        organization_id=ctx.organization.id, created_by=ctx.user.id, **body.model_dump()
    )
    db.add(table)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_NAME) from exc
    _audit(db, ctx, "cable_table.created", table.id, request, name=table.name)
    _commit_unique(db, _DUPLICATE_NAME)
    return service.detail(db, table)


_MAX_IMPORT_BYTES = 2_000_000


@tables_router.post(
    "/import",
    response_model=CableTableImportResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(check_upload_size)],
)
def import_tables(
    request: Request,
    ctx: CanManage,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    limiter: RateLimiterDep,
    tables_file: Annotated[UploadFile, File()],
    source: Annotated[UploadFile | None, File()] = None,
) -> CableTableImportResult:
    """Create several cable tables from one JSON file (format ``azra-cable-tables/1``). All of
    them start unverified; an optional source document is attached to every table created.
    Nothing is created if any table or row is invalid or a name already exists."""
    limiter.hit("upload", str(ctx.user.id), settings.rate_limit_upload_per_hour, 3600)
    raw = tables_file.file.read(_MAX_IMPORT_BYTES + 1)
    if len(raw) > _MAX_IMPORT_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The tables file is too large.")
    try:
        parsed = CableTableImportFile.model_validate_json(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The tables file is not valid ({exc.error_count()} problems; first at {where}: "
            f"{first['msg']}).",
        ) from exc
    names = [t.name for t in parsed.tables]
    if len(names) != len(set(names)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Table names in the file must be unique."
        )
    stored = None
    if source is not None:
        inspected = file_service.inspect_upload(source, settings.max_upload_bytes)
        stored = file_service.store_upload(
            db,
            storage,
            organization_id=ctx.organization.id,
            project_id=None,
            actor_id=ctx.user.id,
            upload=inspected,
            category=FileCategory.CABLE_TABLE_SOURCE,
            description="Source for imported cable tables",
            previous=None,
        )
    created: list[CableTable] = []
    try:
        for item in parsed.tables:
            table = CableTable(
                organization_id=ctx.organization.id,
                created_by=ctx.user.id,
                source_file_id=stored.id if stored else None,
                **item.model_dump(exclude={"rows"}),
            )
            db.add(table)
            db.flush()
            for row in item.rows:
                db.add(
                    CableTableRow(
                        organization_id=ctx.organization.id,
                        created_by=ctx.user.id,
                        cable_table_id=table.id,
                        **service.row_values(row),
                    )
                )
            db.flush()
            created.append(table)
        _audit(
            db, ctx, "cable_table.imported", created[0].id, request, count=len(created),
            names=names[:50], source_file_id=str(stored.id) if stored else None,
        )  # fmt: skip
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if stored is not None:
            storage.delete(stored.storage_key)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A table with one of these names already exists, or a table repeats a size. "
            "Nothing was imported.",
        ) from exc
    except Exception:
        db.rollback()
        if stored is not None:
            storage.delete(stored.storage_key)
        raise
    counts = {t.id: len(item.rows) for t, item in zip(created, parsed.tables, strict=True)}
    return CableTableImportResult(
        created=[service.summary_of(t, counts[t.id]) for t in created],
        source_file_id=stored.id if stored else None,
    )


@tables_router.get("/{table_id}", response_model=CableTableOut)
def get_table(table_id: uuid.UUID, ctx: CanRead, db: DbSession) -> CableTableOut:
    return service.detail(db, service.get_table_or_404(db, ctx.organization.id, table_id))


@tables_router.patch("/{table_id}", response_model=CableTableOut)
def update_table(
    table_id: uuid.UUID, body: CableTableUpdate, request: Request, ctx: CanManage, db: DbSession
) -> CableTableOut:
    table = service.get_table_or_404(db, ctx.organization.id, table_id, for_update=True)
    changes = body.model_dump(exclude_unset=True)
    archived = changes.pop("archived", None)
    for key in ("name", "source_reference", "conductor_material", "insulation"):
        if key in changes and changes[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} cannot be empty.")
    if "installation_method" in changes and changes["installation_method"] is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "installation_method cannot be empty."
        )
    for key in ("ampacity_basis", "resistance_basis"):
        if key in changes and changes[key] is None:
            changes[key] = ""
    changed = [k for k, v in changes.items() if getattr(table, k) != v]
    if changed:
        service.require_editable(table)
    for key in changed:
        setattr(table, key, changes[key])
    reset = bool(changed) and service.reset_verification(table)
    if archived is not None and archived != (table.archived_at is not None):
        table.archived_at = utcnow() if archived else None
        changed.append("archived")
    if changed:
        _audit(
            db,
            ctx,
            "cable_table.updated",
            table.id,
            request,
            fields=sorted(changed),
            verification_reset=reset,
        )
    _commit_unique(db, _DUPLICATE_NAME)
    return service.detail(db, table)


@tables_router.post(
    "/{table_id}/copy", response_model=CableTableOut, status_code=status.HTTP_201_CREATED
)
def copy_table(
    table_id: uuid.UUID, body: CableTableCopy, request: Request, ctx: CanManage, db: DbSession
) -> CableTableOut:
    source = service.get_table_or_404(db, ctx.organization.id, table_id)
    try:
        new = service.copy_table(db, source, name=body.name, actor=ctx.user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_NAME) from exc
    _audit(db, ctx, "cable_table.copied", new.id, request, copied_from=str(source.id))
    _commit_unique(db, _DUPLICATE_NAME)
    return service.detail(db, new)


@tables_router.post(
    "/{table_id}/rows", response_model=CableTableOut, status_code=status.HTTP_201_CREATED
)
def add_row(
    table_id: uuid.UUID, body: RowIn, request: Request, ctx: CanManage, db: DbSession
) -> CableTableOut:
    table = service.get_table_or_404(db, ctx.organization.id, table_id, for_update=True)
    service.require_editable(table)
    row = CableTableRow(
        organization_id=table.organization_id,
        created_by=ctx.user.id,
        cable_table_id=table.id,
        **service.row_values(body),
    )
    db.add(row)
    reset = service.reset_verification(table)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_SIZE) from exc
    _audit(
        db, ctx, "cable_table.row_added", table.id, request, size=row.size_label,
        verification_reset=reset,
    )  # fmt: skip
    _commit_unique(db, _DUPLICATE_SIZE)
    return service.detail(db, table)


@tables_router.put("/{table_id}/rows/{row_id}", response_model=CableTableOut)
def replace_row(
    table_id: uuid.UUID,
    row_id: uuid.UUID,
    body: RowIn,
    request: Request,
    ctx: CanManage,
    db: DbSession,
) -> CableTableOut:
    table = service.get_table_or_404(db, ctx.organization.id, table_id, for_update=True)
    service.require_editable(table)
    row = service.get_row_or_404(db, table, row_id)
    values = service.row_values(body)
    changed = sorted(k for k, v in values.items() if getattr(row, k) != v)
    for key in changed:
        setattr(row, key, values[key])
    reset = bool(changed) and service.reset_verification(table)
    if changed:
        _audit(
            db, ctx, "cable_table.row_updated", table.id, request, size=row.size_label,
            fields=changed, verification_reset=reset,
        )  # fmt: skip
    _commit_unique(db, _DUPLICATE_SIZE)
    return service.detail(db, table)


@tables_router.delete("/{table_id}/rows/{row_id}", response_model=CableTableOut)
def remove_row(
    table_id: uuid.UUID, row_id: uuid.UUID, request: Request, ctx: CanManage, db: DbSession
) -> CableTableOut:
    table = service.get_table_or_404(db, ctx.organization.id, table_id, for_update=True)
    service.require_editable(table)
    row = service.get_row_or_404(db, table, row_id)
    size = row.size_label
    db.delete(row)
    reset = service.reset_verification(table)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{size} is used by a cable run in a design revision, so it cannot be removed.",
        ) from exc
    _audit(
        db, ctx, "cable_table.row_removed", table.id, request, size=size, verification_reset=reset
    )
    db.commit()
    return service.detail(db, table)


@tables_router.post(
    "/{table_id}/source", response_model=CableTableOut, dependencies=[Depends(check_upload_size)]
)
def upload_source(
    table_id: uuid.UUID,
    request: Request,
    ctx: CanManage,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    limiter: RateLimiterDep,
    file: Annotated[UploadFile, File()],
) -> CableTableOut:
    limiter.hit("upload", str(ctx.user.id), settings.rate_limit_upload_per_hour, 3600)
    table = service.get_table_or_404(db, ctx.organization.id, table_id, for_update=True)
    service.require_editable(table)
    inspected = file_service.inspect_upload(file, settings.max_upload_bytes)
    previous = db.get(StoredFile, table.source_file_id) if table.source_file_id else None
    if previous is not None and previous.superseded_by_file_id is not None:
        previous = None
    stored = file_service.store_upload(
        db,
        storage,
        organization_id=ctx.organization.id,
        project_id=None,
        actor_id=ctx.user.id,
        upload=inspected,
        category=FileCategory.CABLE_TABLE_SOURCE,
        description=f"Source for cable table {table.name}",
        previous=previous,
    )
    try:
        table.source_file_id = stored.id
        reset = service.reset_verification(table)
        _audit(
            db, ctx, "cable_table.source_uploaded", table.id, request, file_id=str(stored.id),
            sha256=stored.sha256, verification_reset=reset,
        )  # fmt: skip
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(stored.storage_key)
        raise
    return service.detail(db, table)


@tables_router.post("/{table_id}/verification", response_model=CableTableOut)
def verify_table(
    table_id: uuid.UUID, body: VerifyRequest, request: Request, ctx: CanVerify, db: DbSession
) -> CableTableOut:
    table = service.get_table_or_404(db, ctx.organization.id, table_id, for_update=True)
    service.require_editable(table)
    if body.decision == "verified":
        if table.source_file_id is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Attach the source document before marking the table as verified.",
            )
        if not service.rows_of(db, table):
            raise HTTPException(status.HTTP_409_CONFLICT, "Enter at least one conductor size.")
    table.verification_status = VerificationStatus(body.decision)
    table.verification_note = body.note
    table.verified_by = ctx.user.id
    table.verified_at = utcnow()
    _audit(db, ctx, f"cable_table.{body.decision}", table.id, request, note=body.note)
    db.commit()
    return service.detail(db, table)


# ---- cable runs ---------------------------------------------------------------------------


@runs_router.post("", response_model=RevisionOut, status_code=status.HTTP_201_CREATED)
def add_cable_run(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: CableRunIn,
    request: Request,
    ctx: CanEditDesign,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    service.add_cable_run(
        db, project=project, rev=rev, actor=ctx.user, body=body, ip=client_ip(request)
    )
    db.commit()
    return design.detail(db, project, rev)


@runs_router.put("/{cable_run_id}", response_model=RevisionOut)
def replace_cable_run(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    cable_run_id: uuid.UUID,
    body: CableRunIn,
    request: Request,
    ctx: CanEditDesign,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    run = service.get_cable_run_or_404(db, rev, cable_run_id)
    service.replace_cable_run(
        db, project=project, rev=rev, actor=ctx.user, run=run, body=body, ip=client_ip(request)
    )
    db.commit()
    return design.detail(db, project, rev)


@runs_router.delete("/{cable_run_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_cable_run(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    cable_run_id: uuid.UUID,
    request: Request,
    ctx: CanEditDesign,
    db: DbSession,
) -> Response:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    run = service.get_cable_run_or_404(db, rev, cable_run_id)
    service.remove_cable_run(
        db, project=project, rev=rev, actor=ctx.user, run=run, ip=client_ip(request)
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
