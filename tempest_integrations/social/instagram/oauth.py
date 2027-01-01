"""Async OAuth client for *Instagram API with Instagram Login*.

The callback ``code`` gives a one-hour token; that one is swapped for a 60-day
token, which is renewed before it expires. There is no refresh token: renewing
takes the current token.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from pydantic import ValidationError
from tempest_common.http import HTTPClient, RetryPolicy

from tempest_integrations.social.instagram._transport import (
    call_instagram,
    invalid_response_error,
    redact_secrets_in_httpx_logs,
    unwrap_first,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_AUTH_URL,
    INSTAGRAM_BASE_URL,
    INSTAGRAM_GRAPH_VERSION,
    INSTAGRAM_LONG_LIVED_TOKEN_PATH,
    INSTAGRAM_PUBLISHING_SCOPES,
    INSTAGRAM_REFRESH_TOKEN_PATH,
    INSTAGRAM_TOKEN_URL,
    validate_instagram_graph_version,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramProfileSchema,
    InstagramShortLivedTokenSchema,
    InstagramTokenSchema,
)

if TYPE_CHECKING:
    import httpx


def _required(value: str, name: str) -> str:
    """Return ``value`` without surrounding spaces, refusing an empty one.

    Args:
        value (str): Candidate value.
        name (str): Name used in the error.

    Returns:
        str: The value.

    Raises:
        ValueError: When it is empty.
    """
    normalized: str = value.strip()
    if not normalized:
        raise ValueError(f"Instagram {name} must be a non-empty string")
    return normalized


class InstagramOAuthClient:
    """Sign a professional account in and keep its token alive.

    The long-lived endpoints take the token and the app secret in the query
    string. Creating this client masks both in the ``httpx`` log.

    Example:
        >>> oauth = InstagramOAuthClient(
        ...     client_id="app-id",
        ...     client_secret="app-secret",
        ... )
        >>> url = oauth.authorization_url(
        ...     redirect_uri="https://app.example.com/instagram/callback",
        ...     state="csrf-token",
        ... )
    """

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        auth_url: str = INSTAGRAM_AUTH_URL,
        token_url: str = INSTAGRAM_TOKEN_URL,
        api_base_url: str = INSTAGRAM_BASE_URL,
        graph_version: str = INSTAGRAM_GRAPH_VERSION,
        timeout: float = 30.0,
        retry_policy: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        enabled: bool = True,
    ) -> None:
        """Initialize the OAuth client.

        Args:
            client_id (str): Instagram App ID.
            client_secret (str): Instagram App Secret.
            auth_url (str): Consent page.
            token_url (str): Code exchange endpoint.
            api_base_url (str): API host, without the version.
            graph_version (str): Graph API version used by
                :meth:`get_profile`.
            timeout (float): Per-request timeout in seconds.
            retry_policy (RetryPolicy | None): ``None`` sends each request
                once: a ``code`` works a single time.
            transport (httpx.AsyncBaseTransport | None): Optional transport
                override (pass ``httpx.MockTransport`` in tests).
            enabled (bool): Kill-switch. When ``False``, every method raises
                :class:`~tempest_integrations.errors.IntegrationDisabledError`.

        Raises:
            ValueError: When a URL is empty, ``graph_version`` is malformed or
                ``timeout`` is not a finite positive number.
        """
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Instagram timeout must be a finite positive number")
        self._client_id: str = client_id.strip()
        self._client_secret: str = client_secret.strip()
        self._auth_url: str = _required(auth_url, "auth_url")
        self._token_url: str = _required(token_url, "token_url")
        self._api_base_url: str = _required(api_base_url, "api_base_url").rstrip("/")
        self._graph_version: str = validate_instagram_graph_version(graph_version)
        self._enabled: bool = enabled
        self._http: HTTPClient = HTTPClient(
            timeout=timeout,
            retry_policy=(
                RetryPolicy(max_attempts=1) if retry_policy is None else retry_policy
            ),
            default_headers={"Accept": "application/json"},
            transport=transport,
        )
        redact_secrets_in_httpx_logs()

    async def __aenter__(self) -> InstagramOAuthClient:
        """Enter async context and return ``self``.

        Returns:
            InstagramOAuthClient: This client instance.
        """
        return self

    async def __aexit__(self, *_: object) -> None:
        """Close the HTTP client on context exit."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying connection pool. Safe to call twice."""
        await self._http.aclose()

    def _ensure_enabled(self) -> None:
        """Refuse calls when the kill-switch is off.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
        """
        if not self._enabled:
            from tempest_integrations.errors import integration_disabled

            raise integration_disabled("instagram")

    def authorization_url(
        self,
        *,
        redirect_uri: str,
        state: str,
        scopes: Sequence[str] = INSTAGRAM_PUBLISHING_SCOPES,
    ) -> str:
        """Build the consent URL.

        Args:
            redirect_uri (str): Exact callback URL registered in the Meta app.
            state (str): Opaque CSRF token generated per attempt.
            scopes (Sequence[str]): Scopes to request. Defaults to
                :data:`INSTAGRAM_PUBLISHING_SCOPES`.

        Returns:
            str: URL to redirect the browser to.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``client_id``, ``redirect_uri``, ``state`` or
                ``scopes`` is empty or contains a blank entry.
        """
        self._ensure_enabled()
        cleaned: list[str] = list(
            dict.fromkeys(_required(scope, "OAuth scope") for scope in scopes)
        )
        if not cleaned:
            raise ValueError("Instagram OAuth requires at least one scope")
        query: str = urlencode(
            {
                "client_id": _required(self._client_id, "client_id"),
                "redirect_uri": _required(redirect_uri, "redirect_uri"),
                "response_type": "code",
                "scope": ",".join(cleaned),
                "state": _required(state, "OAuth state"),
            }
        )
        return f"{self._auth_url}?{query}"

    async def exchange_code(
        self, code: str, *, redirect_uri: str
    ) -> InstagramShortLivedTokenSchema:
        """Swap the callback ``code`` for a one-hour token.

        Args:
            code (str): Code of the callback. The ``#_`` Instagram appends is
                removed.
            redirect_uri (str): Same URL given to :meth:`authorization_url`.

        Returns:
            InstagramShortLivedTokenSchema: Token for
            :meth:`exchange_long_lived_token`.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When an argument or a credential is empty.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        body = await call_instagram(
            self._http,
            "POST",
            self._token_url,
            data={
                "client_id": _required(self._client_id, "client_id"),
                "client_secret": _required(self._client_secret, "client_secret"),
                "grant_type": "authorization_code",
                "redirect_uri": _required(redirect_uri, "redirect_uri"),
                "code": _required(code.strip().removesuffix("#_"), "code"),
            },
        )
        try:
            return InstagramShortLivedTokenSchema.model_validate(unwrap_first(body))
        except ValidationError:
            raise invalid_response_error() from None

    async def exchange_long_lived_token(
        self, short_lived_token: str
    ) -> InstagramTokenSchema:
        """Swap a one-hour token for a 60-day one.

        Args:
            short_lived_token (str): Token of :meth:`exchange_code`.

        Returns:
            InstagramTokenSchema: Token to store, encrypted.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When the token or ``client_secret`` is empty.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        return await self._long_lived(
            INSTAGRAM_LONG_LIVED_TOKEN_PATH,
            {
                "grant_type": "ig_exchange_token",
                "client_secret": _required(self._client_secret, "client_secret"),
                "access_token": _required(short_lived_token, "access_token"),
            },
        )

    async def refresh_long_lived_token(self, access_token: str) -> InstagramTokenSchema:
        """Renew a 60-day token for another 60 days.

        Instagram accepts a token that is at least 24 hours old and has not
        expired. An expired one needs a new sign-in.

        Args:
            access_token (str): Current token.

        Returns:
            InstagramTokenSchema: Token that replaces the stored one.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``access_token`` is empty.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        return await self._long_lived(
            INSTAGRAM_REFRESH_TOKEN_PATH,
            {
                "grant_type": "ig_refresh_token",
                "access_token": _required(access_token, "access_token"),
            },
        )

    async def _long_lived(
        self, path: str, params: dict[str, str]
    ) -> InstagramTokenSchema:
        """Call an endpoint that answers a 60-day token.

        Args:
            path (str): Endpoint path.
            params (dict[str, str]): Query string.

        Returns:
            InstagramTokenSchema: The token.

        Raises:
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        body = await call_instagram(
            self._http, "GET", f"{self._api_base_url}{path}", params=params
        )
        try:
            return InstagramTokenSchema.model_validate(body)
        except ValidationError:
            raise invalid_response_error() from None

    async def get_profile(self, access_token: str) -> InstagramProfileSchema:
        """Read the account behind a token via ``GET /me``.

        Args:
            access_token (str): Token of the account.

        Returns:
            InstagramProfileSchema: ``user_id`` is the ``ig_user_id`` of the
            publishing methods.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``access_token`` is empty.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        body = await call_instagram(
            self._http,
            "GET",
            f"{self._api_base_url}/{self._graph_version}/me",
            params={"fields": "user_id,username"},
            headers={
                "Authorization": f"Bearer {_required(access_token, 'access_token')}"
            },
        )
        try:
            return InstagramProfileSchema.model_validate(unwrap_first(body))
        except ValidationError:
            raise invalid_response_error() from None


__all__: list[str] = ["InstagramOAuthClient"]
