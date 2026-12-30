"""Tests of the WhatsApp contract schemas and of its lazy wiring."""

from __future__ import annotations

import subprocess
import sys

import pytest
from pydantic import ValidationError

from tempest_integrations.messaging.whatsapp import (
    WhatsAppConnectionStatus,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
    WhatsAppProviderNameEnum,
    WhatsAppSendResult,
)


def test_inbound_text_keeps_surrounding_whitespace() -> None:
    """``text`` is content, so it is not stripped."""
    message = WhatsAppInboundMessage(
        provider="zap",
        account="a",
        message_id="m",
        sender="5586",
        type=WhatsAppMessageTypeEnum.TEXT,
        text="  oi  ",
    )
    assert message.text == "  oi  "
    assert message.type is WhatsAppMessageTypeEnum.TEXT


def test_inbound_defaults_are_empty() -> None:
    """Optional fields default to empty values, each ``raw`` its own dict."""
    first = WhatsAppInboundMessage(
        provider="zap", account="a", message_id="m", sender="5586", type="image"
    )
    second = WhatsAppInboundMessage(
        provider="zap", account="a", message_id="m2", sender="5586", type="image"
    )
    assert first.type is WhatsAppMessageTypeEnum.IMAGE
    assert (first.text, first.reply_id, first.mimetype, first.file_name) == (
        "",
        "",
        "",
        "",
    )
    assert (first.location, first.timestamp, first.sender_name) == (None, None, "")
    assert first.raw == {}
    assert first.raw is not second.raw


def test_results_dump_enum_members_as_strings() -> None:
    """Send and status results serialize to plain JSON values."""
    result = WhatsAppSendResult(
        provider=WhatsAppProviderNameEnum.ZAP, account="a", message_id=""
    )
    status = WhatsAppConnectionStatus(
        provider=WhatsAppProviderNameEnum.CLOUD_API,
        account="a",
        connected=True,
        state="CONNECTED",
    )
    assert result.model_dump(mode="json")["provider"] == "zap"
    assert status.model_dump(mode="json")["provider"] == "cloud_api"


def test_media_round_trips_bytes_through_json() -> None:
    """Binary content survives a JSON serialization."""
    media = WhatsAppMedia(content=b"\xff\xd8\xff\x00", mimetype="image/jpeg")
    loaded = WhatsAppMedia.model_validate_json(media.model_dump_json())
    assert loaded.content == b"\xff\xd8\xff\x00"


@pytest.mark.parametrize(
    ("latitude", "longitude"), [(91, 0), (-91, 0), (0, 181), (0, -181)]
)
def test_location_out_of_range_is_rejected(latitude: float, longitude: float) -> None:
    """Coordinates outside the globe are refused."""
    with pytest.raises(ValidationError):
        WhatsAppLocation(latitude=latitude, longitude=longitude)


def test_importing_whatsapp_does_not_load_zap_schemas() -> None:
    """The contract costs none of the zap gateway's generated models."""
    code = (
        "import sys\n"
        "import tempest_integrations.messaging.whatsapp as whatsapp\n"
        "whatsapp.WhatsAppProvider\n"
        "assert 'tempest_integrations.messaging.zap.schemas' not in sys.modules\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
