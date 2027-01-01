"""One request to Instagram, answered as a JSON object or a typed error."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

import httpx
from pydantic import JsonValue
from tempest_common.http import CircuitOpenError, HTTPClient

from tempest_integrations.social.instagram._errors import instagram_response_error

_SECRET_QUERY: re.Pattern[str] = re.compile(r"((?:access_token|client_secret)=)[^&\s]+")


class _RedactSecretQuery(logging.Filter):
    """Mask the secrets Instagram requires in the query string.

    ``httpx`` logs the full URL of every request at ``INFO``. The long-lived
    token endpoints take ``access_token`` and ``client_secret`` there.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Mask the secrets in the URL of the record.

        Args:
            record (logging.LogRecord): A record of the ``httpx`` logger.

        Returns:
            bool: Always True: the record is kept.
        """
        if isinstance(record.args, tuple):
            record.args = tuple(
                _SECRET_QUERY.sub(r"\1[redacted]", str(arg))
                if isinstance(arg, httpx.URL)
                else arg
                for arg in record.args
            )
        return True


_REDACTOR: _RedactSecretQuery = _RedactSecretQuery()


def redact_secrets_in_httpx_logs() -> None:
    """Attach the redactor to the ``httpx`` logger. Safe to call again."""
    logging.getLogger("httpx").addFilter(_REDACTOR)


async def call_instagram(
    http: HTTPClient,
    method: str,
    url: str,
    *,
    params: dict[str, str] | None = None,
    json: dict[str, JsonValue] | None = None,
    data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    container_id: str | None = None,
) -> Mapping[str, object]:
    """Send one request and return the decoded JSON object.

    Args:
        http (HTTPClient): Client to send it with.
        method (str): HTTP method.
        url (str): Path under the client's base URL, or an absolute URL.
        params (dict[str, str] | None): Query string.
        json (dict[str, JsonValue] | None): JSON body.
        data (dict[str, str] | None): Form body.
        headers (dict[str, str] | None): Extra headers.
        container_id (str | None): Media container to name in an error.

    Returns:
        Mapping[str, object]: The decoded object.

    Raises:
        InstagramApiError: When Instagram refuses the call, cannot be reached
            or answers something other than a JSON object.
    """
    from tempest_integrations.errors import InstagramApiError

    try:
        response: httpx.Response = await http.request(
            method, url, params=params, json=json, data=data, headers=headers
        )
    except (httpx.HTTPError, CircuitOpenError) as exc:
        raise InstagramApiError.build(
            reason="network_error",
            container_id=container_id,
            message="Could not reach Instagram",
        ) from exc
    if response.is_error:
        raise instagram_response_error(response, container_id=container_id)
    try:
        body: object = response.json()
    except ValueError:
        body = None
    if not isinstance(body, Mapping):
        raise invalid_response_error(response.status_code, container_id=container_id)
    return body


def invalid_response_error(
    upstream_status: int = 200, *, container_id: str | None = None
) -> Exception:
    """Build the error of a successful answer without the expected fields.

    Args:
        upstream_status (int): HTTP status of the answer.
        container_id (str | None): Media container to name in the error.

    Returns:
        Exception: An ``InstagramApiError`` with reason ``"invalid_response"``.
    """
    from tempest_integrations.errors import InstagramApiError

    return InstagramApiError.build(
        upstream_status=upstream_status,
        reason="invalid_response",
        container_id=container_id,
        message="Instagram answered without the expected fields",
    )


def unwrap_first(body: Mapping[str, object]) -> Mapping[str, object]:
    """Return the object inside ``{"data": [...]}``, or the body itself.

    Meta's guide shows ``/me`` and the code exchange wrapped in a ``data``
    list. Accepting the flat form too keeps the client working with either.

    Args:
        body (Mapping[str, object]): Decoded answer.

    Returns:
        Mapping[str, object]: The object with the fields.
    """
    data: object = body.get("data")
    if isinstance(data, list) and data and isinstance(data[0], Mapping):
        return data[0]
    return body


__all__: list[str] = [
    "call_instagram",
    "invalid_response_error",
    "redact_secrets_in_httpx_logs",
    "unwrap_first",
]
