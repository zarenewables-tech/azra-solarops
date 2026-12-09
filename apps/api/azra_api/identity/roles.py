"""Organisation roles and the permission matrix (blueprint section 6).

The matrix is code, not data, so that a permission change is reviewed, tested and versioned
like any other code change. Platform Super Admin is a user flag (`users.is_platform_admin`),
not an organisation role, and is never assignable through organisation APIs.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    ORG_OWNER = "org_owner"
    ORG_ADMIN = "org_admin"
    SALES_ESTIMATOR = "sales_estimator"
    PROJECT_MANAGER = "project_manager"
    DESIGN_ENGINEER = "design_engineer"
    CAD_DESIGNER = "cad_designer"
    QA_CHECKER = "qa_checker"
    APPROVING_ENGINEER = "approving_engineer"
    CLIENT_ADMIN = "client_admin"
    CLIENT_VIEWER = "client_viewer"
    EXTERNAL_REVIEWER = "external_reviewer"


class Permission(StrEnum):
    ORG_READ = "org.read"
    ORG_UPDATE = "org.update"
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    AUDIT_READ = "audit.read"
    BILLING_MANAGE = "billing.manage"
    BILLING_READ = "billing.read"
    CLIENTS_READ = "clients.read"
    CLIENTS_MANAGE = "clients.manage"
    PROJECTS_READ = "projects.read"
    PROJECTS_CREATE = "projects.create"
    PROJECTS_UPDATE = "projects.update"
    PROJECTS_STATUS = "projects.status"
    FILES_READ = "files.read"
    FILES_UPLOAD = "files.upload"
    JURISDICTION_ACKNOWLEDGE = "jurisdiction.acknowledge"
    RULE_PACK_SELECT = "rule_pack.select"
    EQUIPMENT_READ = "equipment.read"
    EQUIPMENT_MANAGE = "equipment.manage"
    EQUIPMENT_VERIFY = "equipment.verify"
    DESIGN_READ = "design.read"
    DESIGN_EDIT = "design.edit"
    CALCULATIONS_READ = "calculations.read"
    CALCULATIONS_RUN = "calculations.run"
    DOCUMENTS_READ = "documents.read"
    DOCUMENTS_GENERATE = "documents.generate"
    DOCUMENTS_ISSUE = "documents.issue"
    QA_READ = "qa.read"
    QA_TEMPLATES_MANAGE = "qa.templates_manage"
    REVIEW_SUBMIT = "review.submit"
    QA_CHECK = "qa.check"
    FINDINGS_RESOLVE = "findings.resolve"
    REVIEW_APPROVE = "review.approve"
    CLIENT_REVIEW_SHARE = "client_review.share"
    CLIENT_REVIEW_RESPOND = "client_review.respond"
    PORTAL_READ = "portal.read"
    PORTAL_COMMENT = "portal.comment"
    PORTAL_DECIDE = "portal.decide"
    QUOTES_READ = "quotes.read"
    QUOTES_MANAGE = "quotes.manage"
    TAX_RATES_MANAGE = "tax_rates.manage"
    ANALYTICS_READ = "analytics.read"
    WORKLOAD_MANAGE = "workload.manage"


ROLE_LABELS: dict[Role, str] = {
    Role.ORG_OWNER: "Organisation Owner",
    Role.ORG_ADMIN: "Organisation Admin",
    Role.SALES_ESTIMATOR: "Sales / Estimator",
    Role.PROJECT_MANAGER: "Project Manager",
    Role.DESIGN_ENGINEER: "Design Engineer",
    Role.CAD_DESIGNER: "CAD Designer",
    Role.QA_CHECKER: "QA / Checker Engineer",
    Role.APPROVING_ENGINEER: "Approving Engineer",
    Role.CLIENT_ADMIN: "Client Admin",
    Role.CLIENT_VIEWER: "Client Viewer",
    Role.EXTERNAL_REVIEWER: "External Reviewer",
}

INTERNAL_ROLES: frozenset[Role] = frozenset(
    {
        Role.ORG_OWNER,
        Role.ORG_ADMIN,
        Role.SALES_ESTIMATOR,
        Role.PROJECT_MANAGER,
        Role.DESIGN_ENGINEER,
        Role.CAD_DESIGNER,
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    }
)

# Client users belong to exactly one client company of the organisation
# (organization_memberships.client_id) and only ever reach the client portal.
CLIENT_ROLES: frozenset[Role] = frozenset({Role.CLIENT_ADMIN, Role.CLIENT_VIEWER})

_ALL = frozenset(Role)
_ADMINS = frozenset({Role.ORG_OWNER, Role.ORG_ADMIN})

ROLE_PERMISSIONS: dict[Permission, frozenset[Role]] = {
    Permission.ORG_READ: _ALL,
    Permission.ORG_UPDATE: _ADMINS,
    Permission.MEMBERS_READ: INTERNAL_ROLES,
    Permission.MEMBERS_MANAGE: _ADMINS,
    Permission.AUDIT_READ: _ADMINS,
    Permission.BILLING_MANAGE: frozenset({Role.ORG_OWNER}),
    # Plan, balance and the credit ledger of the organisation (APP-27).
    Permission.BILLING_READ: _ADMINS,
    # Client roles never use the internal project APIs: they reach only the client portal,
    # which shows their own client's projects and packages shared with them (ADR 0013).
    Permission.CLIENTS_READ: INTERNAL_ROLES,
    Permission.CLIENTS_MANAGE: _ADMINS | {Role.SALES_ESTIMATOR, Role.PROJECT_MANAGER},
    Permission.PROJECTS_READ: INTERNAL_ROLES,
    Permission.PROJECTS_CREATE: _ADMINS | {Role.SALES_ESTIMATOR, Role.PROJECT_MANAGER},
    Permission.PROJECTS_UPDATE: _ADMINS
    | {Role.SALES_ESTIMATOR, Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER},
    Permission.PROJECTS_STATUS: _ADMINS | {Role.PROJECT_MANAGER},
    Permission.FILES_READ: INTERNAL_ROLES,
    Permission.FILES_UPLOAD: _ADMINS
    | {
        Role.SALES_ESTIMATOR,
        Role.PROJECT_MANAGER,
        Role.DESIGN_ENGINEER,
        Role.CAD_DESIGNER,
    },
    # Acknowledging that no verified jurisdiction profile exists is an engineering-review act
    # (blueprint 9.1 step 2), so it is limited to engineering and management roles.
    Permission.JURISDICTION_ACKNOWLEDGE: _ADMINS
    | {
        Role.PROJECT_MANAGER,
        Role.DESIGN_ENGINEER,
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    },
    # Selecting a rule pack confirms it applies to the project (blueprint 3): the same
    # engineering-review roles as the jurisdiction acknowledgement.
    Permission.RULE_PACK_SELECT: _ADMINS
    | {
        Role.PROJECT_MANAGER,
        Role.DESIGN_ENGINEER,
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    },
    Permission.EQUIPMENT_READ: INTERNAL_ROLES,
    Permission.EQUIPMENT_MANAGE: _ADMINS
    | {Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER, Role.CAD_DESIGNER},
    # Checking ratings against a datasheet is an engineering review act.
    Permission.EQUIPMENT_VERIFY: _ADMINS
    | {Role.DESIGN_ENGINEER, Role.QA_CHECKER, Role.APPROVING_ENGINEER},
    Permission.DESIGN_READ: INTERNAL_ROLES,
    Permission.DESIGN_EDIT: _ADMINS | {Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER},
    Permission.CALCULATIONS_READ: INTERNAL_ROLES,
    # Running a calculation records a result; it never approves anything.
    Permission.CALCULATIONS_RUN: _ADMINS
    | {Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER, Role.QA_CHECKER, Role.APPROVING_ENGINEER},
    Permission.DOCUMENTS_READ: INTERNAL_ROLES,
    # Generating records a draft package for review; it never issues or approves a document.
    Permission.DOCUMENTS_GENERATE: _ADMINS
    | {
        Role.PROJECT_MANAGER,
        Role.DESIGN_ENGINEER,
        Role.CAD_DESIGNER,
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    },
    # Issuing an approved package (blueprint 7.3 "approver authorises issue"): approving
    # engineers only. It is never a permit, interconnection or authority approval.
    Permission.DOCUMENTS_ISSUE: frozenset({Role.APPROVING_ENGINEER}),
    Permission.QA_READ: INTERNAL_ROLES,
    Permission.QA_TEMPLATES_MANAGE: _ADMINS,
    # Submitting asks for a review; it approves nothing.
    Permission.REVIEW_SUBMIT: _ADMINS | {Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER},
    # Independent checking (blueprint 6): checklist results, findings and the check sign-off.
    # The service also refuses a checker who submitted the round.
    Permission.QA_CHECK: frozenset({Role.QA_CHECKER, Role.APPROVING_ENGINEER}),
    Permission.FINDINGS_RESOLVE: _ADMINS
    | {Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER, Role.CAD_DESIGNER},
    # Final internal technical sign-off: approving engineers only, never by management role.
    Permission.REVIEW_APPROVE: frozenset({Role.APPROVING_ENGINEER}),
    # Sharing an internally approved package with the client for their review (blueprint 7
    # step 12). It never issues documents or claims any authority approval.
    Permission.CLIENT_REVIEW_SHARE: _ADMINS | {Role.PROJECT_MANAGER},
    # Replying to and resolving client comments.
    Permission.CLIENT_REVIEW_RESPOND: _ADMINS
    | {Role.PROJECT_MANAGER, Role.DESIGN_ENGINEER, Role.CAD_DESIGNER},
    Permission.PORTAL_READ: CLIENT_ROLES,
    Permission.PORTAL_COMMENT: frozenset({Role.CLIENT_ADMIN}),
    # A client decision records the client's acceptance or change request; it is not a permit,
    # utility, DISCOM or authority approval.
    Permission.PORTAL_DECIDE: frozenset({Role.CLIENT_ADMIN}),
    # Quotes and scope (APP-26): commercial, never an engineering approval (ADR 0016).
    Permission.QUOTES_READ: _ADMINS | {Role.SALES_ESTIMATOR, Role.PROJECT_MANAGER},
    Permission.QUOTES_MANAGE: _ADMINS | {Role.SALES_ESTIMATOR, Role.PROJECT_MANAGER},
    # The organisation's own tax rates, entered from its accountant's confirmation.
    Permission.TAX_RATES_MANAGE: _ADMINS,
    # Team workload and management analytics (APP-28, APP-29): everyone's assignments, QA
    # throughput and turnaround. Management roles only (Sprint 10, ADR 0018).
    Permission.ANALYTICS_READ: _ADMINS | {Role.PROJECT_MANAGER},
    # Skills and capacity of team members, used when the PM plans assignments.
    Permission.WORKLOAD_MANAGE: _ADMINS | {Role.PROJECT_MANAGER},
}


def has_permission(role: Role, permission: Permission) -> bool:
    return role in ROLE_PERMISSIONS[permission]


def permissions_for(role: Role) -> list[Permission]:
    return sorted((p for p, roles in ROLE_PERMISSIONS.items() if role in roles), key=str)
