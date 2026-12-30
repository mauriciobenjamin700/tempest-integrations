"""Location across the zap-api client: history, group reads, webhook, socket."""

from __future__ import annotations

from typing import Any

import pytest

from tempest_integrations.messaging.zap import (
    GroupMessage,
    HistoryMessage,
    MessageLocation,
    ZapOutboundKindEnum,
    parse_delivery,
)
from tempest_integrations.messaging.zap_ws import ServerMessageFramePayload
from tempest_integrations.testing import make_zap_inbound

_PIN: dict[str, Any] = {
    "latitude": -5.09,
    "longitude": -42.8,
    "name": None,
    "address": None,
    "live": False,
}
_HISTORY: dict[str, Any] = {
    "messageId": "M1",
    "direction": "incoming",
    "text": "oi",
    "mediaType": None,
    "timestamp": "2026-04-21T18:30:00.000Z",
}
_GROUP: dict[str, Any] = {
    **_HISTORY,
    "seq": 1,
    "participant": None,
    "participantNumber": None,
    "pushName": None,
    "hasMedia": False,
    "backfilled": False,
}
_FRAME: dict[str, Any] = {**_HISTORY, "remoteJid": "5511999999999@s.whatsapp.net"}


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (HistoryMessage, _HISTORY),
        (GroupMessage, _GROUP),
        (ServerMessageFramePayload, _FRAME),
    ],
)
def test_message_without_location_is_read(model: Any, payload: dict[str, Any]) -> None:
    """``null`` is what most messages carry; an older gateway omits the key."""
    assert model.model_validate({**payload, "location": None}).location is None
    assert model.model_validate(payload).location is None
    assert model.model_validate({**payload, "location": _PIN}).location.live is False


def test_webhook_carries_the_location() -> None:
    """The typed delivery exposes the pin."""
    body = make_zap_inbound(text=None, location=MessageLocation(**_PIN))
    inbound = parse_delivery(body.model_dump_json(by_alias=True).encode()).inbound
    assert inbound is not None
    assert inbound.location == MessageLocation(**_PIN)


def test_location_is_an_outbound_kind() -> None:
    """The status of a sent location names its kind."""
    assert ZapOutboundKindEnum("location") is ZapOutboundKindEnum.LOCATION
