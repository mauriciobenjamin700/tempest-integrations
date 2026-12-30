"""Tests of the readers of untrusted JSON the WhatsApp adapters share."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from tempest_integrations.messaging.whatsapp._json import (
    as_mapping,
    as_text,
    epoch_datetime,
    json_object,
)


def test_as_mapping_keeps_an_object() -> None:
    """An object comes back as it is."""
    value: dict[str, object] = {"a": 1}
    assert as_mapping(value) is value


@pytest.mark.parametrize("value", [None, 1, "x", [1]])
def test_as_mapping_of_anything_else_is_empty(value: object) -> None:
    """A wrong shape reads as an empty object."""
    assert as_mapping(value) == {}


def test_as_text_keeps_a_string_unchanged() -> None:
    """Nothing is stripped."""
    assert as_text(" oi ") == " oi "


@pytest.mark.parametrize("value", [None, 1, b"x", ["x"]])
def test_as_text_of_anything_else_is_empty(value: object) -> None:
    """A wrong shape reads as ``""``."""
    assert as_text(value) == ""


@pytest.mark.parametrize("value", [1_780_000_000, "1780000000", 1_780_000_000.5])
def test_epoch_datetime_reads_seconds(value: object) -> None:
    """Numbers and strings of digits are accepted."""
    assert epoch_datetime(value) == datetime.fromtimestamp(1_780_000_000, UTC)


@pytest.mark.parametrize(
    "value", [None, [1], "x", float("inf"), float("nan"), 10**30, "9" * 5000]
)
def test_epoch_datetime_of_anything_else_is_none(value: object) -> None:
    """An unreadable moment raises nothing."""
    assert epoch_datetime(value) is None


def test_json_object_decodes_an_object() -> None:
    """A JSON object is returned."""
    assert json_object(httpx.Response(200, content=b'{"a": 1}')) == {"a": 1}


@pytest.mark.parametrize("content", [b"<html>", b"[1]", b"1", b"", b"\xff"])
def test_json_object_of_anything_else_is_none(content: bytes) -> None:
    """Invalid JSON and other JSON values are not an object."""
    assert json_object(httpx.Response(200, content=content)) is None


def test_json_object_survives_deep_nesting() -> None:
    """A body nested past the decoder's limit raises nothing."""
    assert json_object(httpx.Response(200, content=b"[" * 100_000)) is None
