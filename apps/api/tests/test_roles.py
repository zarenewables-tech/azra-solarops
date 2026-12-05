from __future__ import annotations

from azra_api.identity.roles import (
    INTERNAL_ROLES,
    ROLE_LABELS,
    ROLE_PERMISSIONS,
    Permission,
    Role,
    has_permission,
    permissions_for,
)


def test_every_permission_and_role_is_mapped() -> None:
    assert set(ROLE_PERMISSIONS) == set(Permission)
    assert set(ROLE_LABELS) == set(Role)


# Independent engineering review acts belong to engineers, never to a management role.
ENGINEERING_ONLY = {Permission.QA_CHECK, Permission.REVIEW_APPROVE}


def test_owner_has_every_permission_except_engineering_review() -> None:
    assert permissions_for(Role.ORG_OWNER) == sorted(set(Permission) - ENGINEERING_ONLY, key=str)


def test_only_engineers_check_and_approve() -> None:
    assert {r for r in Role if has_permission(r, Permission.QA_CHECK)} == {
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    }
    assert {r for r in Role if has_permission(r, Permission.REVIEW_APPROVE)} == {
        Role.APPROVING_ENGINEER
    }


def test_client_and_external_roles_only_read_the_organisation() -> None:
    for role in set(Role) - INTERNAL_ROLES:
        assert permissions_for(role) == [Permission.ORG_READ]


def test_only_owner_manages_billing() -> None:
    assert [r for r in Role if has_permission(r, Permission.BILLING_MANAGE)] == [Role.ORG_OWNER]
