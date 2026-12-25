"""In-memory Keycloak behind the real admin client.

:class:`FakeKeycloakServer` answers the endpoints
:class:`~tempest_integrations.identity.keycloak.KeycloakAdminClient` calls, so
the retries, the token cache and the compensation under test are the real
ones. The answers were copied from Keycloak 26.8.4, and
``tests/integrations/identity/keycloak/test_live.py`` runs the same scenarios
against that server.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import httpx
from pydantic import JsonValue, SecretStr
from tempest_common.http import RetryPolicy

from tempest_integrations.identity.keycloak import KeycloakAdminClient

_ADMIN_RE: re.Pattern[str] = re.compile(r"^/admin/realms/[^/]+(/users.*)$")
"""The part of an admin path under the realm."""

_USER_RE: re.Pattern[str] = re.compile(r"^/users/([^/]+)(/.*)?$")
"""A user's id and what follows it."""

_REPLACED_FIELDS: tuple[str, ...] = ("email", "firstName", "lastName")
"""Fields a ``PUT`` clears when the body leaves them out."""

_KEPT_FIELDS: tuple[str, ...] = ("enabled", "emailVerified", "requiredActions")
"""Fields a ``PUT`` keeps when the body leaves them out."""


@dataclass(slots=True)
class _Failure:
    """One failure waiting for its request.

    Attributes:
        method (str): HTTP verb to match.
        path (str): Text the path must end with.
        failure (httpx.HTTPError | int): Exception to raise, or status.
        lose_answer (bool): Whether the request takes effect first.
    """

    method: str
    path: str
    failure: httpx.HTTPError | int
    lose_answer: bool


@dataclass(frozen=True, slots=True)
class KeycloakActionsEmail:
    """One required-actions e-mail :class:`FakeKeycloakServer` accepted.

    Attributes:
        user_id (str): The recipient.
        actions (tuple[str, ...]): The actions asked for.
        params (dict[str, str]): Query string: ``client_id``,
            ``redirect_uri`` and ``lifespan``, when given.
    """

    user_id: str
    actions: tuple[str, ...]
    params: dict[str, str]


def _refuse(status: int, message: str) -> httpx.Response:
    """Build a refusal in the ``errorMessage`` shape.

    Args:
        status (int): HTTP status.
        message (str): The message.

    Returns:
        httpx.Response: The answer.
    """
    return httpx.Response(status, json={"errorMessage": message})


class FakeKeycloakServer:
    """Stand-in for one realm of Keycloak.

    Like a new realm, it **drops** attributes nobody declared, with a success
    status. Pass ``declared_attributes``, or ``unmanaged_attributes=True`` for
    a realm whose policy lets administrators write any.

    Example:
        >>> server = FakeKeycloakServer(roles=["buyer"])
        >>> async with server.client() as admin:
        ...     user_id = await admin.create_user(KeycloakNewUser(username="ana"))
        >>> server.users[user_id]["username"]
        'ana'

    Attributes:
        realm (str): The realm it answers for.
        requests (list[str]): ``"METHOD /path"`` of each request, in order,
            without the realm prefix; the token request is ``"POST /token"``.
        emails (list[KeycloakActionsEmail]): Required-actions e-mails.
    """

    def __init__(
        self,
        *,
        realm: str = "demo",
        roles: Iterable[str] = (),
        declared_attributes: Iterable[str] = (),
        unmanaged_attributes: bool = False,
        token_lifetime: int = 300,
    ) -> None:
        """Start with no account.

        Args:
            realm (str): The realm.
            roles (Iterable[str]): Realm roles that exist, besides
                ``default-roles-<realm>``, which every user gets.
            declared_attributes (Iterable[str]): Attributes of the realm's
                user profile.
            unmanaged_attributes (bool): Whether any other is stored too.
            token_lifetime (int): ``expires_in`` of the tokens.
        """
        self.realm: str = realm
        self.requests: list[str] = []
        self.emails: list[KeycloakActionsEmail] = []
        self._default_role: str = f"default-roles-{realm}"
        self._roles: list[str] = [self._default_role, *roles]
        self._declared: frozenset[str] = frozenset(declared_attributes)
        self._unmanaged: bool = unmanaged_attributes
        self._token_lifetime: int = token_lifetime
        self._users: dict[str, dict[str, JsonValue]] = {}
        self._assigned: dict[str, list[str]] = {}
        self._tokens: set[str] = set()
        self._token_seq: int = 0
        self._user_seq: int = 0
        self._failures: list[_Failure] = []

    @property
    def users(self) -> Mapping[str, Mapping[str, JsonValue]]:
        """Return the accounts by id, as Keycloak represents them."""
        return {user_id: dict(account) for user_id, account in self._users.items()}

    def roles_of(self, user_id: str) -> list[str]:
        """List the roles assigned to a user, in the order granted.

        Args:
            user_id (str): The user's id.

        Returns:
            list[str]: Role names, without ``default-roles-<realm>``.
        """
        return [name for name in self._assigned[user_id] if name != self._default_role]

    def assign_role(self, user_id: str, name: str) -> None:
        """Assign a role as if somebody did it in the console.

        Args:
            user_id (str): The user's id.
            name (str): The role; created if the realm does not have it.
        """
        if name not in self._roles:
            self._roles.append(name)
        if name not in self._assigned[user_id]:
            self._assigned[user_id].append(name)

    def revoke_tokens(self) -> None:
        """Refuse every token issued so far with ``401``."""
        self._tokens.clear()

    def fail_next(
        self,
        method: str,
        path: str,
        failure: httpx.HTTPError | int,
        *,
        lose_answer: bool = False,
    ) -> None:
        """Make the next matching request fail, once.

        Args:
            method (str): HTTP verb.
            path (str): Text the path ends with, such as ``"/users"``,
                ``"/role-mappings/realm"`` or ``"/token"``. ``""`` matches any.
            failure (httpx.HTTPError | int): Exception to raise, such as
                ``httpx.ConnectError("down")``, or a status to answer.
            lose_answer (bool): Whether the request takes effect before the
                failure. ``False`` fails with nothing done.
        """
        self._failures.append(_Failure(method, path, failure, lose_answer))

    def client(
        self, *, retry_policy: RetryPolicy | None = None, scope: str | None = None
    ) -> KeycloakAdminClient:
        """Build a real client connected to this server.

        Args:
            retry_policy (RetryPolicy | None): ``None`` retries as the default
                policy does, without waiting.
            scope (str | None): As in ``KeycloakAdminClient``.

        Returns:
            KeycloakAdminClient: The client. The caller closes it.
        """
        return KeycloakAdminClient(
            base_url="http://keycloak.test",
            realm=self.realm,
            client_id="service",
            client_secret=SecretStr("service-secret"),
            scope=scope,
            retry_policy=retry_policy or RetryPolicy(backoff_initial_seconds=0.0),
            transport=httpx.MockTransport(self.handle),
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request; the handler of an ``httpx.MockTransport``.

        Args:
            request (httpx.Request): The request.

        Returns:
            httpx.Response: The answer.

        Raises:
            httpx.HTTPError: The one queued by :meth:`fail_next`.
        """
        match = _ADMIN_RE.match(request.url.path)
        path = "/token" if match is None else match.group(1)
        self.requests.append(f"{request.method} {path}")
        failure = self._pop_failure(request.method, path)
        if failure is None:
            return self._answer(request, path)
        if failure.lose_answer:
            self._answer(request, path)
        if isinstance(failure.failure, int):
            return httpx.Response(failure.failure)
        raise failure.failure

    def _pop_failure(self, method: str, path: str) -> _Failure | None:
        """Take the first queued failure this request matches.

        Args:
            method (str): HTTP verb.
            path (str): Path under the realm.

        Returns:
            _Failure | None: The failure, removed from the queue.
        """
        for index, queued in enumerate(self._failures):
            if queued.method == method and path.endswith(queued.path):
                return self._failures.pop(index)
        return None

    def _answer(self, request: httpx.Request, path: str) -> httpx.Response:
        """Route one request.

        Args:
            request (httpx.Request): The request.
            path (str): Path under the realm.

        Returns:
            httpx.Response: The answer.
        """
        if path == "/token":
            return self._issue_token()
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if token not in self._tokens:
            return httpx.Response(401, json={"error": "HTTP 401 Unauthorized"})
        body: JsonValue = json.loads(request.content) if request.content else None
        if path == "/users":
            if request.method == "POST" and isinstance(body, dict):
                return self._create(body, request.url)
            return self._find(request.url.params.get("username", ""))
        match = _USER_RE.match(path)
        if match is None or match.group(1) not in self._users:
            return httpx.Response(404, json={"error": "User not found"})
        user_id, rest = match.group(1), match.group(2) or ""
        if rest == "/execute-actions-email" and isinstance(body, list):
            return self._send_actions(user_id, body, dict(request.url.params))
        if rest.startswith("/role-mappings/realm"):
            return self._role_mappings(request.method, user_id, rest, body)
        return self._account(request.method, user_id, body)

    def _issue_token(self) -> httpx.Response:
        """Issue a token.

        Returns:
            httpx.Response: The answer of the token endpoint.
        """
        self._token_seq += 1
        token = f"fake-admin-token-{self._token_seq}"
        self._tokens.add(token)
        return httpx.Response(
            200, json={"access_token": token, "expires_in": self._token_lifetime}
        )

    def _create(self, body: dict[str, JsonValue], url: httpx.URL) -> httpx.Response:
        """Create an account.

        Args:
            body (dict[str, JsonValue]): The representation.
            url (httpx.URL): The collection's URL.

        Returns:
            httpx.Response: ``201`` with ``Location``, or ``409``.
        """
        username = str(body.get("username", "")).lower()
        for account in self._users.values():
            if body.get("email") and account.get("email") == body.get("email"):
                return _refuse(409, "User exists with same email")
            if account["username"] == username:
                return _refuse(409, "User exists with same username")
        self._user_seq += 1
        user_id = f"00000000-0000-4000-8000-{self._user_seq:012d}"
        account = {"id": user_id, "username": username, "enabled": False}
        account.update({"emailVerified": False, "requiredActions": []})
        fields = (*_REPLACED_FIELDS, *_KEPT_FIELDS)
        account.update({name: body[name] for name in fields if name in body})
        self._users[user_id] = account
        self._store_attributes(account, body.get("attributes"))
        self._assigned[user_id] = [self._default_role]
        return httpx.Response(201, headers={"Location": f"{url}/{user_id}"})

    def _find(self, username: str) -> httpx.Response:
        """Search by exact username.

        Args:
            username (str): The username, in any case.

        Returns:
            httpx.Response: A list with at most one account.
        """
        found = [
            account
            for account in self._users.values()
            if account["username"] == username.lower()
        ]
        return httpx.Response(200, json=found)

    def _account(self, method: str, user_id: str, body: JsonValue) -> httpx.Response:
        """Read, replace or delete one account.

        Args:
            method (str): HTTP verb.
            user_id (str): The user's id.
            body (JsonValue): The representation of a ``PUT``.

        Returns:
            httpx.Response: The answer.
        """
        if method == "DELETE":
            del self._users[user_id], self._assigned[user_id]
            return httpx.Response(204)
        account = self._users[user_id]
        if method == "GET" or not isinstance(body, dict):
            return httpx.Response(200, json=account)
        for name in _REPLACED_FIELDS:
            account.pop(name, None)
        for name in (*_REPLACED_FIELDS, *_KEPT_FIELDS):
            if name in body:
                account[name] = body[name]
        if "attributes" in body:
            self._store_attributes(account, body["attributes"])
        return httpx.Response(204)

    def _store_attributes(
        self, account: dict[str, JsonValue], attributes: JsonValue
    ) -> None:
        """Replace the attributes, dropping what the realm does not allow.

        Args:
            account (dict[str, JsonValue]): The stored account.
            attributes (JsonValue): Name to values.
        """
        sent = attributes if isinstance(attributes, dict) else {}
        stored: dict[str, JsonValue] = {
            name: [value for value in values if value]
            for name, values in sent.items()
            if isinstance(values, list)
            and any(values)
            and (self._unmanaged or name in self._declared)
        }
        account.pop("attributes", None)
        if stored:
            account["attributes"] = stored

    def _role_mappings(
        self, method: str, user_id: str, rest: str, body: JsonValue
    ) -> httpx.Response:
        """List, grant or revoke realm roles.

        Args:
            method (str): HTTP verb.
            user_id (str): The user's id.
            rest (str): The path after the user's id.
            body (JsonValue): Role representations.

        Returns:
            httpx.Response: The answer.
        """
        assigned = self._assigned[user_id]
        if method == "GET":
            available = rest.endswith("/available")
            names = [name for name in self._roles if (name in assigned) != available]
            roles = [{"id": f"role-{name}", "name": name} for name in names]
            return httpx.Response(200, json=roles)
        sent = body if isinstance(body, list) else []
        wanted = [str(role["name"]) for role in sent if isinstance(role, dict)]
        if any(name not in self._roles for name in wanted):
            return httpx.Response(404, json={"error": "Role not found"})
        kept = [name for name in assigned if name not in wanted]
        self._assigned[user_id] = kept if method == "DELETE" else [*kept, *wanted]
        return httpx.Response(204)

    def _send_actions(
        self, user_id: str, actions: list[JsonValue], params: dict[str, str]
    ) -> httpx.Response:
        """Accept a required-actions e-mail.

        Args:
            user_id (str): The user's id.
            actions (list[JsonValue]): Action aliases.
            params (dict[str, str]): Query string.

        Returns:
            httpx.Response: ``204``, or ``400`` without an address.
        """
        if not self._users[user_id].get("email"):
            return _refuse(400, "User email missing")
        names = tuple(str(action) for action in actions)
        self.emails.append(KeycloakActionsEmail(user_id, names, params))
        return httpx.Response(204)


__all__: list[str] = ["FakeKeycloakServer", "KeycloakActionsEmail"]
