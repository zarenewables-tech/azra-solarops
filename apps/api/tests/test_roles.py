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


def test_owner_has_every_permission() -> None:
    assert permissions_for(Role.ORG_OWNER) == sorted(Permission, key=str)


def test_client_and_external_roles_only_read_the_organisation() -> None:
    for role in set(Role) - INTERNAL_ROLES:
        assert permissions_for(role) == [Permission.ORG_READ]


def test_only_owner_manages_billing() -> None:
    assert [r for r in Role if has_permission(r, Permission.BILLING_MANAGE)] == [Role.ORG_OWNER]
