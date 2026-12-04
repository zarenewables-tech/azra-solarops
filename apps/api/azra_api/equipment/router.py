"""Equipment catalogue endpoints: /api/v1/organizations/{org_id}/equipment/..."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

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
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from azra_api.api.deps import RateLimiterDep
from azra_api.audit import service as audit
from azra_api.core.clock import utcnow
from azra_api.core.http import client_ip
from azra_api.core.text import escape_like
from azra_api.equipment.models import (
    EquipmentCertification,
    EquipmentManufacturer,
    EquipmentModel,
    EquipmentType,
    ManufacturerStatus,
    VerificationStatus,
)
from azra_api.equipment.schemas import (
    CertificationIn,
    CertificationOut,
    ManufacturerIn,
    ManufacturerOut,
    ManufacturerUpdate,
    ModelIn,
    ModelOut,
    ModelSummary,
    ModelUpdate,
    PersonRef,
    VerifyRequest,
)
from azra_api.equipment.specs import missing_fields, validate_specifications
from azra_api.files import service as file_service
from azra_api.files.models import FileCategory, StoredFile
from azra_api.files.router import check_upload_size
from azra_api.files.storage import FileStorage, get_storage
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.models import User
from azra_api.identity.roles import Permission

router = APIRouter(prefix="/organizations/{org_id}/equipment", tags=["equipment"])

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.EQUIPMENT_READ))]
CanManage = Annotated[OrgContext, Depends(require_permission(Permission.EQUIPMENT_MANAGE))]
CanVerify = Annotated[OrgContext, Depends(require_permission(Permission.EQUIPMENT_VERIFY))]
StorageDep = Annotated[FileStorage, Depends(get_storage)]

# Changing any of these means the earlier verification no longer covers the record.
_VERIFICATION_SENSITIVE = {"model_number", "datasheet_revision", "specifications"}


# ---- helpers ------------------------------------------------------------------------------


def _manufacturer_or_404(db: Session, org_id: uuid.UUID, mid: uuid.UUID) -> EquipmentManufacturer:
    m = db.scalar(
        select(EquipmentManufacturer).where(
            EquipmentManufacturer.id == mid, EquipmentManufacturer.organization_id == org_id
        )
    )
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manufacturer not found.")
    return m


def get_model_or_404(
    db: Session, org_id: uuid.UUID, model_id: uuid.UUID, *, for_update: bool = False
) -> EquipmentModel:
    """With ``for_update`` the row is locked and re-read, so verification and edits (ratings,
    datasheet, certifications) are serialised: a verification can never approve data that changed
    after it was read."""
    stmt = select(EquipmentModel).where(
        EquipmentModel.id == model_id, EquipmentModel.organization_id == org_id
    )
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    m = db.scalar(stmt)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Equipment model not found.")
    return m


def _cert_or_404(db: Session, model: EquipmentModel, cert_id: uuid.UUID) -> EquipmentCertification:
    c = db.scalar(
        select(EquipmentCertification).where(
            EquipmentCertification.id == cert_id,
            EquipmentCertification.equipment_model_id == model.id,
            EquipmentCertification.organization_id == model.organization_id,
        )
    )
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Certification not found.")
    return c


def _specs(equipment_type: EquipmentType, data: dict[str, Any]) -> dict[str, Any]:
    try:
        return validate_specifications(equipment_type, data)
    except ValueError as exc:
        # pydantic.ValidationError is a ValueError; keep its readable message.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(wanted)))
    }


def _filenames(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = db.execute(
        select(StoredFile.id, StoredFile.original_filename).where(StoredFile.id.in_(wanted))
    )
    return {row.id: row.original_filename for row in rows}


def _summary(m: EquipmentModel, manufacturer: EquipmentManufacturer) -> ModelSummary:
    return ModelSummary(
        id=m.id,
        manufacturer=ManufacturerOut.model_validate(manufacturer),
        equipment_type=m.equipment_type,
        model_number=m.model_number,
        datasheet_revision=m.datasheet_revision,
        has_datasheet=m.datasheet_file_id is not None,
        verification_status=m.verification_status,
        missing_fields=missing_fields(m.equipment_type, m.specifications),
        archived=m.archived_at is not None,
        updated_at=m.updated_at,
    )


def _cert_out(
    c: EquipmentCertification, people: dict[uuid.UUID, PersonRef], names: dict[uuid.UUID, str]
) -> CertificationOut:
    return CertificationOut(
        id=c.id,
        scheme_or_standard=c.scheme_or_standard,
        certificate_number=c.certificate_number,
        issuer=c.issuer,
        valid_from=c.valid_from,
        valid_to=c.valid_to,
        evidence_file_id=c.evidence_file_id,
        evidence_filename=names.get(c.evidence_file_id) if c.evidence_file_id else None,
        status=c.status,
        expired=c.valid_to is not None and c.valid_to < utcnow().date(),
        review_note=c.review_note,
        reviewed_by=people.get(c.reviewed_by) if c.reviewed_by else None,
        reviewed_at=c.reviewed_at,
    )


def model_detail(db: Session, m: EquipmentModel) -> ModelOut:
    db.refresh(m)
    manufacturer = db.get(EquipmentManufacturer, m.manufacturer_id)
    assert manufacturer is not None  # noqa: S101 - FK guarantees it
    certs = db.scalars(
        select(EquipmentCertification)
        .where(
            EquipmentCertification.equipment_model_id == m.id,
            EquipmentCertification.organization_id == m.organization_id,
        )
        .order_by(EquipmentCertification.created_at, EquipmentCertification.id)
    ).all()
    people = _people(db, {m.verified_by, m.created_by, *(c.reviewed_by for c in certs)})
    names = _filenames(db, {m.datasheet_file_id, *(c.evidence_file_id for c in certs)})
    base = _summary(m, manufacturer)
    return ModelOut(
        **base.model_dump(),
        valid_from=m.valid_from,
        valid_to=m.valid_to,
        specifications=m.specifications,
        notes=m.notes,
        datasheet_file_id=m.datasheet_file_id,
        datasheet_filename=names.get(m.datasheet_file_id) if m.datasheet_file_id else None,
        verification_note=m.verification_note,
        verified_by=people.get(m.verified_by) if m.verified_by else None,
        verified_at=m.verified_at,
        certifications=[_cert_out(c, people, names) for c in certs],
        created_by=people.get(m.created_by) if m.created_by else None,
        created_at=m.created_at,
    )


def _reset_verification(m: EquipmentModel) -> bool:
    if m.verification_status == VerificationStatus.UNVERIFIED:
        return False
    m.verification_status = VerificationStatus.UNVERIFIED
    m.verified_by = None
    m.verified_at = None
    m.verification_note = None
    return True


def _audit(
    db: Session, ctx: OrgContext, event: str, target: uuid.UUID, request: Request, **details: Any
) -> None:
    audit.record(
        db,
        event,
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="equipment",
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


# ---- manufacturers ------------------------------------------------------------------------


@router.get("/manufacturers", response_model=list[ManufacturerOut])
def list_manufacturers(
    ctx: CanRead, db: DbSession, include_archived: bool = False
) -> list[ManufacturerOut]:
    stmt = select(EquipmentManufacturer).where(
        EquipmentManufacturer.organization_id == ctx.organization.id
    )
    if not include_archived:
        stmt = stmt.where(EquipmentManufacturer.status == ManufacturerStatus.ACTIVE)
    return [
        ManufacturerOut.model_validate(m)
        for m in db.scalars(stmt.order_by(EquipmentManufacturer.name))
    ]


@router.post("/manufacturers", response_model=ManufacturerOut, status_code=status.HTTP_201_CREATED)
def create_manufacturer(
    body: ManufacturerIn, request: Request, ctx: CanManage, db: DbSession
) -> ManufacturerOut:
    m = EquipmentManufacturer(
        organization_id=ctx.organization.id, created_by=ctx.user.id, **body.model_dump()
    )
    db.add(m)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That manufacturer already exists.") from exc
    _audit(db, ctx, "equipment.manufacturer_created", m.id, request, name=m.name)
    db.commit()
    db.refresh(m)
    return ManufacturerOut.model_validate(m)


@router.patch("/manufacturers/{manufacturer_id}", response_model=ManufacturerOut)
def update_manufacturer(
    manufacturer_id: uuid.UUID,
    body: ManufacturerUpdate,
    request: Request,
    ctx: CanManage,
    db: DbSession,
) -> ManufacturerOut:
    m = _manufacturer_or_404(db, ctx.organization.id, manufacturer_id)
    changes = body.model_dump(exclude_unset=True)
    for key in ("name", "status"):
        if changes.get(key) is None:
            changes.pop(key, None)
    for key, value in changes.items():
        setattr(m, key, value)
    if changes:
        _audit(db, ctx, "equipment.manufacturer_updated", m.id, request, fields=sorted(changes))
    _commit_unique(db, "That manufacturer already exists.")
    db.refresh(m)
    return ManufacturerOut.model_validate(m)


# ---- models -------------------------------------------------------------------------------


@router.get("/models", response_model=list[ModelSummary])
def list_models(
    ctx: CanRead,
    db: DbSession,
    equipment_type: EquipmentType | None = None,
    manufacturer_id: uuid.UUID | None = None,
    verification_status: VerificationStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    include_archived: bool = False,
) -> list[ModelSummary]:
    stmt = (
        select(EquipmentModel, EquipmentManufacturer)
        .join(EquipmentManufacturer, EquipmentManufacturer.id == EquipmentModel.manufacturer_id)
        .where(EquipmentModel.organization_id == ctx.organization.id)
    )
    if equipment_type:
        stmt = stmt.where(EquipmentModel.equipment_type == equipment_type)
    if manufacturer_id:
        stmt = stmt.where(EquipmentModel.manufacturer_id == manufacturer_id)
    if verification_status:
        stmt = stmt.where(EquipmentModel.verification_status == verification_status)
    if not include_archived:
        stmt = stmt.where(EquipmentModel.archived_at.is_(None))
    if q:
        pattern = f"%{escape_like(q)}%"
        stmt = stmt.where(
            EquipmentModel.model_number.ilike(pattern, escape="\\")
            | EquipmentManufacturer.name.ilike(pattern, escape="\\")
        )
    rows = db.execute(
        stmt.order_by(EquipmentManufacturer.name, EquipmentModel.model_number).limit(500)
    ).all()
    return [_summary(m, mf) for m, mf in rows]


@router.post("/models", response_model=ModelOut, status_code=status.HTTP_201_CREATED)
def create_model(body: ModelIn, request: Request, ctx: CanManage, db: DbSession) -> ModelOut:
    _manufacturer_or_404(db, ctx.organization.id, body.manufacturer_id)
    m = EquipmentModel(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        manufacturer_id=body.manufacturer_id,
        equipment_type=body.equipment_type,
        model_number=body.model_number,
        datasheet_revision=body.datasheet_revision,
        valid_from=body.valid_from,
        valid_to=body.valid_to,
        specifications=_specs(body.equipment_type, body.specifications),
        notes=body.notes,
    )
    db.add(m)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This model with the same datasheet revision is already in the catalogue.",
        ) from exc
    _audit(db, ctx, "equipment.model_created", m.id, request, model_number=m.model_number)
    db.commit()
    return model_detail(db, m)


@router.get("/models/{model_id}", response_model=ModelOut)
def get_model(model_id: uuid.UUID, ctx: CanRead, db: DbSession) -> ModelOut:
    return model_detail(db, get_model_or_404(db, ctx.organization.id, model_id))


@router.patch("/models/{model_id}", response_model=ModelOut)
def update_model(
    model_id: uuid.UUID, body: ModelUpdate, request: Request, ctx: CanManage, db: DbSession
) -> ModelOut:
    m = get_model_or_404(db, ctx.organization.id, model_id, for_update=True)
    changes = body.model_dump(exclude_unset=True)
    for key in ("model_number", "datasheet_revision", "specifications"):
        if key in changes and changes[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} cannot be empty.")
    if "specifications" in changes:
        changes["specifications"] = _specs(m.equipment_type, changes["specifications"])
    archived = changes.pop("archived", None)
    changed = [k for k, v in changes.items() if getattr(m, k) != v]
    for key in changed:
        setattr(m, key, changes[key])
    if archived is not None and archived != (m.archived_at is not None):
        m.archived_at = utcnow() if archived else None
        changed.append("archived")
    reset = bool(set(changed) & _VERIFICATION_SENSITIVE) and _reset_verification(m)
    if changed:
        _audit(
            db,
            ctx,
            "equipment.model_updated",
            m.id,
            request,
            fields=sorted(changed),
            verification_reset=reset,
        )
    _commit_unique(db, "This model with the same datasheet revision is already in the catalogue.")
    return model_detail(db, m)


@router.post(
    "/models/{model_id}/datasheet",
    response_model=ModelOut,
    dependencies=[Depends(check_upload_size)],
)
def upload_datasheet(
    model_id: uuid.UUID,
    request: Request,
    ctx: CanManage,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    limiter: RateLimiterDep,
    file: Annotated[UploadFile, File()],
    datasheet_revision: Annotated[str | None, Form(max_length=80)] = None,
) -> ModelOut:
    limiter.hit("upload", str(ctx.user.id), settings.rate_limit_upload_per_hour, 3600)
    m = get_model_or_404(db, ctx.organization.id, model_id, for_update=True)
    inspected = file_service.inspect_upload(file, settings.max_upload_bytes)
    previous = db.get(StoredFile, m.datasheet_file_id) if m.datasheet_file_id else None
    if previous is not None and previous.superseded_by_file_id is not None:
        previous = None
    stored = file_service.store_upload(
        db,
        storage,
        organization_id=ctx.organization.id,
        project_id=None,
        actor_id=ctx.user.id,
        upload=inspected,
        category=FileCategory.EQUIPMENT_DATASHEET,
        description=f"Datasheet for {m.model_number}",
        previous=previous,
    )
    try:
        m.datasheet_file_id = stored.id
        if datasheet_revision is not None:
            m.datasheet_revision = datasheet_revision.strip()
        reset = _reset_verification(m)
        _audit(
            db,
            ctx,
            "equipment.datasheet_uploaded",
            m.id,
            request,
            file_id=str(stored.id),
            sha256=stored.sha256,
            verification_reset=reset,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        storage.delete(stored.storage_key)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This model with the same datasheet revision is already in the catalogue.",
        ) from exc
    except Exception:
        db.rollback()
        storage.delete(stored.storage_key)
        raise
    return model_detail(db, m)


@router.post("/models/{model_id}/verification", response_model=ModelOut)
def verify_model(
    model_id: uuid.UUID, body: VerifyRequest, request: Request, ctx: CanVerify, db: DbSession
) -> ModelOut:
    m = get_model_or_404(db, ctx.organization.id, model_id, for_update=True)
    if body.decision == "verified" and m.datasheet_file_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Attach the manufacturer's datasheet before marking the ratings as verified.",
        )
    m.verification_status = VerificationStatus(body.decision)
    m.verification_note = body.note
    m.verified_by = ctx.user.id
    m.verified_at = utcnow()
    _audit(db, ctx, f"equipment.model_{body.decision}", m.id, request, note=body.note)
    db.commit()
    return model_detail(db, m)


# ---- certifications -----------------------------------------------------------------------


@router.post(
    "/models/{model_id}/certifications",
    response_model=ModelOut,
    status_code=status.HTTP_201_CREATED,
)
def add_certification(
    model_id: uuid.UUID, body: CertificationIn, request: Request, ctx: CanManage, db: DbSession
) -> ModelOut:
    m = get_model_or_404(db, ctx.organization.id, model_id, for_update=True)
    if body.valid_from and body.valid_to and body.valid_from > body.valid_to:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "valid_from must be on or before valid_to."
        )
    c = EquipmentCertification(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        equipment_model_id=m.id,
        **body.model_dump(),
    )
    db.add(c)
    db.flush()
    _audit(db, ctx, "equipment.certification_added", m.id, request, certification_id=str(c.id))
    db.commit()
    return model_detail(db, m)


@router.post(
    "/models/{model_id}/certifications/{cert_id}/evidence",
    response_model=ModelOut,
    dependencies=[Depends(check_upload_size)],
)
def upload_certificate_evidence(
    model_id: uuid.UUID,
    cert_id: uuid.UUID,
    request: Request,
    ctx: CanManage,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    limiter: RateLimiterDep,
    file: Annotated[UploadFile, File()],
) -> ModelOut:
    limiter.hit("upload", str(ctx.user.id), settings.rate_limit_upload_per_hour, 3600)
    m = get_model_or_404(db, ctx.organization.id, model_id, for_update=True)
    c = _cert_or_404(db, m, cert_id)
    inspected = file_service.inspect_upload(file, settings.max_upload_bytes)
    stored = file_service.store_upload(
        db,
        storage,
        organization_id=ctx.organization.id,
        project_id=None,
        actor_id=ctx.user.id,
        upload=inspected,
        category=FileCategory.CERTIFICATE_EVIDENCE,
        description=f"Evidence for {c.scheme_or_standard}",
    )
    try:
        c.evidence_file_id = stored.id
        if c.status != VerificationStatus.UNVERIFIED:
            c.status = VerificationStatus.UNVERIFIED
            c.reviewed_by = None
            c.reviewed_at = None
            c.review_note = None
        _audit(
            db,
            ctx,
            "equipment.certification_evidence_uploaded",
            m.id,
            request,
            certification_id=str(c.id),
            file_id=str(stored.id),
        )
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(stored.storage_key)
        raise
    return model_detail(db, m)


@router.post("/models/{model_id}/certifications/{cert_id}/review", response_model=ModelOut)
def review_certification(
    model_id: uuid.UUID,
    cert_id: uuid.UUID,
    body: VerifyRequest,
    request: Request,
    ctx: CanVerify,
    db: DbSession,
) -> ModelOut:
    m = get_model_or_404(db, ctx.organization.id, model_id, for_update=True)
    c = _cert_or_404(db, m, cert_id)
    if body.decision == "verified" and c.evidence_file_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Attach the certificate evidence before verifying it."
        )
    c.status = VerificationStatus(body.decision)
    c.review_note = body.note
    c.reviewed_by = ctx.user.id
    c.reviewed_at = utcnow()
    _audit(
        db,
        ctx,
        f"equipment.certification_{body.decision}",
        m.id,
        request,
        certification_id=str(c.id),
    )
    db.commit()
    return model_detail(db, m)


# ---- organisation-level file download -----------------------------------------------------


@router.get("/files/{file_id}/download")
def download_catalogue_file(
    file_id: uuid.UUID,
    request: Request,
    ctx: CanRead,
    db: DbSession,
    storage: StorageDep,
) -> StreamingResponse:
    stored = db.scalar(
        select(StoredFile).where(
            StoredFile.id == file_id,
            StoredFile.organization_id == ctx.organization.id,
            StoredFile.project_id.is_(None),
        )
    )
    if stored is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    audit.record(
        db,
        "file.downloaded",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="file",
        target_id=stored.id,
        details={"filename": stored.original_filename, "scope": "catalogue"},
        ip_address=client_ip(request),
    )
    db.commit()
    return file_service.download_response(storage, stored)
