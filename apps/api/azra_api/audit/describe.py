"""Plain-language audit entries (polish: the audit log reads as sentences, not raw JSON).

The stored audit record never changes; this module only words it for people. Identifiers,
hashes and tokens are left out of the wording (they stay in the record for investigation).
"""

from __future__ import annotations

from typing import Any

from azra_api.identity.roles import ROLE_LABELS, Role

EVENT_LABELS: dict[str, str] = {
    "auth.login": "Signed in",
    "auth.login_failed": "Sign-in failed",
    "auth.logout": "Signed out",
    "auth.password_reset_requested": "Password reset requested",
    "auth.password_reset_completed": "Password reset completed",
    "organization.created": "Organisation created",
    "organization.updated": "Organisation settings changed",
    "organization.logo_set": "Organisation logo uploaded",
    "organization.logo_removed": "Organisation logo removed",
    "member.invited": "Person invited",
    "member.invitation_revoked": "Invitation revoked",
    "member.joined": "Person joined",
    "member.updated": "Member role or status changed",
    "member.removed": "Member removed",
    "platform_admin.granted": "Platform administrator access granted",
    "platform_admin.revoked": "Platform administrator access removed",
    "client.created": "Client added",
    "client.updated": "Client details changed",
    "client.contact_added": "Client contact added",
    "client.contact_updated": "Client contact changed",
    "client.contact_removed": "Client contact removed",
    "project.created": "Project created",
    "project.updated": "Project details changed",
    "project.status_changed": "Project status changed",
    "project.authority_updated": "Authority details changed",
    "project.deliverables_updated": "Deliverables changed",
    "project.intake_checked": "Intake checklist re-checked",
    "project.jurisdiction_acknowledged": "Unverified jurisdiction acknowledged",
    "project.jurisdiction_profile_linked": "Jurisdiction profile linked",
    "project.jurisdiction_profile_unlinked": "Jurisdiction profile unlinked",
    "project.rule_pack_selected": "Rule pack selected",
    "project.rule_pack_cleared": "Rule pack cleared",
    "file.uploaded": "File uploaded",
    "file.downloaded": "File downloaded",
    "equipment.manufacturer_created": "Manufacturer added",
    "equipment.manufacturer_updated": "Manufacturer changed",
    "equipment.model_created": "Equipment model added",
    "equipment.model_updated": "Equipment model changed",
    "equipment.datasheet_uploaded": "Datasheet uploaded",
    "equipment.certification_added": "Certification added",
    "equipment.certification_evidence_uploaded": "Certification evidence uploaded",
    "cable_table.created": "Cable table created",
    "cable_table.updated": "Cable table changed",
    "cable_table.copied": "Cable table copied",
    "cable_table.imported": "Cable table rows imported",
    "cable_table.row_added": "Cable table row added",
    "cable_table.row_updated": "Cable table row changed",
    "cable_table.row_removed": "Cable table row removed",
    "cable_table.source_uploaded": "Cable table source document uploaded",
    "cable_table.verified": "Cable table verified",
    "cable_table.rejected": "Cable table returned for correction",
    "design.revision_created": "Design revision created",
    "design.configuration_updated": "System configuration changed",
    "design.strings_changed": "PV strings changed",
    "design.cable_runs_changed": "Cable runs changed",
    "calculation.run": "Calculation run",
    "calculation.reproduced": "Calculation reproducibility checked",
    "documents.package_requested": "Draft document package requested",
    "documents.package_issued": "Revision issued",
    "review.submitted": "Revision submitted for internal review",
    "review.finding_created": "QA finding raised",
    "review.finding_resolved": "QA finding resolved",
    "review.finding_closed": "QA finding closed",
    "review.finding_reopened": "QA finding reopened",
    "review.check_approved": "Check signed (approved)",
    "review.check_rejected": "Check signed (returned)",
    "review.approval_approved": "Revision approved internally",
    "review.approval_rejected": "Revision returned by approving engineer",
    "client_review.shared": "Shared with client for review",
    "client_review.withdrawn": "Client review withdrawn",
    "client_review.accepted": "Client accepted the documents",
    "client_review.changes_requested": "Client requested changes",
    "comment.added": "Comment added",
    "comment.resolved": "Comment resolved",
    "comment.reopened": "Comment reopened",
    "portal.file_downloaded": "Client downloaded a file",
    "rule_pack.created": "Rule pack created",
    "rule_pack.updated": "Rule pack changed",
    "rule_pack.rule_added": "Rule added to pack",
    "rule_pack.rule_updated": "Rule changed",
    "rule_pack.rule_deleted": "Rule removed",
    "rule_pack.submitted": "Rule pack submitted for review",
    "rule_pack.published": "Rule pack published",
    "rule_pack.returned_to_draft": "Rule pack returned to draft",
    "rule_pack.retired": "Rule pack retired",
    "rule_pack.version_created": "New rule pack version started",
    "rule_pack.draft_deleted": "Draft rule pack deleted",
    "standards_source.created": "Standards source registered",
    "standards_source.updated": "Standards source changed",
    "standards_source.status_changed": "Standards source status changed",
    "jurisdiction_profile.created": "Jurisdiction profile created",
    "jurisdiction_profile.updated": "Jurisdiction profile changed",
    "jurisdiction_profile.submitted": "Jurisdiction profile submitted for review",
    "jurisdiction_profile.verified": "Jurisdiction profile verified",
    "jurisdiction_profile.returned_to_draft": "Jurisdiction profile returned to draft",
    "jurisdiction_profile.withdrawn": "Jurisdiction profile withdrawn",
    "jurisdiction_profile.version_created": "New jurisdiction profile version started",
    "jurisdiction_profile.draft_deleted": "Draft jurisdiction profile deleted",
}

# Detail keys never worded for people: identifiers, fingerprints and the summary itself.
_HIDDEN_SUFFIXES = ("_id", "_ids", "sha256", "_hash", "token")
_HIDDEN = {"id", "summary"}
_ROLE_VALUES = {r.value for r in Role}
_KEY_LABELS = {
    "role": "Role",
    "status": "Status",
    "filename": "File",
    "fields": "Changed",
    "reason": "Reason",
    "note": "Note",
    "via": "Via",
    "scope": "Scope",
    "country": "Country",
    "company_name": "Company",
    "visibility": "Visible to",
    "differences": "Differences",
    "reproduced": "Same result",
    "category": "Category",
    "decision": "Decision",
}


# Unit suffixes on field names, worded for people.
_UNIT_SUFFIXES = {
    "_v": " (V)",
    "_hz": " (Hz)",
    "_w": " (W)",
    "_kw": " (kW)",
    "_a": " (A)",
    "_m": " (m)",
    "_c": " (°C)",
    "_pct": " (%)",
}


def field_label(name: str) -> str:
    """``service_voltage_v`` -> ``service voltage (V)``; ``client_id`` -> ``client``."""
    name = name.removesuffix("_id")
    unit = ""
    for suffix, text in _UNIT_SUFFIXES.items():
        if name.endswith(suffix):
            name, unit = name.removesuffix(suffix), text
            break
    return name.replace("_", " ") + unit


def label(event_type: str) -> str:
    if event_type in EVENT_LABELS:
        return EVENT_LABELS[event_type]
    # An event type added later without a label still reads as words.
    words = event_type.replace(".", " ").replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def _value(key: str, value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if key == "role" and isinstance(value, str) and value in _ROLE_VALUES:
        return ROLE_LABELS[Role(value)]
    if key == "fields" and isinstance(value, list):
        return ", ".join(field_label(str(v)) for v in value) or "none"
    if isinstance(value, list):
        return ", ".join(_value(key, v) for v in value) or "none"
    if isinstance(value, str):
        return value.replace("_", " ") if key in {"status", "via", "scope", "decision"} else value
    return str(value)


def _hidden(key: str) -> bool:
    return key in _HIDDEN or key.endswith(_HIDDEN_SUFFIXES)


def detail_lines(details: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    before, after = details.get("before"), details.get("after")
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(set(before) | set(after)):
            if not _hidden(key) and before.get(key) != after.get(key):
                lines.append(
                    f"{_KEY_LABELS.get(key, key.replace('_', ' ').capitalize())}: "
                    f"{_value(key, before.get(key))} → {_value(key, after.get(key))}"
                )
    for key, value in details.items():
        if key in {"before", "after"} or _hidden(key) or value in (None, "", [], {}):
            continue
        if isinstance(value, dict):
            continue  # nested data stays in the stored record
        name = _KEY_LABELS.get(key, key.replace("_", " ").capitalize())
        lines.append(f"{name}: {_value(key, value)}")
    return lines


def summary(event_type: str, details: dict[str, Any]) -> str:
    """The stored project-activity sentence when there is one, otherwise the event's label."""
    text = details.get("summary")
    return text if isinstance(text, str) and text else label(event_type)
