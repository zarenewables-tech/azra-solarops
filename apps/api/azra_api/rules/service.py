"""Standards register and rule-pack logic shared by the routers, projects and calculations."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.core.clock import utcnow
from azra_api.identity.models import User
from azra_api.projects.models import Project, ProjectAuthorityProfile
from azra_api.rules.models import (
    JurisdictionProfile,
    PackStatus,
    ProfileStatus,
    RulePack,
    RulePackRule,
    SourceStatus,
    StandardsSource,
)
from azra_api.rules.schemas import (
    CaseResultOut,
    PackOut,
    PackSummary,
    PersonRef,
    ProfileOut,
    ProfileSummary,
    RuleOut,
    SourceOut,
)
from calculation_engine.rules import CATALOGUE, RuleKey
from rules_engine import packs as gate
from rules_engine import profiles as profile_gate

USABLE = (PackStatus.PUBLISHED,)


def people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(wanted)))
    }


# ---- sources ------------------------------------------------------------------------------


def source_label(src: StandardsSource) -> str:
    label = f"{src.publisher} — {src.document_id}" + (f", {src.edition}" if src.edition else "")
    if src.amendment:
        label += f" ({src.amendment})"
    return label


def source_out(src: StandardsSource, who: dict[uuid.UUID, PersonRef]) -> SourceOut:
    return SourceOut(
        id=src.id,
        region=src.region,
        publisher=src.publisher,
        document_title=src.document_title,
        document_id=src.document_id,
        edition=src.edition,
        amendment=src.amendment,
        source_url=src.source_url,
        access_date=src.access_date,
        copyright_access_notes=src.copyright_access_notes,
        notes=src.notes,
        status=src.status,
        verified_by=who.get(src.verified_by) if src.verified_by else None,
        verified_at=src.verified_at,
        verification_note=src.verification_note,
        label=source_label(src),
        created_at=src.created_at,
        updated_at=src.updated_at,
    )


def cited_by_issued_pack(db: Session, src: StandardsSource) -> bool:
    """True when a pack that is no longer a draft cites ``src``. Its metadata is then part of
    that pack's frozen content and must not change."""
    return (
        db.scalar(
            select(func.count())
            .select_from(RulePackRule)
            .join(RulePack, RulePack.id == RulePackRule.rule_pack_id)
            .where(RulePackRule.source_id == src.id, RulePack.status != PackStatus.DRAFT)
        )
        or 0
    ) > 0


def get_source_or_404(db: Session, source_id: uuid.UUID) -> StandardsSource:
    src = db.get(StandardsSource, source_id)
    if src is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Standards source not found.")
    return src


def list_sources(db: Session, region: str | None = None) -> list[SourceOut]:
    query = select(StandardsSource).order_by(
        StandardsSource.region, StandardsSource.publisher, StandardsSource.document_id
    )
    if region:
        query = query.where(StandardsSource.region == region)
    rows = list(db.scalars(query))
    who = people(db, {s.verified_by for s in rows})
    return [source_out(s, who) for s in rows]


# ---- packs --------------------------------------------------------------------------------


def get_pack_or_404(db: Session, pack_id: uuid.UUID, *, admin: bool) -> RulePack:
    pack = db.get(RulePack, pack_id)
    if pack is None or (
        not admin and pack.status not in (PackStatus.PUBLISHED, PackStatus.RETIRED)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule pack not found.")
    return pack


def require_draft(pack: RulePack) -> None:
    if pack.status != PackStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This rule pack is {pack.status.value.replace('_', ' ')}; only a draft can change."
            " Create a new version instead.",
        )


def rules_of(db: Session, pack: RulePack) -> list[RulePackRule]:
    return list(
        db.scalars(
            select(RulePackRule)
            .where(RulePackRule.rule_pack_id == pack.id)
            .order_by(RulePackRule.rule_key, RulePackRule.created_at, RulePackRule.id)
        )
    )


def _sources_for(db: Session, rules: list[RulePackRule]) -> dict[uuid.UUID, StandardsSource]:
    ids = {r.source_id for r in rules if r.source_id}
    if not ids:
        return {}
    return {s.id: s for s in db.scalars(select(StandardsSource).where(StandardsSource.id.in_(ids)))}


def _draft_rule(rule: RulePackRule, sources: dict[uuid.UUID, StandardsSource]) -> gate.DraftRule:
    src = sources.get(rule.source_id) if rule.source_id else None
    return gate.DraftRule(
        rule_id=str(rule.id),
        rule_key=rule.rule_key,
        parameters=rule.parameters,
        source_verified=src is not None and src.status == SourceStatus.VERIFIED,
        source_label=source_label(src) if src else None,
        clause_reference=rule.source_clause_reference,
        test_cases=rule.test_cases,
    )


def draft_of(
    pack: RulePack, rules: list[RulePackRule], sources: dict[uuid.UUID, StandardsSource]
) -> gate.DraftPack:
    return gate.DraftPack(
        country_code=pack.country_code,
        effective_from=pack.effective_from,
        effective_to=pack.effective_to,
        rules=[_draft_rule(r, sources) for r in rules],
    )


def _title(rule_key: str) -> str:
    try:
        return CATALOGUE[RuleKey(rule_key)].title
    except ValueError:
        return rule_key


def _case_out(result: gate.CaseResult) -> CaseResultOut:
    return CaseResultOut(
        name=result.name,
        passed=result.passed,
        expected=result.expected,
        actual=result.actual,
        error=result.error,
    )


def summary(pack: RulePack, rule_count: int) -> PackSummary:
    return PackSummary(
        id=pack.id,
        pack_key=pack.pack_key,
        name=pack.name,
        version=pack.version,
        country_code=pack.country_code,
        scope=pack.scope,
        jurisdiction_level=pack.jurisdiction_level,
        jurisdiction_key=pack.jurisdiction_key,
        effective_from=pack.effective_from,
        effective_to=pack.effective_to,
        status=pack.status,
        rule_count=rule_count,
        approved_at=pack.approved_at,
        content_sha256=pack.content_sha256,
        label=f"{pack.name} v{pack.version}",
    )


def list_packs(
    db: Session, *, admin: bool, country: str | None, status_filter: PackStatus | None
) -> list[PackSummary]:
    counts = (
        select(RulePackRule.rule_pack_id, func.count().label("n"))
        .group_by(RulePackRule.rule_pack_id)
        .subquery()
    )
    query = (
        select(RulePack, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.rule_pack_id == RulePack.id)
        .order_by(RulePack.country_code, RulePack.pack_key, RulePack.created_at.desc())
    )
    if country:
        query = query.where(RulePack.country_code == country)
    if status_filter:
        query = query.where(RulePack.status == status_filter)
    if not admin:
        query = query.where(RulePack.status.in_([PackStatus.PUBLISHED, PackStatus.RETIRED]))
    return [summary(p, int(n)) for p, n in db.execute(query).all()]


def detail(db: Session, pack: RulePack) -> PackOut:
    db.refresh(pack)
    rules = rules_of(db, pack)
    sources = _sources_for(db, rules)
    who = people(
        db,
        {
            pack.created_by,
            pack.submitted_by,
            pack.approved_by,
            pack.retired_by,
            *(s.verified_by for s in sources.values()),
        },
    )
    draft = draft_of(pack, rules, sources)
    frozen = {
        str(item["rule_id"]): str(item["source"]) for item in (pack.content or {}).get("rules", [])
    }
    rule_outs = [
        RuleOut(
            id=r.id,
            rule_key=r.rule_key,
            title=_title(r.rule_key),
            rule_description=r.rule_description,
            parameters=r.parameters,
            source=source_out(sources[r.source_id], who)
            if r.source_id and r.source_id in sources
            else None,
            source_clause_reference=r.source_clause_reference,
            frozen_source=frozen.get(str(r.id)),
            test_cases=r.test_cases,
            test_case_reference=r.test_case_reference,
            test_results=[_case_out(c) for c in gate.run_cases(d)],
        )
        for r, d in zip(rules, draft.rules, strict=True)
    ]
    base = summary(pack, len(rules))
    return PackOut(
        **base.model_dump(),
        change_summary=pack.change_summary,
        previous_version_id=pack.previous_version_id,
        created_by=who.get(pack.created_by) if pack.created_by else None,
        submitted_by=who.get(pack.submitted_by) if pack.submitted_by else None,
        submitted_at=pack.submitted_at,
        approved_by=who.get(pack.approved_by) if pack.approved_by else None,
        review_note=pack.review_note,
        retired_by=who.get(pack.retired_by) if pack.retired_by else None,
        retired_at=pack.retired_at,
        rules=rule_outs,
        publish_problems=gate.publish_problems(draft)
        if pack.status in (PackStatus.DRAFT, PackStatus.IN_REVIEW)
        else [],
        test_report=pack.test_report,
        created_at=pack.created_at,
        updated_at=pack.updated_at,
    )


def check_publishable(db: Session, pack: RulePack) -> gate.DraftPack:
    rules = rules_of(db, pack)
    draft = draft_of(pack, rules, _sources_for(db, rules))
    problems = gate.publish_problems(draft)
    if problems:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "This rule pack cannot be published yet.", "problems": problems},
        )
    return draft


def freeze(pack: RulePack, draft: gate.DraftPack) -> None:
    """Record the exact calculation input and test evidence at approval."""
    content: dict[str, Any] = {
        "id": str(pack.id),
        "name": pack.name,
        "version": pack.version,
        "country_code": pack.country_code,
        "effective_from": pack.effective_from.isoformat() if pack.effective_from else None,
        "effective_to": pack.effective_to.isoformat() if pack.effective_to else None,
        "rules": [
            {
                "rule_id": d.rule_id,
                "rule_key": d.rule_key,
                "parameters": d.parameters,
                "source": f"{d.source_label} — {d.clause_reference}",
            }
            for d in draft.rules
        ],
    }
    pack.content = content
    pack.content_sha256 = gate.content_sha256(content)
    pack.test_report = [
        {
            "rule_id": d.rule_id,
            "rule_key": d.rule_key,
            "cases": [
                {"name": c.name, "passed": c.passed, "expected": c.expected, "actual": c.actual}
                for c in gate.run_cases(d)
            ],
        }
        for d in draft.rules
    ]


# ---- project selection --------------------------------------------------------------------


def reference_date(project: Project) -> date:
    """The date a pack must be effective on: the permit submission date if set, else today."""
    return project.permit_submission_date or utcnow().date()


def pack_problem(pack: RulePack, project: Project) -> str | None:
    """Why ``pack`` cannot be used for ``project`` now, or None."""
    if pack.status != PackStatus.PUBLISHED:
        return f"Rule pack {pack.name} v{pack.version} is {pack.status.value}; select another."
    if pack.country_code != project.country_code.value:
        return (
            f"Rule pack {pack.name} v{pack.version} is for {pack.country_code}; this project is"
            f" in {project.country_code.value}."
        )
    on = reference_date(project)
    if pack.effective_from is None or not gate.is_effective(
        pack.effective_from, pack.effective_to, on
    ):
        return (
            f"Rule pack {pack.name} v{pack.version} is not effective on {on.isoformat()}"
            " (the permit submission date, or today if none is set)."
        )
    return None


def selected_pack(db: Session, profile: ProjectAuthorityProfile) -> RulePack | None:
    return db.get(RulePack, profile.rule_pack_id) if profile.rule_pack_id else None


def calculation_input(pack: RulePack) -> dict[str, Any]:
    if pack.content is None or pack.content_sha256 is None:  # pragma: no cover - DB constraint
        msg = "A published pack always has frozen content."
        raise RuntimeError(msg)
    return {**pack.content, "content_sha256": pack.content_sha256}


# ---- jurisdiction profiles ----------------------------------------------------------------


def today() -> date:
    return utcnow().date()


def get_profile_or_404(db: Session, profile_id: uuid.UUID, *, admin: bool) -> JurisdictionProfile:
    profile = db.get(JurisdictionProfile, profile_id)
    if profile is None or (
        not admin and profile.status not in (ProfileStatus.VERIFIED, ProfileStatus.WITHDRAWN)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Jurisdiction profile not found.")
    return profile


def require_profile_draft(profile: JurisdictionProfile) -> None:
    if profile.status != ProfileStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This profile is {profile.status.value.replace('_', ' ')}; only a draft can change."
            " Create a new version instead.",
        )


def profile_current(profile: JurisdictionProfile) -> bool:
    return profile.status == ProfileStatus.VERIFIED and profile_gate.is_current(
        profile.review_due_at, today()
    )


def profile_summary(profile: JurisdictionProfile) -> ProfileSummary:
    return ProfileSummary(
        id=profile.id,
        profile_key=profile.profile_key,
        profile_version=profile.profile_version,
        name=profile.name,
        label=f"{profile.name} v{profile.profile_version}",
        country_code=profile.country_code,
        jurisdiction_level=profile.jurisdiction_level,
        state_region=profile.state_region,
        county_city=profile.county_city,
        authority_name=profile.authority_name,
        utility_name=profile.utility_name,
        status=profile.status,
        current=profile_current(profile),
        review_due_at=profile.review_due_at,
        verified_at=profile.verified_at,
    )


def draft_profile(profile: JurisdictionProfile) -> profile_gate.DraftProfile:
    return profile_gate.DraftProfile(
        country_code=profile.country_code,
        jurisdiction_level=profile.jurisdiction_level.value,
        state_region=profile.state_region,
        authority_name=profile.authority_name,
        utility_name=profile.utility_name,
        review_due_at=profile.review_due_at,
        code_editions=profile.code_editions,
        checklist_items=profile.checklist_items,
        evidence=profile.evidence,
    )


def check_reviewable(profile: JurisdictionProfile) -> None:
    problems = profile_gate.profile_problems(draft_profile(profile), today())
    if problems:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "This profile cannot go to review yet.", "problems": problems},
        )


def list_profiles(
    db: Session, *, admin: bool, country: str | None, status_filter: ProfileStatus | None
) -> list[ProfileSummary]:
    query = select(JurisdictionProfile).order_by(
        JurisdictionProfile.country_code,
        JurisdictionProfile.state_region,
        JurisdictionProfile.profile_key,
        JurisdictionProfile.created_at.desc(),
    )
    if country:
        query = query.where(JurisdictionProfile.country_code == country)
    if status_filter:
        query = query.where(JurisdictionProfile.status == status_filter)
    if not admin:
        query = query.where(
            JurisdictionProfile.status.in_([ProfileStatus.VERIFIED, ProfileStatus.WITHDRAWN])
        )
    return [profile_summary(p) for p in db.scalars(query)]


def profile_detail(db: Session, profile: JurisdictionProfile) -> ProfileOut:
    db.refresh(profile)
    who = people(
        db,
        {
            profile.created_by,
            profile.submitted_by,
            profile.verified_by,
            profile.withdrawn_by,
        },
    )
    pack = (
        db.get(RulePack, profile.recommended_rule_pack_id)
        if profile.recommended_rule_pack_id
        else None
    )
    return ProfileOut(
        **profile_summary(profile).model_dump(),
        regulator_name=profile.regulator_name,
        code_editions=profile.code_editions,
        checklist_items=profile.checklist_items,
        evidence=profile.evidence,
        notes=profile.notes,
        recommended_rule_pack=summary(pack, len(rules_of(db, pack))) if pack else None,
        change_summary=profile.change_summary,
        previous_version_id=profile.previous_version_id,
        created_by=who.get(profile.created_by) if profile.created_by else None,
        submitted_by=who.get(profile.submitted_by) if profile.submitted_by else None,
        submitted_at=profile.submitted_at,
        verified_by=who.get(profile.verified_by) if profile.verified_by else None,
        review_note=profile.review_note,
        withdrawn_by=who.get(profile.withdrawn_by) if profile.withdrawn_by else None,
        withdrawn_at=profile.withdrawn_at,
        review_problems=profile_gate.profile_problems(draft_profile(profile), today())
        if profile.status in (ProfileStatus.DRAFT, ProfileStatus.IN_REVIEW)
        else [],
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def profile_problem(profile: JurisdictionProfile, project: Project) -> str | None:
    """Why ``profile`` cannot verify ``project``'s jurisdiction now, or None."""
    label = f"{profile.name} v{profile.profile_version}"
    if profile.status != ProfileStatus.VERIFIED:
        return f"Jurisdiction profile {label} is {profile.status.value.replace('_', ' ')}."
    if profile.country_code != project.country_code.value:
        return (
            f"Jurisdiction profile {label} is for {profile.country_code}; this project is in"
            f" {project.country_code.value}."
        )
    if not profile_gate.is_current(profile.review_due_at, today()):
        due = profile.review_due_at.isoformat() if profile.review_due_at else "—"
        return f"Jurisdiction profile {label} was due for re-review on {due}."
    return None
