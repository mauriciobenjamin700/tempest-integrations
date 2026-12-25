"""Token cache, retries and error translation under ``KeycloakAdminClient``.

Three rules live here:

* **A write is sent once.** It is repeated only when the connection was never
  opened, or after a ``401``: in both cases Keycloak did nothing. Reads and
  the token request follow the ``RetryPolicy``.
* **One renewal at a time.** Concurrent callers wait for the same token
  request, and a ``401`` discards only the token that was refused.
* **No secret on the stack.** ``httpx`` and ``httpcore`` keep headers and
  bodies in local variables, which an error tracker that records locals would
  print. Exceptions leave :meth:`AdminTransport._attempt` without those
  frames, and the frames of this module hold secrets only as ``SecretStr``
  and ``SecretBytes``.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from typing import NoReturn
from urllib.parse import quote, urlencode

import httpx
from pydantic import JsonValue, SecretBytes, SecretStr
from tempest_common.http import HTTPClient, RetryPolicy

from tempest_integrations.identity.keycloak.errors import (
    KeycloakAuthError,
    KeycloakConflictError,
    KeycloakError,
    KeycloakNotFoundError,
    KeycloakRefusedError,
    KeycloakUnavailableError,
)

_NEVER_SENT: tuple[type[httpx.HTTPError], ...] = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
)
"""Failures that prove the server never received the request."""

_TRANSIENT: tuple[type[httpx.HTTPError], ...] = (
    httpx.TimeoutException,
    httpx.NetworkError,
    httpx.RemoteProtocolError,
)
"""Failures worth another attempt, the ones ``HTTPClient`` itself retries."""

_UNAVAILABLE_STATUSES: frozenset[int] = frozenset({502, 503, 504})
"""Statuses that mean nobody answered for Keycloak."""

_DEFAULT_TOKEN_LIFETIME: float = 60.0
"""Seconds assumed when the token answer has no ``expires_in``."""


_SHORTEST_SCRUBBED: int = 4
"""Secrets shorter than this are not scrubbed from Keycloak's messages.

A password refused for being ``"a"`` would otherwise come back as
``Inv[REDACTED]lid p[REDACTED]ssword``.
"""


def path_segment(value: str, label: str) -> str:
    """Encode an identifier as exactly one path segment.

    Args:
        value (str): The identifier.
        label (str): What it is, for the error message.

    Returns:
        str: The percent-encoded segment.

    Raises:
        ValueError: When it is empty, ``.`` or ``..``: the path would
            collapse and the request would reach another endpoint.
    """
    if value in {"", ".", ".."}:
        raise ValueError(f"invalid {label}: {value!r}")
    return quote(value, safe="")


def read_json(response: httpx.Response) -> JsonValue:
    """Decode the body of an answer, ``None`` when it is not JSON.

    Args:
        response (httpx.Response): The answer.

    Returns:
        JsonValue: The decoded body.
    """
    try:
        body: JsonValue = response.json()
    except ValueError:
        return None
    return body


def _scrub(text: str, secrets: tuple[SecretStr, ...]) -> str:
    """Remove known secrets from text that came from outside.

    Args:
        text (str): The text.
        secrets (tuple[SecretStr, ...]): Values that must not appear.

    Returns:
        str: The text with each one replaced by ``[REDACTED]``.
    """
    for secret in secrets:
        if len(secret) >= _SHORTEST_SCRUBBED:
            text = text.replace(secret.get_secret_value(), "[REDACTED]")
    return text


def _validation_message(entry: JsonValue) -> str | None:
    """Describe one user-profile violation, without the value it refused.

    Args:
        entry (JsonValue): ``{"field", "errorMessage", "params"}``.

    Returns:
        str | None: ``field: errorMessage``, or ``None`` for another shape.
    """
    if not isinstance(entry, dict) or not isinstance(entry.get("errorMessage"), str):
        return None
    name = entry.get("field")
    text = str(entry["errorMessage"])
    return f"{name}: {text}" if isinstance(name, str) else text


def upstream_message(
    response: httpx.Response, secrets: tuple[SecretStr, ...]
) -> tuple[str | None, str | None]:
    """Read Keycloak's reason and message from an error answer.

    Args:
        response (httpx.Response): The error answer.
        secrets (tuple[SecretStr, ...]): Values to scrub.

    Returns:
        tuple[str | None, str | None]: ``(reason, message)``. ``reason`` is
        the machine-readable ``error`` that comes with an
        ``error_description``.
    """
    body = read_json(response)
    if not isinstance(body, dict):
        return None, None
    errors = body.get("errors")
    entries = errors if isinstance(errors, list) else [body]
    violations = [text for text in map(_validation_message, entries) if text]
    if violations:
        return None, _scrub("; ".join(violations), secrets)
    error = body.get("error")
    description = body.get("error_description")
    if isinstance(description, str) and description:
        reason = _scrub(error, secrets) if isinstance(error, str) else None
        return reason, _scrub(description, secrets)
    return None, _scrub(error, secrets) if isinstance(error, str) else None


def error_for(
    response: httpx.Response, *, write: bool, secrets: tuple[SecretStr, ...]
) -> KeycloakError:
    """Translate an answer outside 2xx.

    Args:
        response (httpx.Response): The answer.
        write (bool): Whether the request changes state.
        secrets (tuple[SecretStr, ...]): Values to scrub from the message.

    Returns:
        KeycloakError: The error to raise.
    """
    status = response.status_code
    reason, message = upstream_message(response, secrets)
    kind: type[KeycloakError]
    if status in _UNAVAILABLE_STATUSES:
        kind = KeycloakUnavailableError
    elif status == 401:
        kind = KeycloakAuthError
    elif status == 404:
        kind = KeycloakNotFoundError
    elif status == 409:
        kind = KeycloakConflictError
    elif 400 <= status < 500:
        kind = KeycloakRefusedError
    else:
        kind = KeycloakError
    return kind.build(
        upstream_status=status,
        reason=reason,
        message=message,
        maybe_applied=write and status >= 500,
    )


def _strip(exc: BaseException, secrets: tuple[SecretStr, ...]) -> None:
    """Drop the traceback, the chain and any quoted secret, in place.

    The text matters too: the error for an illegal header quotes the header.

    Args:
        exc (BaseException): The exception about to be raised again.
        secrets (tuple[SecretStr, ...]): Values to scrub from its arguments.
    """
    exc.__cause__ = None
    exc.__context__ = None
    exc.__traceback__ = None
    exc.args = tuple(
        _scrub(item, secrets) if isinstance(item, str) else item for item in exc.args
    )


class AdminTransport:
    """Authenticated requests to one realm's Admin REST API."""

    def __init__(
        self,
        *,
        base_url: str,
        realm: str,
        client_id: str,
        client_secret: SecretStr,
        scope: str | None,
        timeout: float,
        retry_policy: RetryPolicy | None,
        refresh_margin_seconds: float,
        verify_tls: bool,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        """Initialize without any request.

        The breaker of ``HTTPClient`` stays off: once open it would also
        refuse the ``DELETE`` that undoes an account.

        Args:
            base_url (str): Keycloak's URL, without ``/admin`` or ``/realms``.
            realm (str): The realm.
            client_id (str): The confidential client.
            client_secret (SecretStr): Its secret.
            scope (str | None): ``scope`` of the token request.
            timeout (float): Seconds per request.
            retry_policy (RetryPolicy | None): For reads and the token.
            refresh_margin_seconds (float): How early the token is renewed.
            verify_tls (bool): Whether to verify the certificate.
            transport (httpx.AsyncBaseTransport | None): Transport override.
        """
        segment = path_segment(realm, "realm")
        self._admin_path: str = f"/admin/realms/{segment}"
        self._token_path: str = f"/realms/{segment}/protocol/openid-connect/token"
        self._client_id: str = client_id
        self._client_secret: SecretStr = client_secret
        self._scope: str | None = scope
        self._margin: float = refresh_margin_seconds
        self._policy: RetryPolicy = retry_policy or RetryPolicy()
        self._http: HTTPClient = HTTPClient(
            base_url=base_url,
            timeout=timeout,
            retry_policy=RetryPolicy(max_attempts=1),
            failure_threshold=0,
            default_headers={"Accept": "application/json"},
            verify_tls=verify_tls,
            transport=transport,
        )
        self._token: SecretStr | None = None
        self._renew_at: float = 0.0
        self._lock: asyncio.Lock = asyncio.Lock()

    async def aclose(self) -> None:
        """Close the connection pool."""
        await self._http.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int] | None = None,
        body: SecretBytes | None = None,
        secrets: tuple[SecretStr, ...] = (),
    ) -> httpx.Response:
        """Send one admin request, renewing a refused token once.

        Args:
            method (str): HTTP verb; every one but ``GET`` is a write.
            path (str): Path under ``/admin/realms/{realm}``.
            params (Mapping[str, str | int] | None): Query string.
            body (SecretBytes | None): JSON body.
            secrets (tuple[SecretStr, ...]): Secrets inside ``body``.

        Returns:
            httpx.Response: A 2xx answer.

        Raises:
            KeycloakError: For any other outcome.
        """
        write = method != "GET"
        token = await self._access_token()
        for renewed in (False, True):
            hidden = (*secrets, token, self._client_secret)
            response = await self._exchange(
                method,
                f"{self._admin_path}{path}",
                params=params,
                body=body,
                content_type="application/json",
                token=token,
                repeatable=not write,
                secrets=hidden,
            )
            if response.is_success:
                return response
            if response.status_code != 401 or renewed:
                break
            if self._token is token:
                self._token = None
            token = await self._access_token()
        raise error_for(response, write=write, secrets=hidden)

    async def _access_token(self) -> SecretStr:
        """Return the cached token, or request one when it is due.

        Returns:
            SecretStr: The access token.
        """
        if self._token is not None and time.monotonic() < self._renew_at:
            return self._token
        async with self._lock:
            if self._token is not None and time.monotonic() < self._renew_at:
                return self._token
            asked_at = time.monotonic()
            token, lifetime = await self._request_token()
            self._token = token
            self._renew_at = asked_at + lifetime - min(self._margin, lifetime / 2)
            return token

    async def _request_token(self) -> tuple[SecretStr, float]:
        """Run the client credentials grant.

        Returns:
            tuple[SecretStr, float]: The token and its lifetime in seconds.

        Raises:
            KeycloakAuthError: When Keycloak refuses the client.
            KeycloakUnavailableError: When it does not answer.
            KeycloakError: When the answer has no token.
        """
        secrets = (self._client_secret,)
        response = await self._exchange(
            "POST",
            self._token_path,
            params=None,
            body=self._token_form(),
            content_type="application/x-www-form-urlencoded",
            token=None,
            repeatable=True,
            secrets=secrets,
        )
        if response.is_success:
            granted = self._read_token(response)
            if granted is not None:
                return granted
            raise KeycloakError.build(
                upstream_status=response.status_code,
                reason="malformed_token",
                message="Keycloak answered the token request without a token",
            )
        if 400 <= response.status_code < 500:
            reason, message = upstream_message(response, secrets)
            raise KeycloakAuthError.build(
                upstream_status=response.status_code, reason=reason, message=message
            )
        raise error_for(response, write=False, secrets=secrets)

    def _token_form(self) -> SecretBytes:
        """Encode the form of the client credentials grant.

        Returns:
            SecretBytes: The body.
        """
        fields = {
            "grant_type": "client_credentials",
            "client_id": self._client_id,
            "client_secret": self._client_secret.get_secret_value(),
        }
        if self._scope is not None:
            fields["scope"] = self._scope
        return SecretBytes(urlencode(fields).encode())

    @staticmethod
    def _read_token(response: httpx.Response) -> tuple[SecretStr, float] | None:
        """Read the token out of a successful answer.

        Args:
            response (httpx.Response): The answer.

        Returns:
            tuple[SecretStr, float] | None: The token and its lifetime, or
            ``None`` when the answer has no token.
        """
        body = read_json(response)
        if not isinstance(body, dict):
            return None
        token = body.get("access_token")
        if not isinstance(token, str) or not token:
            return None
        lifetime = body.get("expires_in")
        seconds = lifetime if isinstance(lifetime, int | float) else None
        return SecretStr(token), float(seconds or _DEFAULT_TOKEN_LIFETIME)

    async def _exchange(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int] | None,
        body: SecretBytes | None,
        content_type: str,
        token: SecretStr | None,
        repeatable: bool,
        secrets: tuple[SecretStr, ...],
    ) -> httpx.Response:
        """Send a request, repeating it only while that cannot apply it twice.

        Args:
            method (str): HTTP verb.
            path (str): Path under the base URL.
            params (Mapping[str, str | int] | None): Query string.
            body (SecretBytes | None): Encoded body.
            content_type (str): Media type of ``body``.
            token (SecretStr | None): Bearer token.
            repeatable (bool): Whether sending it twice is harmless.
            secrets (tuple[SecretStr, ...]): Values to keep out of the error.

        Returns:
            httpx.Response: The answer, of any status.

        Raises:
            KeycloakUnavailableError: When no answer arrived.
        """
        attempt = 0
        while True:
            attempt += 1
            failure: httpx.HTTPError | None = None
            try:
                response = await self._attempt(
                    method, path, params, body, content_type, token, secrets
                )
            except httpx.HTTPError as exc:
                failure = exc
            last = attempt >= self._policy.max_attempts
            if failure is None:
                retry = repeatable and response.status_code in (
                    self._policy.retry_statuses
                )
                if last or not retry:
                    return response
            elif last or not self._may_repeat(failure, repeatable=repeatable):
                self._raise_unavailable(failure, repeatable)
            await asyncio.sleep(self._policy.sleep_for(attempt))

    def _may_repeat(self, failure: httpx.HTTPError, *, repeatable: bool) -> bool:
        """Decide whether a request without an answer is sent again.

        Args:
            failure (httpx.HTTPError): What happened.
            repeatable (bool): Whether sending it twice is harmless.

        Returns:
            bool: ``True`` to try again.
        """
        if isinstance(failure, _NEVER_SENT):
            return True
        if isinstance(failure, httpx.ReadTimeout):
            return repeatable and self._policy.retry_on_read_timeout
        return repeatable and isinstance(failure, _TRANSIENT)

    @staticmethod
    def _raise_unavailable(failure: httpx.HTTPError, repeatable: bool) -> NoReturn:
        """Raise the error of a request that got no answer.

        Args:
            failure (httpx.HTTPError): What happened, already stripped.
            repeatable (bool): ``False`` for a write.

        Raises:
            KeycloakUnavailableError: Always.
        """
        raise KeycloakUnavailableError.build(
            reason=type(failure).__name__,
            maybe_applied=not repeatable and not isinstance(failure, _NEVER_SENT),
        ) from failure

    async def _attempt(
        self,
        method: str,
        path: str,
        params: Mapping[str, str | int] | None,
        body: SecretBytes | None,
        content_type: str,
        token: SecretStr | None,
        secrets: tuple[SecretStr, ...],
    ) -> httpx.Response:
        """Send one request; an exception leaves without the HTTP frames.

        Args:
            method (str): HTTP verb.
            path (str): Path under the base URL.
            params (Mapping[str, str | int] | None): Query string.
            body (SecretBytes | None): Encoded body.
            content_type (str): Media type of ``body``.
            token (SecretStr | None): Bearer token.
            secrets (tuple[SecretStr, ...]): Values to keep out of the error.

        Returns:
            httpx.Response: The answer.

        Raises:
            BaseException: Whatever the HTTP client raised, cancellation
                included.
        """
        try:
            return await self._http.request(
                method,
                path,
                params=params,
                content=None if body is None else body.get_secret_value(),
                headers=self._headers(body, content_type, token),
            )
        except BaseException as exc:
            _strip(exc, secrets)
            raise

    @staticmethod
    def _headers(
        body: SecretBytes | None, content_type: str, token: SecretStr | None
    ) -> dict[str, str]:
        """Build the headers of one request.

        Args:
            body (SecretBytes | None): Encoded body.
            content_type (str): Media type of ``body``.
            token (SecretStr | None): Bearer token.

        Returns:
            dict[str, str]: The headers.
        """
        headers: dict[str, str] = {}
        if body is not None:
            headers["Content-Type"] = content_type
        if token is not None:
            headers["Authorization"] = f"Bearer {token.get_secret_value()}"
        return headers


__all__: list[str] = [
    "AdminTransport",
    "error_for",
    "path_segment",
    "read_json",
    "upstream_message",
]
