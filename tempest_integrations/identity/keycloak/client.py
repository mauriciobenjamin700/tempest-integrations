"""Async client for the accounts of one Keycloak realm.

Written against Keycloak 26.8.4 and checked on a running server
(``tests/integrations/identity/keycloak/test_live.py``). What that server does
and this client works around:

* ``PUT /users/{id}`` **replaces**: a body with only ``attributes`` answers
  ``204`` and also clears the e-mail and the names. Updates here send back
  the whole representation.
* An attribute the realm's user profile does not allow is **dropped with a
  success status**. Writes here are read back.
* ``GET /roles/{name}`` answers ``403`` to a service account that only has
  ``manage-users``; the listing of roles available to a user does not. Roles
  are resolved through the listing.
* Since 26.8.2 the Admin REST API answers ``401`` to a token without the
  ``kc-admin-api`` client scope
  (https://www.keycloak.org/docs/26.8.4/upgrading/).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Coroutine, Mapping, Sequence
from contextlib import asynccontextmanager, suppress
from types import TracebackType
from typing import TYPE_CHECKING, Self
from weakref import WeakValueDictionary

from pydantic import JsonValue, SecretBytes, SecretStr, ValidationError

from tempest_integrations.identity.keycloak._transport import (
    AdminTransport,
    path_segment,
    read_json,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakAttributesIgnoredError,
    KeycloakError,
    KeycloakNotFoundError,
)
from tempest_integrations.identity.keycloak.schemas import (
    AttributeValues,
    KeycloakNewUser,
    KeycloakRoleChanges,
    KeycloakUser,
)

if TYPE_CHECKING:
    import httpx
    from tempest_common.http import RetryPolicy

DEFAULT_ROLES_PREFIX: str = "default-roles-"
"""Prefix of the composite role Keycloak gives every user of a realm."""

KEYCLOAK_ADMIN_SCOPE: str = "kc-admin-api"
"""Client scope the Admin REST API requires since Keycloak 26.8.2."""

TOKEN_REFRESH_MARGIN_SECONDS: float = 30.0
"""How long before it expires the admin token is renewed."""

_logger: logging.Logger = logging.getLogger(__name__)


def _json_body(payload: JsonValue) -> SecretBytes:
    """Encode a request body so that its ``repr`` shows nothing.

    Args:
        payload (JsonValue): The body.

    Returns:
        SecretBytes: The encoded JSON.
    """
    return SecretBytes(json.dumps(payload).encode())


def _names(values: Sequence[str], label: str) -> list[str]:
    """Copy a sequence of names, once each, in order.

    Args:
        values (Sequence[str]): The names.
        label (str): What they are, for the error message.

    Returns:
        list[str]: The names without repetition.

    Raises:
        TypeError: When a single ``str`` was passed: it would be read as one
            name per character.
    """
    if isinstance(values, str):
        raise TypeError(f"{label} must be a sequence of names, not a string")
    return list(dict.fromkeys(values))


def _assignable(values: Sequence[str], label: str) -> list[str]:
    """Copy role names without Keycloak's own default role.

    Args:
        values (Sequence[str]): Role names.
        label (str): What they are, for the error message.

    Returns:
        list[str]: The names this client may grant or revoke.
    """
    return [
        name
        for name in _names(values, label)
        if not name.startswith(DEFAULT_ROLES_PREFIX)
    ]


def _attribute_lists(
    attributes: Mapping[str, AttributeValues],
) -> dict[str, list[str]]:
    """Put every attribute in Keycloak's shape, a list of strings.

    Args:
        attributes (Mapping[str, AttributeValues]): Name to value or values.

    Returns:
        dict[str, list[str]]: Name to values.
    """
    return {
        name: [value] if isinstance(value, str) else [str(item) for item in value]
        for name, value in attributes.items()
    }


def _not_stored(
    wanted: Mapping[str, list[str]], stored: Mapping[str, list[str]]
) -> list[str]:
    """List the attributes whose stored value is not the one sent.

    Blank values are left out of the comparison: Keycloak discards them.

    Args:
        wanted (Mapping[str, list[str]]): What was sent.
        stored (Mapping[str, list[str]]): What Keycloak answered afterwards.

    Returns:
        list[str]: The names, sorted.
    """

    def filled(values: Sequence[str]) -> list[str]:
        """Drop the blank values and the order."""
        return sorted(value for value in values if value.strip())

    return sorted(
        name
        for name, values in wanted.items()
        if filled(values) != filled(stored.get(name, []))
    )


def _creation_body(user: KeycloakNewUser) -> SecretBytes:
    """Encode the body of ``POST /users``.

    Args:
        user (KeycloakNewUser): The account.

    Returns:
        SecretBytes: The encoded JSON.
    """
    payload: dict[str, JsonValue] = {
        "username": user.username,
        "enabled": user.enabled,
        "emailVerified": user.email_verified,
        "requiredActions": [
            *_names(user.required_actions, "required_actions"),
        ],
        "attributes": {
            name: [*values]
            for name, values in _attribute_lists(user.attributes).items()
        },
    }
    optional: dict[str, str | None] = {
        "email": user.email,
        "firstName": user.first_name,
        "lastName": user.last_name,
    }
    payload.update({key: value for key, value in optional.items() if value is not None})
    if user.password is None:
        return _json_body(payload)
    return _json_body(
        {
            **payload,
            "credentials": [
                {
                    "type": "password",
                    "value": user.password.get_secret_value(),
                    "temporary": user.temporary_password,
                }
            ],
        }
    )


class KeycloakAdminClient:
    """Manages the accounts of one realm with a service account.

    The client in Keycloak needs *Service accounts roles* turned on, the
    ``manage-users`` role of ``realm-management`` and, since Keycloak 26.8.2,
    the ``kc-admin-api`` client scope.

    One instance per process: it caches the admin token and holds the
    connection pool. Close it with :meth:`aclose` or ``async with``, which
    also waits for account deletions still running.

    Every method raises :class:`KeycloakError` or a subclass. A write whose
    answer is lost is **not** sent again; ``maybe_applied`` on the error says
    so.

    Example:
        >>> admin = KeycloakAdminClient(
        ...     base_url="https://auth.example.com",
        ...     realm="shop",
        ...     client_id="shop-api",
        ...     client_secret=settings.KEYCLOAK_CLIENT_SECRET,
        ... )
        >>> async with admin.provisioned_user(new_user, roles=["buyer"]) as user_id:
        ...     await save_locally(user_id)
    """

    def __init__(
        self,
        *,
        base_url: str,
        realm: str,
        client_id: str,
        client_secret: SecretStr | str,
        scope: str | None = None,
        timeout: float = 10.0,
        retry_policy: RetryPolicy | None = None,
        refresh_margin_seconds: float = TOKEN_REFRESH_MARGIN_SECONDS,
        verify_tls: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Initialize without any request.

        Args:
            base_url (str): Keycloak's URL, with its relative path if it has
                one, and without ``/admin`` or ``/realms``.
            realm (str): The realm whose accounts are managed. The client
                belongs to it.
            client_id (str): The confidential client.
            client_secret (SecretStr | str): Its secret.
            scope (str | None): ``scope`` of the token request. Pass
                :data:`KEYCLOAK_ADMIN_SCOPE` when that scope is *optional* in
                the client; a default scope needs nothing here. A Keycloak
                without the scope refuses the token request.
            timeout (float): Seconds per request. An e-mail is sent inside
                the request, so a slow mail server counts here.
            retry_policy (RetryPolicy | None): Retries of reads and of the
                token request; ``None`` keeps ``RetryPolicy()``. A write uses
                it only while the connection cannot be opened.
            refresh_margin_seconds (float): How long before expiry the token
                is renewed; at most half its lifetime.
            verify_tls (bool): Whether to verify the certificate.
            transport (httpx.AsyncBaseTransport | None): Transport override,
                for tests.

        Raises:
            ValueError: When ``base_url`` is not an HTTP URL, or ``realm``,
                ``client_id`` or ``client_secret`` is empty.
        """
        secret = SecretStr(
            client_secret
            if isinstance(client_secret, str)
            else client_secret.get_secret_value()
        )
        client_secret = secret
        url = base_url.strip().rstrip("/")
        if not url.startswith(("https://", "http://")):
            raise ValueError("base_url must start with https:// or http://")
        if not client_id or not secret:
            raise ValueError("client_id and client_secret must not be empty")
        self.base_url: str = url
        self.realm: str = realm
        self._transport: AdminTransport = AdminTransport(
            base_url=url,
            realm=realm,
            client_id=client_id,
            client_secret=secret,
            scope=scope,
            timeout=timeout,
            retry_policy=retry_policy,
            refresh_margin_seconds=refresh_margin_seconds,
            verify_tls=verify_tls,
            transport=transport,
        )
        self._cleanups: set[asyncio.Task[None]] = set()
        self._merges: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def __repr__(self) -> str:
        """Describe the client without its credential.

        Returns:
            str: Class name, URL and realm.
        """
        return f"KeycloakAdminClient(base_url={self.base_url!r}, realm={self.realm!r})"

    async def __aenter__(self) -> Self:
        """Enter the context.

        Returns:
            Self: This client.
        """
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client.

        Args:
            exc_type (type[BaseException] | None): Ignored.
            exc (BaseException | None): Ignored.
            traceback (TracebackType | None): Ignored.
        """
        await self.aclose()

    async def aclose(self) -> None:
        """Wait for running account deletions, then close the connections."""
        while self._cleanups:
            await asyncio.wait(self._cleanups)
        await self._transport.aclose()

    async def get_user(self, user_id: str) -> KeycloakUser:
        """Read one account.

        Args:
            user_id (str): Keycloak's id.

        Returns:
            KeycloakUser: The account.

        Raises:
            ValueError: When ``user_id`` is not a path segment.
            KeycloakNotFoundError: When it does not exist.
        """
        return self._parse_user(await self._representation(user_id))

    async def find_user_by_username(self, username: str) -> KeycloakUser | None:
        """Look an account up by its exact username.

        The way out when :meth:`create_user` fails with ``maybe_applied``.

        Args:
            username (str): The username; Keycloak ignores case.

        Returns:
            KeycloakUser | None: The account, or ``None``.
        """
        response = await self._transport.request(
            "GET", "/users", params={"username": username, "exact": "true"}
        )
        found = self._objects(response)
        return self._parse_user(found[0]) if found else None

    async def create_user(self, user: KeycloakNewUser) -> str:
        """Create an account and return its id.

        With ``attributes``, the account is read back; if Keycloak dropped
        one, the account is deleted and the call fails.

        Prefer :meth:`provisioned_user` when something else has to succeed
        for the account to make sense.

        Args:
            user (KeycloakNewUser): The account.

        Returns:
            str: Keycloak's id.

        Raises:
            KeycloakConflictError: When the username or the e-mail is taken.
            KeycloakRefusedError: When Keycloak refuses the data, such as a
                password outside the realm's policy.
            KeycloakAttributesIgnoredError: When it dropped an attribute.
            KeycloakError: Otherwise. With ``maybe_applied``, the account may
                exist: look it up with :meth:`find_user_by_username`.
        """
        response = await self._transport.request(
            "POST",
            "/users",
            body=_creation_body(user),
            secrets=() if user.password is None else (user.password,),
        )
        location: str = response.headers.get("location", "")
        user_id = location.rstrip("/").rpartition("/")[2]
        if not user_id:
            raise KeycloakError.build(
                upstream_status=response.status_code,
                reason="missing_location",
                message="Keycloak created the account without answering its id",
                maybe_applied=True,
            )
        wanted = _attribute_lists(user.attributes)
        if wanted:
            try:
                created = await self.get_user(user_id)
                ignored = _not_stored(wanted, created.attributes)
                if ignored:
                    raise KeycloakAttributesIgnoredError.for_attributes(
                        ignored, maybe_applied=False
                    )
            except BaseException:
                await self._settle(self._delete_orphan(user_id))
                raise
        return user_id

    async def delete_user(self, user_id: str) -> None:
        """Delete an account.

        Args:
            user_id (str): Keycloak's id.

        Raises:
            ValueError: When ``user_id`` is not a path segment.
            KeycloakNotFoundError: When it does not exist.
        """
        await self._transport.request("DELETE", self._user_path(user_id))

    @asynccontextmanager
    async def provisioned_user(
        self, user: KeycloakNewUser, *, roles: Sequence[str] = ()
    ) -> AsyncGenerator[str]:
        """Create an account that only survives if the block succeeds.

        Any exception inside the block deletes the account, cancellation
        included, and is raised unchanged. A deletion that fails is logged as
        ``CRITICAL`` with the account's id and never replaces the exception.

        **The block does not cover what runs after it.** Commit the local
        transaction inside::

            async with admin.provisioned_user(new_user) as user_id:
                session.add(UserModel(id=user_id))
                await session.commit()

        If the task is cancelled again while the account is being deleted,
        the deletion goes on in the background and :meth:`aclose` waits for
        it. A process that dies inside the block leaves the account behind.

        Args:
            user (KeycloakNewUser): The account.
            roles (Sequence[str]): Realm roles to grant before the block runs.

        Yields:
            str: Keycloak's id.

        Raises:
            KeycloakError: As :meth:`create_user`. When a role cannot be
                granted, the account is deleted first.
        """
        granted = _assignable(roles, "roles")
        creation = asyncio.create_task(self._provision(user, granted))
        try:
            user_id = await asyncio.shield(creation)
        except asyncio.CancelledError:
            await self._settle(self._undo_creation(creation))
            raise
        try:
            yield user_id
        except BaseException:
            await self._settle(self._delete_orphan(user_id))
            raise

    async def merge_attributes(
        self, user_id: str, attributes: Mapping[str, AttributeValues]
    ) -> KeycloakUser:
        """Change some attributes and keep the rest of the account.

        Reads the account, changes the attributes given and writes it back
        whole. Merges of the same user through this instance run one at a
        time; a change made elsewhere between the read and the write is
        overwritten, because Keycloak has no conditional update.

        Args:
            user_id (str): Keycloak's id.
            attributes (Mapping[str, AttributeValues]): Name to value or
                values. An empty list removes the attribute.

        Returns:
            KeycloakUser: The account after the change.

        Raises:
            ValueError: When ``user_id`` is not a path segment.
            KeycloakNotFoundError: When the account does not exist.
            KeycloakAttributesIgnoredError: When Keycloak did not store one
                of them. The others were stored.
            KeycloakRefusedError: When the realm's user profile refuses a
                value.
        """
        path = self._user_path(user_id)
        wanted = _attribute_lists(attributes)
        lock = self._merges.setdefault(user_id, asyncio.Lock())
        async with lock:
            account = await self._representation(user_id)
            current = account.get("attributes")
            merged: dict[str, JsonValue] = {
                **(current if isinstance(current, dict) else {}),
                **{name: [*values] for name, values in wanted.items()},
            }
            await self._transport.request(
                "PUT", path, body=_json_body({**account, "attributes": merged})
            )
            try:
                stored = await self.get_user(user_id)
            except KeycloakError as exc:
                exc.maybe_applied = True
                exc.details["maybe_applied"] = True
                raise
        ignored = _not_stored(wanted, stored.attributes)
        if ignored:
            raise KeycloakAttributesIgnoredError.for_attributes(
                ignored, maybe_applied=True
            )
        return stored

    async def list_realm_roles(self, user_id: str) -> list[str]:
        """List the realm roles assigned directly to a user.

        Args:
            user_id (str): Keycloak's id.

        Returns:
            list[str]: Role names, sorted, ``default-roles-<realm>`` included.

        Raises:
            ValueError: When ``user_id`` is not a path segment.
            KeycloakNotFoundError: When the account does not exist.
        """
        return sorted(await self._assigned(user_id))

    async def sync_realm_roles(
        self, user_id: str, *, desired: Sequence[str], managed: Sequence[str]
    ) -> KeycloakRoleChanges:
        """Make the user hold exactly ``desired``, among ``managed``.

        Grants what is missing first and revokes the excess afterwards, so a
        failure halfway leaves the user with more roles, not fewer; calling
        again finishes the job. A role outside ``managed`` is never touched,
        and ``default-roles-*`` is ignored in both lists.

        Args:
            user_id (str): Keycloak's id.
            desired (Sequence[str]): Roles the user should end up with.
            managed (Sequence[str]): Every role this call may change.

        Returns:
            KeycloakRoleChanges: What changed.

        Raises:
            ValueError: When ``desired`` has a role outside ``managed``;
                nothing is changed.
            KeycloakNotFoundError: When the account does not exist, or a role
                does not exist or may not be granted by the service account.
                Nothing is changed.
        """
        allowed = _assignable(managed, "managed")
        target = _assignable(desired, "desired")
        outside = sorted(set(target) - set(allowed))
        if outside:
            raise ValueError(f"desired roles outside managed: {', '.join(outside)}")
        assigned = await self._assigned(user_id)
        missing = [name for name in target if name not in assigned]
        excess = [name for name in allowed if name in assigned and name not in target]
        if missing:
            await self._grant(user_id, missing)
        if excess:
            await self._transport.request(
                "DELETE",
                f"{self._user_path(user_id)}/role-mappings/realm",
                body=self._role_body(excess, assigned),
            )
        return KeycloakRoleChanges(granted=tuple(missing), revoked=tuple(excess))

    async def send_required_actions(
        self,
        user_id: str,
        actions: Sequence[str],
        *,
        client_id: str | None = None,
        redirect_uri: str | None = None,
        lifespan_seconds: int | None = None,
    ) -> None:
        """E-mail the user a link to perform some actions.

        ``["UPDATE_PASSWORD"]`` is the password change. The realm needs a
        mail server and the user an e-mail address.

        Args:
            user_id (str): Keycloak's id.
            actions (Sequence[str]): Aliases of the required actions.
            client_id (str | None): Client the user goes back to.
            redirect_uri (str | None): Where, among that client's valid URIs.
                Needs ``client_id``.
            lifespan_seconds (int | None): Validity of the link; ``None``
                keeps the realm's.

        Raises:
            ValueError: When ``actions`` is empty or ``user_id`` is not a
                path segment.
            KeycloakNotFoundError: When the account does not exist.
            KeycloakRefusedError: When the user has no e-mail or an action is
                unknown.
            KeycloakError: When Keycloak could not send the e-mail.
        """
        names = _names(actions, "actions")
        if not names:
            raise ValueError("actions must not be empty")
        optional: dict[str, str | int | None] = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "lifespan": lifespan_seconds,
        }
        await self._transport.request(
            "PUT",
            f"{self._user_path(user_id)}/execute-actions-email",
            params={key: value for key, value in optional.items() if value is not None},
            body=_json_body([*names]),
        )

    async def _provision(self, user: KeycloakNewUser, roles: list[str]) -> str:
        """Create an account with its roles, or leave nothing behind.

        Args:
            user (KeycloakNewUser): The account.
            roles (list[str]): Roles to grant.

        Returns:
            str: Keycloak's id.
        """
        try:
            user_id = await self.create_user(user)
        except KeycloakError as exc:
            if exc.maybe_applied:
                _logger.critical(
                    "Keycloak did not confirm the creation of an account in realm "
                    "%s; it may exist without a local record",
                    self.realm,
                    exc_info=exc,
                )
            raise
        if roles:
            try:
                await self._grant(user_id, roles)
            except BaseException:
                await self._settle(self._delete_orphan(user_id))
                raise
        return user_id

    async def _undo_creation(self, creation: asyncio.Task[str]) -> None:
        """Wait for an abandoned creation and delete what it made.

        Args:
            creation (asyncio.Task[str]): The running :meth:`_provision`.
        """
        await asyncio.wait({creation})
        if not creation.cancelled() and creation.exception() is None:
            await self._delete_orphan(creation.result())

    async def _delete_orphan(self, user_id: str) -> None:
        """Delete an account whose local side failed, without raising.

        Args:
            user_id (str): Keycloak's id.
        """
        try:
            await self.delete_user(user_id)
        except KeycloakNotFoundError:
            return
        except BaseException as exc:
            _logger.critical(
                "Keycloak account %s in realm %s was left without a local record: "
                "deleting it failed",
                user_id,
                self.realm,
                exc_info=exc,
            )
            if not isinstance(exc, Exception):
                raise

    async def _settle(self, cleanup: Coroutine[object, object, None]) -> None:
        """Run a cleanup in its own task, so a cancellation cannot stop it.

        Waits for the end unless the caller is cancelled again. Cancel scopes
        such as ``anyio``'s cancel at every ``await``; waiting through that
        would spin the event loop for as long as Keycloak takes.

        Args:
            cleanup (Coroutine[object, object, None]): The cleanup.
        """
        task = asyncio.create_task(cleanup)
        self._cleanups.add(task)
        task.add_done_callback(self._cleanups.discard)
        with suppress(asyncio.CancelledError):
            await asyncio.shield(task)

    async def _grant(self, user_id: str, names: list[str]) -> None:
        """Assign roles the user does not have yet.

        Args:
            user_id (str): Keycloak's id.
            names (list[str]): Role names.

        Raises:
            KeycloakNotFoundError: When one is not available; none is granted.
        """
        path = f"{self._user_path(user_id)}/role-mappings/realm"
        available = await self._role_ids(f"{path}/available")
        unknown = [name for name in names if name not in available]
        if unknown:
            raise KeycloakNotFoundError.build(
                upstream_status=404,
                reason="role_not_available",
                message="Roles that do not exist or that this client may not "
                f"grant: {', '.join(unknown)}",
            )
        await self._transport.request(
            "POST", path, body=self._role_body(names, available)
        )

    async def _assigned(self, user_id: str) -> dict[str, str]:
        """Read the roles assigned directly to a user.

        Args:
            user_id (str): Keycloak's id.

        Returns:
            dict[str, str]: Role name to role id.
        """
        return await self._role_ids(f"{self._user_path(user_id)}/role-mappings/realm")

    async def _role_ids(self, path: str) -> dict[str, str]:
        """Read a listing of roles.

        Args:
            path (str): The listing.

        Returns:
            dict[str, str]: Role name to role id.
        """
        response = await self._transport.request("GET", path)
        return {
            str(role.get("name")): str(role.get("id"))
            for role in self._objects(response)
        }

    @staticmethod
    def _role_body(names: list[str], ids: Mapping[str, str]) -> SecretBytes:
        """Encode the roles of a grant or a revocation.

        Args:
            names (list[str]): Role names.
            ids (Mapping[str, str]): Role name to role id.

        Returns:
            SecretBytes: The encoded JSON.
        """
        return _json_body([{"id": ids[name], "name": name} for name in names])

    @staticmethod
    def _user_path(user_id: str) -> str:
        """Build the path of one user.

        Args:
            user_id (str): Keycloak's id.

        Returns:
            str: The path under the realm.
        """
        return f"/users/{path_segment(user_id, 'user_id')}"

    async def _representation(self, user_id: str) -> dict[str, JsonValue]:
        """Read one account exactly as Keycloak answers it.

        Args:
            user_id (str): Keycloak's id.

        Returns:
            dict[str, JsonValue]: The representation.
        """
        response = await self._transport.request("GET", self._user_path(user_id))
        body = read_json(response)
        if not isinstance(body, dict):
            raise self._malformed(response)
        return body

    def _objects(self, response: httpx.Response) -> list[dict[str, JsonValue]]:
        """Read a listing of objects.

        Args:
            response (httpx.Response): The answer.

        Returns:
            list[dict[str, JsonValue]]: The objects.

        Raises:
            KeycloakError: When the answer is not a list.
        """
        body = read_json(response)
        if not isinstance(body, list):
            raise self._malformed(response)
        return [item for item in body if isinstance(item, dict)]

    @staticmethod
    def _malformed(response: httpx.Response) -> KeycloakError:
        """Build the error of an answer that is not what the API documents.

        Args:
            response (httpx.Response): The answer.

        Returns:
            KeycloakError: The error to raise.
        """
        return KeycloakError.build(
            upstream_status=response.status_code,
            reason="malformed_answer",
            message="Keycloak answered something that is not its Admin REST API",
        )

    @staticmethod
    def _parse_user(account: dict[str, JsonValue]) -> KeycloakUser:
        """Type one account.

        Args:
            account (dict[str, JsonValue]): The representation.

        Returns:
            KeycloakUser: The account.

        Raises:
            KeycloakError: When it lacks an id or a username.
        """
        try:
            return KeycloakUser.model_validate(account)
        except ValidationError:
            raise KeycloakError.build(
                reason="malformed_answer",
                message="Keycloak answered an account this client cannot read",
            ) from None


__all__: list[str] = [
    "DEFAULT_ROLES_PREFIX",
    "KEYCLOAK_ADMIN_SCOPE",
    "TOKEN_REFRESH_MARGIN_SECONDS",
    "KeycloakAdminClient",
]
