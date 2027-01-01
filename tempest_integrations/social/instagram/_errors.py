"""Internal translation of Instagram responses into this package's errors."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import httpx

    from tempest_integrations.errors import InstagramApiError

_UNAUTHORIZED_CODES: frozenset[int] = frozenset({102, 190})
_RATE_LIMIT_CODES: frozenset[int] = frozenset({4, 17, 32, 341, 613, 80002})

_PUBLISHING_LIMIT_SUBCODE: int = 2207042
_ACCOUNT_RESTRICTED_SUBCODE: int = 2207050

_MEDIA_REASONS: dict[int, str] = {
    2207004: "image_too_large",
    2207009: "invalid_aspect_ratio",
    2207020: "container_expired",
    2207026: "unsupported_video_format",
    2207027: "container_not_ready",
    2207052: "media_unreachable",
}
"""Subcodes about the file or its container, from Meta's error-codes page."""

_OTHER_REASONS: dict[int, str] = {
    2207008: "container_temporary_error",
    2207010: "caption_too_long",
    2207040: "too_many_mentions",
    2207051: "action_blocked",
    2207057: "thumb_offset_out_of_range",
}
"""Subcodes that are neither a limit, a permission nor the file itself.

``2207051`` comes with code ``4``, but it is a restriction for suspected spam:
waiting for a rate limit to end does not lift it.
"""

_SUBCODE_PATTERN: re.Pattern[str] = re.compile(r"\b(2207\d{3})\b")


def _as_int(value: object) -> int | None:
    """Return ``value`` when it is an integer and not a boolean.

    Args:
        value (object): Decoded JSON value.

    Returns:
        int | None: The integer, or ``None``.
    """
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _retry_after(response: httpx.Response) -> float | None:
    """Read how long a limit lasts from the response headers.

    Args:
        response (httpx.Response): Non-2xx response from Instagram.

    Returns:
        float | None: Seconds from ``Retry-After`` or, without it, from the
        longest ``estimated_time_to_regain_access`` (minutes) in
        ``X-Business-Use-Case-Usage``. ``None`` when neither says.
    """
    try:
        seconds: float = float(response.headers.get("retry-after", ""))
    except ValueError:
        seconds = -1.0
    if math.isfinite(seconds) and seconds >= 0:
        return seconds
    try:
        usage: object = json.loads(
            response.headers.get("x-business-use-case-usage", "")
        )
    except ValueError:
        return None
    if not isinstance(usage, Mapping):
        return None
    minutes: list[int] = [
        value
        for entries in usage.values()
        if isinstance(entries, list)
        for entry in entries
        if isinstance(entry, Mapping)
        and (value := _as_int(entry.get("estimated_time_to_regain_access")))
    ]
    return max(minutes) * 60.0 if minutes else None


def instagram_response_error(
    response: httpx.Response, *, container_id: str | None = None
) -> InstagramApiError:
    """Build the typed error of a non-2xx Instagram response.

    Reads the Graph envelope (``{"error": {"code": ..., "error_subcode": ...}}``)
    and the OAuth one (``{"error_type": ..., "code": ...}``). Meta answers
    ``400`` to most refusals, so the code inside the body decides before the
    HTTP status.

    Args:
        response (httpx.Response): Non-2xx response from Instagram.
        container_id (str | None): The media container involved, if any.

    Returns:
        InstagramApiError: The error to raise.
    """
    from tempest_integrations.errors import (
        InstagramApiError,
        InstagramForbiddenError,
        InstagramMediaProcessingError,
        InstagramRateLimitError,
        InstagramUnauthorizedError,
    )

    try:
        body: object = response.json()
    except ValueError:
        body = None
    envelope: object = body.get("error") if isinstance(body, Mapping) else None
    error: Mapping[str, object] = envelope if isinstance(envelope, Mapping) else {}
    code: int | None = _as_int(error.get("code"))
    subcode: int | None = _as_int(error.get("error_subcode"))
    trace: object = error.get("fbtrace_id")
    status: int = response.status_code

    kind: type[InstagramApiError] = InstagramApiError
    reason: str = "upstream_error"
    if subcode == _PUBLISHING_LIMIT_SUBCODE:
        kind, reason = InstagramRateLimitError, "publishing_limit"
    elif subcode == _ACCOUNT_RESTRICTED_SUBCODE:
        kind, reason = InstagramForbiddenError, "account_restricted"
    elif subcode in _MEDIA_REASONS:
        kind, reason = InstagramMediaProcessingError, _MEDIA_REASONS[subcode]
    elif subcode in _OTHER_REASONS:
        reason = _OTHER_REASONS[subcode]
    elif code in _UNAUTHORIZED_CODES or status == 401:
        kind, reason = InstagramUnauthorizedError, "unauthorized"
    elif code in _RATE_LIMIT_CODES or status == 429:
        kind, reason = InstagramRateLimitError, "rate_limited"
    elif code == 10 or (code is not None and 200 <= code <= 299) or status == 403:
        kind, reason = InstagramForbiddenError, "forbidden"
    return kind.build(
        upstream_status=status,
        reason=reason,
        error_code=code,
        error_subcode=subcode,
        fbtrace_id=trace if isinstance(trace, str) else None,
        retry_after=(
            _retry_after(response) if kind is InstagramRateLimitError else None
        ),
        container_id=container_id,
    )


def container_failure_error(
    container_id: str, *, expired: bool, status: str | None
) -> InstagramApiError:
    """Build the error of a container that ended without being ready.

    Args:
        container_id (str): The container.
        expired (bool): Whether it expired instead of failing.
        status (str | None): Meta's ``status`` text. Only the subcode inside
            it is kept.

    Returns:
        InstagramApiError: The error to raise.
    """
    from tempest_integrations.errors import InstagramMediaProcessingError

    found: re.Match[str] | None = _SUBCODE_PATTERN.search(status or "")
    subcode: int | None = int(found.group(1)) if found else None
    reason: str = "container_expired" if expired else "processing_failed"
    if subcode is not None:
        reason = _MEDIA_REASONS.get(subcode, reason)
    return InstagramMediaProcessingError.build(
        reason=reason, error_subcode=subcode, container_id=container_id
    )


__all__: list[str] = ["container_failure_error", "instagram_response_error"]
