"""Hosts, endpoints, scopes and HTTP client factory for the Instagram API.

Instagram publishing answers on two hosts, and the access token decides which:

* ``graph.instagram.com`` for tokens of *Instagram API with Instagram Login*,
  the flow :class:`~tempest_integrations.social.instagram.InstagramOAuthClient`
  implements;
* ``graph.facebook.com`` for tokens of *Instagram API with Facebook Login*,
  obtained by the application through Facebook's own OAuth.

The publishing endpoints have the same paths and fields on both.
"""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING

from tempest_common.http import HTTPClient, RetryPolicy

if TYPE_CHECKING:
    import httpx

INSTAGRAM_BASE_URL: str = "https://graph.instagram.com"
"""API host for Instagram Login tokens, without trailing slash."""

INSTAGRAM_FACEBOOK_BASE_URL: str = "https://graph.facebook.com"
"""API host for Facebook Login tokens, without trailing slash."""

INSTAGRAM_GRAPH_VERSION: str = "v27.0"
"""Default Graph API version, the latest one listed by Meta on 2027-01-01.

Override per client via the ``graph_version`` of :func:`instagram_http_client`.
"""

INSTAGRAM_AUTH_URL: str = "https://www.instagram.com/oauth/authorize"
"""Instagram Login consent page."""

INSTAGRAM_TOKEN_URL: str = "https://api.instagram.com/oauth/access_token"
"""Endpoint that swaps the callback ``code`` for a one-hour token."""

INSTAGRAM_LONG_LIVED_TOKEN_PATH: str = "/access_token"
"""Path that swaps a one-hour token for a 60-day one. Not versioned."""

INSTAGRAM_REFRESH_TOKEN_PATH: str = "/refresh_access_token"
"""Path that renews a 60-day token. Not versioned."""

INSTAGRAM_PUBLISHING_SCOPES: tuple[str, ...] = (
    "instagram_business_basic",
    "instagram_business_content_publish",
)
"""Instagram Login scopes needed to read the profile and publish."""

_GRAPH_VERSION_PATTERN: re.Pattern[str] = re.compile(r"^v\d{1,3}\.\d$")


def validate_instagram_graph_version(graph_version: str) -> str:
    """Validate a Graph API version such as ``"v27.0"``.

    Args:
        graph_version (str): Candidate version.

    Returns:
        str: The version without surrounding spaces.

    Raises:
        ValueError: When ``graph_version`` is not in the ``vN.N`` format.
    """
    normalized: str = graph_version.strip()
    if not _GRAPH_VERSION_PATTERN.fullmatch(normalized):
        raise ValueError(
            f"invalid Instagram graph_version {graph_version!r}: expected 'v27.0'"
        )
    return normalized


def instagram_http_client(
    access_token: str,
    *,
    graph_version: str = INSTAGRAM_GRAPH_VERSION,
    base_url: str = INSTAGRAM_BASE_URL,
    timeout: float = 30.0,
    retry_policy: RetryPolicy | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> HTTPClient:
    """Build an :class:`HTTPClient` for the Instagram publishing endpoints.

    The token travels in the ``Authorization`` header, never in the URL.

    Args:
        access_token (str): Token of the Instagram professional account.
        graph_version (str): Graph API version. Defaults to
            :data:`INSTAGRAM_GRAPH_VERSION`.
        base_url (str): API host without the version. Pass
            :data:`INSTAGRAM_FACEBOOK_BASE_URL` for a Facebook Login token.
        timeout (float): Per-request timeout in seconds. Must be positive
            and finite. Defaults to ``30.0``.
        retry_policy (RetryPolicy | None): Applied to every call made
            through the client. ``None`` sends each request once
            (``RetryPolicy(max_attempts=1)``): a policy does not tell a
            ``GET`` from a ``POST``, and a ``media_publish`` whose answer
            was lost may have published.
        transport (httpx.AsyncBaseTransport | None): Optional transport
            override (pass ``httpx.MockTransport`` in offline tests).

    Returns:
        HTTPClient: Ready-to-use HTTP client for
        :class:`~tempest_integrations.social.instagram.InstagramClient`.

    Raises:
        ValueError: When ``access_token`` or ``base_url`` is empty,
            ``graph_version`` is malformed, or ``timeout`` is not a finite
            positive number.
    """
    token: str = access_token.strip()
    if not token:
        raise ValueError("Instagram access_token must be a non-empty string")
    version: str = validate_instagram_graph_version(graph_version)
    normalized_base_url: str = base_url.strip().rstrip("/")
    if not normalized_base_url:
        raise ValueError("Instagram base_url must be a non-empty URL")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Instagram timeout must be a finite positive number")
    return HTTPClient(
        base_url=f"{normalized_base_url}/{version}",
        timeout=timeout,
        retry_policy=(
            RetryPolicy(max_attempts=1) if retry_policy is None else retry_policy
        ),
        default_headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        transport=transport,
    )


__all__: list[str] = [
    "INSTAGRAM_AUTH_URL",
    "INSTAGRAM_BASE_URL",
    "INSTAGRAM_FACEBOOK_BASE_URL",
    "INSTAGRAM_GRAPH_VERSION",
    "INSTAGRAM_LONG_LIVED_TOKEN_PATH",
    "INSTAGRAM_PUBLISHING_SCOPES",
    "INSTAGRAM_REFRESH_TOKEN_PATH",
    "INSTAGRAM_TOKEN_URL",
    "instagram_http_client",
    "validate_instagram_graph_version",
]
