"""Readers of untrusted JSON the WhatsApp adapters share.

A webhook body or a provider's answer can hold anything where a field is
expected, so each reader turns a wrong shape into an empty value instead of
raising.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import cast

import httpx


def as_mapping(value: object) -> Mapping[str, object]:
    """Read a JSON value as an object.

    Args:
        value (object): Any JSON value.

    Returns:
        Mapping[str, object]: ``value`` when it is an object, else an empty one.
    """
    if isinstance(value, Mapping):
        return cast("Mapping[str, object]", value)
    return {}


def as_text(value: object) -> str:
    """Read a JSON value as a string.

    Args:
        value (object): Any JSON value.

    Returns:
        str: ``value`` when it is a string, else ``""``.
    """
    return value if isinstance(value, str) else ""


def epoch_datetime(value: object) -> datetime | None:
    """Read a timestamp in epoch seconds.

    Args:
        value (object): Epoch seconds, as a number or a string of digits.

    Returns:
        datetime | None: The moment in UTC, or ``None`` when absent or
        unreadable.
    """
    if not isinstance(value, int | float | str):
        return None
    try:
        return datetime.fromtimestamp(int(value), UTC)
    except (OSError, OverflowError, ValueError):
        return None


def json_object(response: httpx.Response) -> Mapping[str, object] | None:
    """Decode a response body.

    Args:
        response (httpx.Response): The response.

    Returns:
        Mapping[str, object] | None: The JSON object, or ``None`` when the body
        is not one.
    """
    try:
        body: object = response.json()
    except (ValueError, RecursionError):
        return None
    if not isinstance(body, dict):
        return None
    return cast("dict[str, object]", body)


__all__: list[str] = ["as_mapping", "as_text", "epoch_datetime", "json_object"]
