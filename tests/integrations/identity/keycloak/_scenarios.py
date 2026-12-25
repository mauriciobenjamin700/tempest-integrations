"""Scenarios run twice: over ``FakeKeycloakServer`` and over a real Keycloak.

``test_client.py`` runs them in every ``make check``; ``test_live.py`` runs
the same functions against a server. A fake that drifts from Keycloak fails
one of the two.

The realm each side provides has the roles ``producer``, ``buyer`` and
``auditor`` and declares the attributes ``permissions`` and ``tenant``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import uuid4

import pytest
from pydantic import SecretStr

from tempest_integrations.identity.keycloak import (
    KeycloakAdminClient,
    KeycloakAttributesIgnoredError,
    KeycloakConflictError,
    KeycloakNewUser,
    KeycloakNotFoundError,
    KeycloakRefusedError,
    KeycloakRoleChanges,
)

ROLES: tuple[str, ...] = ("producer", "buyer", "auditor")
"""Realm roles both sides create."""

DECLARED: tuple[str, ...] = ("permissions", "tenant")
"""Attributes both sides declare in the user profile."""


def new_user(**changes: object) -> KeycloakNewUser:
    """Build an account nobody else has.

    Args:
        **changes (object): Fields to override.

    Returns:
        KeycloakNewUser: The account.
    """
    name = f"u-{uuid4().hex[:12]}"
    fields: dict[str, object] = {
        "username": name,
        "email": f"{name}@example.com",
        "first_name": "Ana",
        "last_name": "Souza",
        "password": SecretStr("S3nha-inicial!"),
        **changes,
    }
    return KeycloakNewUser(**fields)  # type: ignore[arg-type]


async def merge_keeps_everything_else(admin: KeycloakAdminClient) -> None:
    """Only the attribute given changes; names, e-mail and actions stay."""
    user = new_user(
        attributes={"permissions": ["read"], "tenant": "t1"},
        email_verified=True,
        required_actions=["UPDATE_PASSWORD"],
    )
    user_id = await admin.create_user(user)
    before = await admin.get_user(user_id)

    after = await admin.merge_attributes(user_id, {"permissions": ["read", "write"]})

    assert after == await admin.get_user(user_id)
    assert after.attributes == {"permissions": ["read", "write"], "tenant": ["t1"]}
    assert after.model_dump(exclude={"attributes"}) == before.model_dump(
        exclude={"attributes"}
    )
    assert (after.email, after.first_name, after.last_name) == (
        user.email,
        "Ana",
        "Souza",
    )
    assert after.enabled
    assert after.email_verified
    assert after.required_actions == ["UPDATE_PASSWORD"]


async def merge_removes_with_an_empty_list(admin: KeycloakAdminClient) -> None:
    """An empty list removes one attribute and keeps the other."""
    user_id = await admin.create_user(
        new_user(attributes={"permissions": "read", "tenant": "t1"})
    )
    after = await admin.merge_attributes(user_id, {"permissions": []})
    assert after.attributes == {"tenant": ["t1"]}


async def undeclared_attribute_is_reported(admin: KeycloakAdminClient) -> None:
    """Keycloak answers success and drops it; the client says so."""
    user_id = await admin.create_user(new_user())
    with pytest.raises(KeycloakAttributesIgnoredError) as caught:
        await admin.merge_attributes(user_id, {"tenant": "t1", "nobody": "x"})
    assert caught.value.attributes == ("nobody",)
    assert caught.value.maybe_applied
    assert (await admin.get_user(user_id)).attributes == {"tenant": ["t1"]}


async def undeclared_attribute_undoes_the_creation(admin: KeycloakAdminClient) -> None:
    """The account is not left behind without the attribute."""
    user = new_user(attributes={"nobody": "x"})
    with pytest.raises(KeycloakAttributesIgnoredError) as caught:
        await admin.create_user(user)
    assert not caught.value.maybe_applied
    assert await admin.find_user_by_username(user.username) is None


async def taken_username_is_a_conflict(admin: KeycloakAdminClient) -> None:
    """The status and the message are Keycloak's."""
    user = new_user(email=None)
    user_id = await admin.create_user(user)
    other = new_user()
    await admin.create_user(other)
    with pytest.raises(KeycloakConflictError, match="exists with same email"):
        await admin.create_user(new_user(email=other.email))
    with pytest.raises(KeycloakConflictError) as caught:
        await admin.create_user(user)
    assert caught.value.status_code == caught.value.upstream_status == 409
    assert caught.value.message == "User exists with same username"
    found = await admin.find_user_by_username(user.username.upper())
    assert found is not None
    assert found.id == user_id


async def missing_user_is_not_found(admin: KeycloakAdminClient) -> None:
    """Reads, writes and role listings of a missing user agree."""
    for call in (
        admin.get_user("missing"),
        admin.delete_user("missing"),
        admin.list_realm_roles("missing"),
        admin.merge_attributes("missing", {"tenant": "t1"}),
    ):
        with pytest.raises(KeycloakNotFoundError) as caught:
            await call
        assert caught.value.message == "User not found"
    assert await admin.find_user_by_username("missing") is None


async def sync_stays_inside_managed(admin: KeycloakAdminClient) -> None:
    """Grants, revokes, and leaves the outsider and the default role alone."""
    managed = ["producer", "buyer", "default-roles-demo"]
    user_id = await admin.create_user(new_user())
    await admin.sync_realm_roles(user_id, desired=["auditor"], managed=["auditor"])
    first = await admin.sync_realm_roles(user_id, desired=["buyer"], managed=managed)
    before = await admin.list_realm_roles(user_id)
    second = await admin.sync_realm_roles(
        user_id, desired=["producer"], managed=managed
    )
    again = await admin.sync_realm_roles(user_id, desired=["producer"], managed=managed)
    after = await admin.list_realm_roles(user_id)

    assert first == KeycloakRoleChanges(granted=("buyer",))
    assert second == KeycloakRoleChanges(granted=("producer",), revoked=("buyer",))
    assert again == KeycloakRoleChanges()
    default = [name for name in before if name.startswith("default-roles-")]
    assert len(default) == 1
    assert sorted(after) == sorted([*default, "auditor", "producer"])


async def unknown_role_changes_nothing(admin: KeycloakAdminClient) -> None:
    """The role is resolved before anything is written."""
    user_id = await admin.create_user(new_user())
    await admin.sync_realm_roles(user_id, desired=["buyer"], managed=["buyer"])
    before = await admin.list_realm_roles(user_id)
    with pytest.raises(KeycloakNotFoundError, match="ghost"):
        await admin.sync_realm_roles(
            user_id, desired=["ghost", "producer"], managed=["ghost", *ROLES]
        )
    assert await admin.list_realm_roles(user_id) == before


async def failed_block_deletes_the_account(admin: KeycloakAdminClient) -> None:
    """The caller's exception comes out, and the account is gone."""
    user = new_user()
    error = RuntimeError("insert failed")
    with pytest.raises(RuntimeError) as caught:
        async with admin.provisioned_user(user, roles=["producer"]) as user_id:
            assert "producer" in await admin.list_realm_roles(user_id)
            raise error
    assert caught.value is error
    assert await admin.find_user_by_username(user.username) is None


async def block_that_succeeds_keeps_the_account(admin: KeycloakAdminClient) -> None:
    """Without an exception nothing is deleted."""
    user = new_user()
    async with admin.provisioned_user(user) as user_id:
        pass
    assert (await admin.get_user(user_id)).username == user.username


async def role_that_cannot_be_granted_undoes(admin: KeycloakAdminClient) -> None:
    """The block never runs and the account does not stay."""
    user = new_user()
    with pytest.raises(KeycloakNotFoundError, match="ghost"):
        async with admin.provisioned_user(user, roles=["ghost"]):
            raise AssertionError("the block ran")
    assert await admin.find_user_by_username(user.username) is None


async def action_without_an_address_is_refused(admin: KeycloakAdminClient) -> None:
    """Keycloak's ``400`` and message come through."""
    user_id = await admin.create_user(new_user(email=None))
    with pytest.raises(KeycloakRefusedError) as caught:
        await admin.send_required_actions(user_id, ["UPDATE_PASSWORD"])
    assert caught.value.status_code == 400
    assert caught.value.message == "User email missing"


Scenario = Callable[[KeycloakAdminClient], Awaitable[None]]

SCENARIOS: tuple[Scenario, ...] = (
    merge_keeps_everything_else,
    merge_removes_with_an_empty_list,
    undeclared_attribute_is_reported,
    undeclared_attribute_undoes_the_creation,
    taken_username_is_a_conflict,
    missing_user_is_not_found,
    sync_stays_inside_managed,
    unknown_role_changes_nothing,
    failed_block_deletes_the_account,
    block_that_succeeds_keeps_the_account,
    role_that_cannot_be_granted_undoes,
    action_without_an_address_is_refused,
)
"""Every scenario, in the order they are reported."""
