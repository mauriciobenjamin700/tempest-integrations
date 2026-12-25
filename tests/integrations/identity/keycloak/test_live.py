"""The client against a running Keycloak.

Marked ``network``: out of ``make check``. Start a server and run it::

    docker run --rm -p 127.0.0.1:18480:8080 \\
        -e KC_BOOTSTRAP_ADMIN_USERNAME=admin -e KC_BOOTSTRAP_ADMIN_PASSWORD=admin \\
        quay.io/keycloak/keycloak:26.8.4 start-dev
    KEYCLOAK_TEST_URL=http://127.0.0.1:18480 KEYCLOAK_TEST_ADMIN_PASSWORD=admin \\
        uv run pytest -m network -n 0 tests/integrations/identity/keycloak/test_live.py

It creates a realm of its own and deletes it at the end. The service account
gets only ``manage-users``, and the ``kc-admin-api`` client scope when the
server has it (26.8.2 onwards).
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import httpx
import pytest
from pydantic import JsonValue, SecretStr

from tempest_integrations.identity.keycloak import (
    KEYCLOAK_ADMIN_SCOPE,
    KeycloakAdminClient,
    KeycloakAuthError,
    KeycloakError,
    KeycloakRefusedError,
)
from tests.integrations.identity.keycloak._scenarios import (
    DECLARED,
    ROLES,
    SCENARIOS,
    Scenario,
    new_user,
)

pytestmark = pytest.mark.network

URL_ENV: str = "KEYCLOAK_TEST_URL"
PASSWORD_ENV: str = "KEYCLOAK_TEST_ADMIN_PASSWORD"
SECRET: str = "live-client-secret-8f2c"


class Realm:
    """A throwaway realm, driven with the bootstrap administrator.

    Attributes:
        url (str): The server.
        name (str): The realm.
        has_scope (bool): Whether the server has ``kc-admin-api``.
    """

    def __init__(self, url: str, password: str) -> None:
        """Create the realm, its roles, its attributes and its clients."""
        self.url: str = url
        self.name: str = f"live-{uuid4().hex[:8]}"
        self._http: httpx.Client = httpx.Client(base_url=url, timeout=60.0)
        self._password: str = password
        self.call("POST", "/admin/realms", {"realm": self.name, "enabled": True})
        for role in ROLES:
            self.admin("POST", "/roles", {"name": role})
        self.set_profile(DECLARED)
        scopes = self.admin("GET", "/client-scopes").json()
        ids = [item["id"] for item in scopes if item["name"] == KEYCLOAK_ADMIN_SCOPE]
        self.has_scope: bool = bool(ids)
        for client_id, assignment in (("default", "default"), ("optional", "optional")):
            uuid = self._service(client_id)
            for scope in ids:
                self.admin("PUT", f"/clients/{uuid}/{assignment}-client-scopes/{scope}")
        self._service("unscoped")

    def call(self, method: str, path: str, body: JsonValue = None) -> httpx.Response:
        """Send one request as the bootstrap administrator."""
        token = self._http.post(
            "/realms/master/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": "admin",
                "password": self._password,
            },
        ).json()["access_token"]
        response = self._http.request(
            method, path, json=body, headers={"Authorization": f"Bearer {token}"}
        )
        response.raise_for_status()
        return response

    def admin(self, method: str, path: str, body: JsonValue = None) -> httpx.Response:
        """Send one request under the realm."""
        return self.call(method, f"/admin/realms/{self.name}{path}", body)

    def set_profile(self, declared: tuple[str, ...], policy: str | None = None) -> None:
        """Declare attributes and set the unmanaged attributes policy."""
        profile = self.admin("GET", "/users/profile").json()
        root = {"username", "email", "firstName", "lastName"}
        access = {"view": ["admin"], "edit": ["admin"]}
        profile["attributes"] = [
            item for item in profile["attributes"] if item["name"] in root
        ] + [
            {"name": name, "permissions": access, "multivalued": True}
            for name in declared
        ]
        profile.pop("unmanagedAttributePolicy", None)
        if policy is not None:
            profile["unmanagedAttributePolicy"] = policy
        self.admin("PUT", "/users/profile", profile)

    def _service(self, client_id: str) -> str:
        """Create a confidential client whose service account manages users."""
        body: JsonValue = {
            "clientId": client_id,
            "publicClient": False,
            "serviceAccountsEnabled": True,
            "secret": SECRET,
        }
        location = self.admin("POST", "/clients", body).headers["location"]
        uuid = str(location).rpartition("/")[2]
        account = self.admin("GET", f"/clients/{uuid}/service-account-user").json()
        management = self.admin("GET", "/clients?clientId=realm-management").json()[0]
        role = self.admin("GET", f"/clients/{management['id']}/roles/manage-users")
        self.admin(
            "POST",
            f"/users/{account['id']}/role-mappings/clients/{management['id']}",
            [role.json()],
        )
        return uuid

    def client(self, client_id: str = "default", **options: str) -> KeycloakAdminClient:
        """Build the client under test."""
        return KeycloakAdminClient(
            base_url=self.url,
            realm=self.name,
            client_id=client_id,
            client_secret=options.pop("client_secret", SECRET),
            scope=options.pop("scope", None),
        )

    def revoke(self, token: str) -> None:
        """Revoke one token (RFC 7009)."""
        self._http.post(
            f"/realms/{self.name}/protocol/openid-connect/revoke",
            data={"client_id": "default", "client_secret": SECRET, "token": token},
        ).raise_for_status()

    def close(self) -> None:
        """Delete the realm."""
        self.admin("DELETE", "")
        self._http.close()


@pytest.fixture(scope="module")
def realm() -> Iterator[Realm]:
    """The realm of this run.

    Yields:
        Realm: The realm.
    """
    url = os.environ.get(URL_ENV, "")
    if not url:
        pytest.skip(f"{URL_ENV} is not set")
    created = Realm(url, os.environ.get(PASSWORD_ENV, "admin"))
    yield created
    created.close()


@pytest.fixture
async def admin(realm: Realm) -> AsyncIterator[KeycloakAdminClient]:
    """A client with the scope as a default one.

    Yields:
        KeycloakAdminClient: The client.
    """
    async with realm.client() as client:
        yield client


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item.__name__)
async def test_scenario(admin: KeycloakAdminClient, scenario: Scenario) -> None:
    """The scenarios ``test_client.py`` runs over the fake."""
    await scenario(admin)


async def test_a_revoked_token_is_renewed(
    realm: Realm, admin: KeycloakAdminClient
) -> None:
    """The next call works, with another token."""
    user_id = await admin.create_user(new_user())
    first = admin._transport._token
    assert first is not None
    realm.revoke(first.get_secret_value())
    await admin.get_user(user_id)
    assert admin._transport._token is not first


async def test_the_scope_of_the_admin_api(realm: Realm) -> None:
    """Without it ``401``; optional, it has to be asked for."""
    if not realm.has_scope:
        pytest.skip("this Keycloak has no kc-admin-api scope")
    async with realm.client("optional", scope=KEYCLOAK_ADMIN_SCOPE) as client:
        assert await client.find_user_by_username("nobody") is None
    for client_id in ("optional", "unscoped"):
        async with realm.client(client_id) as client:
            with pytest.raises(KeycloakAuthError) as caught:
                await client.find_user_by_username("nobody")
            assert caught.value.upstream_status == 401
    async with realm.client("unscoped", scope=KEYCLOAK_ADMIN_SCOPE) as client:
        with pytest.raises(KeycloakAuthError) as caught:
            await client.find_user_by_username("nobody")
        assert caught.value.reason == "invalid_scope"


async def test_a_wrong_secret(realm: Realm) -> None:
    """The reason comes from the token endpoint."""
    async with realm.client(client_secret="wrong") as client:
        with pytest.raises(KeycloakAuthError) as caught:
            await client.get_user("x")
    assert caught.value.reason == "unauthorized_client"


async def test_merge_under_each_unmanaged_policy(
    realm: Realm, admin: KeycloakAdminClient
) -> None:
    """Whatever the realm hides or freezes survives a merge."""
    try:
        realm.set_profile(DECLARED, "ENABLED")
        user_id = await admin.create_user(new_user(attributes={"legacy": "1"}))
        for policy in (None, "ADMIN_VIEW"):
            realm.set_profile(DECLARED, policy)
            await admin.merge_attributes(user_id, {"tenant": f"t-{policy}"})
            with pytest.raises(KeycloakError, match="legacy"):
                await admin.merge_attributes(user_id, {"legacy": "2"})
        realm.set_profile(DECLARED, "ADMIN_EDIT")
        assert (await admin.get_user(user_id)).attributes == {
            "legacy": ["1"],
            "tenant": ["t-ADMIN_VIEW"],
        }
        merged = await admin.merge_attributes(user_id, {"legacy": "2"})
        assert merged.attributes["legacy"] == ["2"]
    finally:
        realm.set_profile(DECLARED)


async def test_an_email_the_realm_cannot_send(admin: KeycloakAdminClient) -> None:
    """The realm has no mail server: ``500`` with the reason."""
    user_id = await admin.create_user(new_user())
    with pytest.raises(KeycloakError) as caught:
        await admin.send_required_actions(user_id, ["UPDATE_PASSWORD"])
    assert caught.value.upstream_status == 500
    assert "Failed to send execute actions email" in caught.value.message
    with pytest.raises(KeycloakRefusedError, match="invalid required actions"):
        await admin.send_required_actions(user_id, ["NOPE"])


async def test_no_secret_in_the_debug_log(
    realm: Realm, caplog: pytest.LogCaptureFixture
) -> None:
    """``httpx`` and ``httpcore`` log over a real connection."""
    caplog.set_level(logging.DEBUG)
    password = "Senha-viva-77!"
    async with realm.client() as client:
        await client.create_user(new_user(password=SecretStr(password)))
        token = client._transport._token
    assert token is not None
    assert "send_request_headers" in caplog.text
    for secret in (password, SECRET, token.get_secret_value()):
        assert secret not in caplog.text
