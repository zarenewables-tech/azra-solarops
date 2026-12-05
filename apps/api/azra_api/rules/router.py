"""Standards register and rule-pack endpoints (blueprint 21.3, APP-33).

- ``/rules/...`` — any signed-in user reads the catalogue, the source register and
  published (or retired) packs. Drafts are visible to platform admins only.
- ``/admin/...`` — platform admins write sources and packs. Publishing needs a passing gate
  and an approval by a platform admin other than the one who submitted the pack.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.core.clock import utcnow
from azra_api.core.http import client_ip
from azra_api.identity.deps import AuthenticatedUser, CurrentUser, DbSession, PlatformAdmin
from azra_api.rules import service
from azra_api.rules.models import (
    JurisdictionProfile,
    PackStatus,
    ProfileStatus,
    RulePack,
    RulePackRule,
    SourceRegion,
    SourceStatus,
    StandardsSource,
)
from azra_api.rules.schemas import (
    CatalogueEntry,
    NewVersionIn,
    PackIn,
    PackOut,
    PackSummary,
    PackUpdate,
    ProfileFields,
    ProfileIn,
    ProfileOut,
    ProfileSummary,
    ReviewIn,
    RuleIn,
    SourceIn,
    SourceOut,
    SourceUpdate,
    SourceVerify,
)
from calculation_engine.rules import CATALOGUE

rules_router = APIRouter(prefix="/rules", tags=["rules"])
admin_router = APIRouter(prefix="/admin", tags=["rules admin"])


def _audit(
    db: Session,
    who: CurrentUser,
    event: str,
    target_type: str,
    target: uuid.UUID,
    request: Request,
    **details: Any,
) -> None:
    audit.record(
        db,
        event,
        actor_user_id=who.user.id,
        target_type=target_type,
        target_id=target,
        details=details,
        ip_address=client_ip(request),
    )


def _commit(db: Session, conflict: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc


# ---- read (any signed-in user) -------------------------------------------------------------


@rules_router.get("/catalogue", response_model=list[CatalogueEntry])
def catalogue(_: AuthenticatedUser) -> list[CatalogueEntry]:
    return [
        CatalogueEntry(
            key=spec.key,
            title=spec.title,
            module_key=spec.module_key,
            description=spec.description,
            parameters_schema=spec.params_model.model_json_schema(),
            test_input_schema=spec.case_input_model.model_json_schema(),
            test_output_keys=list(spec.case_output_keys),
        )
        for spec in CATALOGUE.values()
    ]


@rules_router.get("/sources", response_model=list[SourceOut])
def list_sources(
    _: AuthenticatedUser, db: DbSession, region: SourceRegion | None = None
) -> list[SourceOut]:
    return service.list_sources(db, region.value if region else None)


@rules_router.get("/packs", response_model=list[PackSummary])
def list_packs(
    current: AuthenticatedUser,
    db: DbSession,
    country: Annotated[Literal["IN", "US"] | None, Query()] = None,
    status_filter: Annotated[PackStatus | None, Query(alias="status")] = None,
) -> list[PackSummary]:
    return service.list_packs(
        db, admin=current.user.is_platform_admin, country=country, status_filter=status_filter
    )


@rules_router.get("/packs/{pack_id}", response_model=PackOut)
def get_pack(pack_id: uuid.UUID, current: AuthenticatedUser, db: DbSession) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=current.user.is_platform_admin)
    return service.detail(db, pack)


@rules_router.get("/jurisdictions", response_model=list[ProfileSummary])
def list_profiles(
    current: AuthenticatedUser,
    db: DbSession,
    country: Annotated[Literal["IN", "US"] | None, Query()] = None,
    status_filter: Annotated[ProfileStatus | None, Query(alias="status")] = None,
) -> list[ProfileSummary]:
    return service.list_profiles(
        db, admin=current.user.is_platform_admin, country=country, status_filter=status_filter
    )


@rules_router.get("/jurisdictions/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: uuid.UUID, current: AuthenticatedUser, db: DbSession) -> ProfileOut:
    profile = service.get_profile_or_404(db, profile_id, admin=current.user.is_platform_admin)
    return service.profile_detail(db, profile)


# ---- standards sources (platform admin) ----------------------------------------------------

_DUPLICATE_SOURCE = "A source with this publisher, document id and edition already exists."


def _source_out(db: Session, src: StandardsSource) -> SourceOut:
    db.refresh(src)
    return service.source_out(src, service.people(db, {src.verified_by}))


@admin_router.post(
    "/standards-sources", response_model=SourceOut, status_code=status.HTTP_201_CREATED
)
def create_source(
    body: SourceIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> SourceOut:
    data = body.model_dump()
    data["source_url"] = str(body.source_url) if body.source_url else None
    src = StandardsSource(created_by=admin.user.id, **data)
    db.add(src)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_SOURCE) from exc
    _audit(db, admin, "standards_source.created", "standards_source", src.id, request)
    _commit(db, _DUPLICATE_SOURCE)
    return _source_out(db, src)


@admin_router.patch("/standards-sources/{source_id}", response_model=SourceOut)
def update_source(
    source_id: uuid.UUID, body: SourceUpdate, request: Request, admin: PlatformAdmin, db: DbSession
) -> SourceOut:
    src = service.get_source_or_404(db, source_id)
    if src.status != SourceStatus.REGISTERED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This source is {src.status.value}. Set it back to registered (with a reason)"
            " before editing it.",
        )
    changes = body.model_dump(exclude_unset=True)
    if "source_url" in changes:
        changes["source_url"] = str(body.source_url) if body.source_url else None
    for key, value in changes.items():
        if value is None and key not in ("source_url", "access_date"):
            continue
        setattr(src, key, value)
    _audit(
        db, admin, "standards_source.updated", "standards_source", src.id, request,
        fields=sorted(changes),
    )  # fmt: skip
    _commit(db, _DUPLICATE_SOURCE)
    return _source_out(db, src)


@admin_router.post("/standards-sources/{source_id}/status", response_model=SourceOut)
def set_source_status(
    source_id: uuid.UUID, body: SourceVerify, request: Request, admin: PlatformAdmin, db: DbSession
) -> SourceOut:
    """Verify (edition, amendments and access confirmed), supersede, or reopen a source."""
    src = service.get_source_or_404(db, source_id)
    if body.status == SourceStatus.REGISTERED and service.cited_by_issued_pack(db, src):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A pack under review, published or retired cites this source, so its metadata"
            " cannot change. Register the new edition as a separate source.",
        )
    src.status = body.status
    src.verification_note = body.note
    if body.status == SourceStatus.VERIFIED:
        src.verified_by = admin.user.id
        src.verified_at = utcnow()
    elif body.status == SourceStatus.REGISTERED:
        src.verified_by = None
        src.verified_at = None
    _audit(
        db, admin, "standards_source.status_changed", "standards_source", src.id, request,
        status=body.status.value, note=body.note,
    )  # fmt: skip
    db.commit()
    return _source_out(db, src)


# ---- rule packs (platform admin) -----------------------------------------------------------

_DUPLICATE_VERSION = "This pack already has that version."


def _pack_audit(
    db: Session, admin: CurrentUser, event: str, pack: RulePack, request: Request, **extra: Any
) -> None:
    _audit(
        db, admin, event, "rule_pack", pack.id, request,
        pack_key=pack.pack_key, version=pack.version, **extra,
    )  # fmt: skip


@admin_router.post("/rule-packs", response_model=PackOut, status_code=status.HTTP_201_CREATED)
def create_pack(body: PackIn, request: Request, admin: PlatformAdmin, db: DbSession) -> PackOut:
    pack = RulePack(created_by=admin.user.id, status=PackStatus.DRAFT, **body.model_dump())
    db.add(pack)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_VERSION) from exc
    _pack_audit(db, admin, "rule_pack.created", pack, request)
    db.commit()
    return service.detail(db, pack)


@admin_router.patch("/rule-packs/{pack_id}", response_model=PackOut)
def update_pack(
    pack_id: uuid.UUID, body: PackUpdate, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    service.require_draft(pack)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is None and key not in ("effective_from", "effective_to"):
            continue
        setattr(pack, key, value)
    if pack.effective_from and pack.effective_to and pack.effective_to <= pack.effective_from:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The effective-to date must be after the effective-from date.",
        )
    _pack_audit(db, admin, "rule_pack.updated", pack, request, fields=sorted(changes))
    db.commit()
    return service.detail(db, pack)


@admin_router.delete("/rule-packs/{pack_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(
    pack_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> Response:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    service.require_draft(pack)
    _pack_audit(db, admin, "rule_pack.draft_deleted", pack, request)
    db.delete(pack)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _rule_fields(db: Session, body: RuleIn) -> dict[str, Any]:
    if body.source_id is not None:
        service.get_source_or_404(db, body.source_id)
    data = body.model_dump(mode="json")
    data["source_id"] = body.source_id
    return data


@admin_router.post("/rule-packs/{pack_id}/rules", response_model=PackOut)
def add_rule(
    pack_id: uuid.UUID, body: RuleIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    service.require_draft(pack)
    rule = RulePackRule(rule_pack_id=pack.id, created_by=admin.user.id, **_rule_fields(db, body))
    db.add(rule)
    db.flush()
    _pack_audit(db, admin, "rule_pack.rule_added", pack, request, rule_key=body.rule_key.value)
    db.commit()
    return service.detail(db, pack)


def _rule_or_404(db: Session, pack: RulePack, rule_id: uuid.UUID) -> RulePackRule:
    rule = db.get(RulePackRule, rule_id)
    if rule is None or rule.rule_pack_id != pack.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    return rule


@admin_router.put("/rule-packs/{pack_id}/rules/{rule_id}", response_model=PackOut)
def replace_rule(
    pack_id: uuid.UUID,
    rule_id: uuid.UUID,
    body: RuleIn,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    service.require_draft(pack)
    rule = _rule_or_404(db, pack, rule_id)
    for key, value in _rule_fields(db, body).items():
        setattr(rule, key, value)
    _pack_audit(db, admin, "rule_pack.rule_updated", pack, request, rule_key=body.rule_key.value)
    db.commit()
    return service.detail(db, pack)


@admin_router.delete("/rule-packs/{pack_id}/rules/{rule_id}", response_model=PackOut)
def delete_rule(
    pack_id: uuid.UUID, rule_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    service.require_draft(pack)
    rule = _rule_or_404(db, pack, rule_id)
    _pack_audit(db, admin, "rule_pack.rule_deleted", pack, request, rule_key=rule.rule_key)
    db.delete(rule)
    db.commit()
    return service.detail(db, pack)


@admin_router.post("/rule-packs/{pack_id}/submit", response_model=PackOut)
def submit_for_review(
    pack_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    service.require_draft(pack)
    service.check_publishable(db, pack)
    pack.status = PackStatus.IN_REVIEW
    pack.submitted_by = admin.user.id
    pack.submitted_at = utcnow()
    _pack_audit(db, admin, "rule_pack.submitted", pack, request)
    db.commit()
    return service.detail(db, pack)


def _require_in_review(pack: RulePack) -> None:
    if pack.status != PackStatus.IN_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, "This rule pack is not waiting for review.")


@admin_router.post("/rule-packs/{pack_id}/approve", response_model=PackOut)
def approve(
    pack_id: uuid.UUID, body: ReviewIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    """Publish after an independent review. The reviewer cannot be the submitter."""
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    _require_in_review(pack)
    if pack.submitted_by == admin.user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A different platform administrator must review and approve this rule pack.",
        )
    draft = service.check_publishable(db, pack)  # sources may have changed since submission
    service.freeze(pack, draft)
    pack.status = PackStatus.PUBLISHED
    pack.approved_by = admin.user.id
    pack.approved_at = utcnow()
    pack.review_note = body.note
    _pack_audit(
        db, admin, "rule_pack.published", pack, request,
        content_sha256=pack.content_sha256, note=body.note,
    )  # fmt: skip
    db.commit()
    return service.detail(db, pack)


@admin_router.post("/rule-packs/{pack_id}/reject", response_model=PackOut)
def reject(
    pack_id: uuid.UUID, body: ReviewIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    _require_in_review(pack)
    pack.status = PackStatus.DRAFT
    pack.review_note = body.note
    pack.submitted_by = None
    pack.submitted_at = None
    _pack_audit(db, admin, "rule_pack.returned_to_draft", pack, request, note=body.note)
    db.commit()
    return service.detail(db, pack)


@admin_router.post("/rule-packs/{pack_id}/retire", response_model=PackOut)
def retire(
    pack_id: uuid.UUID, body: ReviewIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    """Stop new selections and runs with this pack. Earlier runs keep their snapshot."""
    pack = service.get_pack_or_404(db, pack_id, admin=True)
    if pack.status != PackStatus.PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a published rule pack can be retired.")
    pack.status = PackStatus.RETIRED
    pack.retired_by = admin.user.id
    pack.retired_at = utcnow()
    _pack_audit(db, admin, "rule_pack.retired", pack, request, note=body.note)
    db.commit()
    return service.detail(db, pack)


@admin_router.post(
    "/rule-packs/{pack_id}/new-version", response_model=PackOut, status_code=status.HTTP_201_CREATED
)
def new_version(
    pack_id: uuid.UUID, body: NewVersionIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> PackOut:
    """Copy a published or retired pack into a new draft version (blueprint 35: a source
    change makes a new version; the old one is never overwritten)."""
    old = service.get_pack_or_404(db, pack_id, admin=True)
    if old.status not in (PackStatus.PUBLISHED, PackStatus.RETIRED):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Edit the draft directly; only issued packs are copied."
        )
    pack = RulePack(
        pack_key=old.pack_key,
        name=old.name,
        version=body.version,
        country_code=old.country_code,
        scope=old.scope,
        jurisdiction_level=old.jurisdiction_level,
        jurisdiction_key=old.jurisdiction_key,
        effective_from=None,
        effective_to=None,
        change_summary=body.change_summary,
        status=PackStatus.DRAFT,
        previous_version_id=old.id,
        created_by=admin.user.id,
    )
    db.add(pack)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_VERSION) from exc
    for rule in service.rules_of(db, old):
        db.add(
            RulePackRule(
                rule_pack_id=pack.id,
                created_by=admin.user.id,
                rule_key=rule.rule_key,
                rule_description=rule.rule_description,
                parameters=rule.parameters,
                source_id=rule.source_id,
                source_clause_reference=rule.source_clause_reference,
                test_cases=rule.test_cases,
                test_case_reference=rule.test_case_reference,
            )
        )
    _pack_audit(db, admin, "rule_pack.version_created", pack, request, from_version=old.version)
    db.commit()
    return service.detail(db, pack)


# ---- jurisdiction profiles (platform admin) ------------------------------------------------

_DUPLICATE_PROFILE = "This profile already has that version."
_DATE_FIELDS = ("review_due_at", "recommended_rule_pack_id")


def _profile_audit(
    db: Session,
    admin: CurrentUser,
    event: str,
    profile: JurisdictionProfile,
    request: Request,
    **extra: Any,
) -> None:
    _audit(
        db, admin, event, "jurisdiction_profile", profile.id, request,
        profile_key=profile.profile_key, version=profile.profile_version, **extra,
    )  # fmt: skip


def _apply_fields(db: Session, profile: JurisdictionProfile, body: ProfileFields) -> list[str]:
    changes = body.model_dump(mode="json", exclude_unset=True)
    if "recommended_rule_pack_id" in changes and body.recommended_rule_pack_id is not None:
        pack = service.get_pack_or_404(db, body.recommended_rule_pack_id, admin=True)
        if pack.country_code != profile.country_code:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The recommended rule pack must be for the same country.",
            )
        changes["recommended_rule_pack_id"] = pack.id
    if "review_due_at" in changes:
        changes["review_due_at"] = body.review_due_at
    for key, value in changes.items():
        if value is None and key not in _DATE_FIELDS:
            continue
        setattr(profile, key, value)
    return sorted(changes)


@admin_router.post(
    "/jurisdiction-profiles", response_model=ProfileOut, status_code=status.HTTP_201_CREATED
)
def create_profile(
    body: ProfileIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> ProfileOut:
    profile = JurisdictionProfile(
        profile_key=body.profile_key,
        profile_version=body.profile_version,
        name=body.name,
        country_code=body.country_code,
        jurisdiction_level=body.jurisdiction_level,
        status=ProfileStatus.DRAFT,
        created_by=admin.user.id,
    )
    _apply_fields(db, profile, body)
    db.add(profile)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_PROFILE) from exc
    _profile_audit(db, admin, "jurisdiction_profile.created", profile, request)
    db.commit()
    return service.profile_detail(db, profile)


@admin_router.patch("/jurisdiction-profiles/{profile_id}", response_model=ProfileOut)
def update_profile(
    profile_id: uuid.UUID,
    body: ProfileFields,
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
) -> ProfileOut:
    profile = service.get_profile_or_404(db, profile_id, admin=True)
    service.require_profile_draft(profile)
    fields = _apply_fields(db, profile, body)
    _profile_audit(db, admin, "jurisdiction_profile.updated", profile, request, fields=fields)
    db.commit()
    return service.profile_detail(db, profile)


@admin_router.delete("/jurisdiction-profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile_draft(
    profile_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> Response:
    profile = service.get_profile_or_404(db, profile_id, admin=True)
    service.require_profile_draft(profile)
    _profile_audit(db, admin, "jurisdiction_profile.draft_deleted", profile, request)
    db.delete(profile)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.post("/jurisdiction-profiles/{profile_id}/submit", response_model=ProfileOut)
def submit_profile(
    profile_id: uuid.UUID, request: Request, admin: PlatformAdmin, db: DbSession
) -> ProfileOut:
    profile = service.get_profile_or_404(db, profile_id, admin=True)
    service.require_profile_draft(profile)
    service.check_reviewable(profile)
    profile.status = ProfileStatus.IN_REVIEW
    profile.submitted_by = admin.user.id
    profile.submitted_at = utcnow()
    _profile_audit(db, admin, "jurisdiction_profile.submitted", profile, request)
    db.commit()
    return service.profile_detail(db, profile)


def _require_profile_in_review(profile: JurisdictionProfile) -> None:
    if profile.status != ProfileStatus.IN_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, "This profile is not waiting for review.")


@admin_router.post("/jurisdiction-profiles/{profile_id}/verify", response_model=ProfileOut)
def verify_profile(
    profile_id: uuid.UUID, body: ReviewIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> ProfileOut:
    """A competent reviewer, other than the submitter, confirms the evidence (blueprint 5.5)."""
    profile = service.get_profile_or_404(db, profile_id, admin=True)
    _require_profile_in_review(profile)
    if profile.submitted_by == admin.user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A different platform administrator must review and verify this profile.",
        )
    service.check_reviewable(profile)
    profile.status = ProfileStatus.VERIFIED
    profile.verified_by = admin.user.id
    profile.verified_at = utcnow()
    profile.review_note = body.note
    _profile_audit(db, admin, "jurisdiction_profile.verified", profile, request, note=body.note)
    db.commit()
    return service.profile_detail(db, profile)


@admin_router.post("/jurisdiction-profiles/{profile_id}/reject", response_model=ProfileOut)
def reject_profile(
    profile_id: uuid.UUID, body: ReviewIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> ProfileOut:
    profile = service.get_profile_or_404(db, profile_id, admin=True)
    _require_profile_in_review(profile)
    profile.status = ProfileStatus.DRAFT
    profile.review_note = body.note
    profile.submitted_by = None
    profile.submitted_at = None
    _profile_audit(db, admin, "jurisdiction_profile.returned_to_draft", profile, request)
    db.commit()
    return service.profile_detail(db, profile)


@admin_router.post("/jurisdiction-profiles/{profile_id}/withdraw", response_model=ProfileOut)
def withdraw_profile(
    profile_id: uuid.UUID, body: ReviewIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> ProfileOut:
    """Projects that use a withdrawn profile show their jurisdiction as expired."""
    profile = service.get_profile_or_404(db, profile_id, admin=True)
    if profile.status != ProfileStatus.VERIFIED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a verified profile can be withdrawn.")
    profile.status = ProfileStatus.WITHDRAWN
    profile.withdrawn_by = admin.user.id
    profile.withdrawn_at = utcnow()
    _profile_audit(db, admin, "jurisdiction_profile.withdrawn", profile, request, note=body.note)
    db.commit()
    return service.profile_detail(db, profile)


@admin_router.post(
    "/jurisdiction-profiles/{profile_id}/new-version",
    response_model=ProfileOut,
    status_code=status.HTTP_201_CREATED,
)
def new_profile_version(
    profile_id: uuid.UUID, body: NewVersionIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> ProfileOut:
    old = service.get_profile_or_404(db, profile_id, admin=True)
    if old.status not in (ProfileStatus.VERIFIED, ProfileStatus.WITHDRAWN):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Edit the draft directly; only verified profiles are copied."
        )
    profile = JurisdictionProfile(
        profile_key=old.profile_key,
        profile_version=body.version,
        name=old.name,
        country_code=old.country_code,
        jurisdiction_level=old.jurisdiction_level,
        state_region=old.state_region,
        county_city=old.county_city,
        authority_name=old.authority_name,
        utility_name=old.utility_name,
        regulator_name=old.regulator_name,
        code_editions=old.code_editions,
        checklist_items=old.checklist_items,
        evidence=old.evidence,
        notes=old.notes,
        recommended_rule_pack_id=old.recommended_rule_pack_id,
        change_summary=body.change_summary,
        review_due_at=None,
        status=ProfileStatus.DRAFT,
        previous_version_id=old.id,
        created_by=admin.user.id,
    )
    db.add(profile)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, _DUPLICATE_PROFILE) from exc
    _profile_audit(
        db, admin, "jurisdiction_profile.version_created", profile, request,
        from_version=old.profile_version,
    )  # fmt: skip
    db.commit()
    return service.profile_detail(db, profile)
