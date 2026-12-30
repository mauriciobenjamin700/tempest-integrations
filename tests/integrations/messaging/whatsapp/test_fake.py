"""Tests of what only :class:`FakeWhatsAppProvider` does."""

from __future__ import annotations

import pytest

from tempest_integrations.errors import (
    WhatsAppMediaUnavailableError,
    WhatsAppWebhookSignatureError,
)
from tempest_integrations.messaging.whatsapp import (
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
)
from tempest_integrations.testing import (
    FAKE_WEBHOOK_TOKEN_HEADER,
    FakeSentMessage,
    FakeWhatsAppProvider,
    make_whatsapp_inbound,
)


def _image_message(message_id: str) -> WhatsAppInboundMessage:
    """Build a received image.

    Args:
        message_id (str): Its id.

    Returns:
        WhatsAppInboundMessage: The message.
    """
    return WhatsAppInboundMessage(
        provider="fake",
        account="fake",
        message_id=message_id,
        sender="5586",
        type=WhatsAppMessageTypeEnum.IMAGE,
    )


async def test_repeated_idempotency_key_records_one_send() -> None:
    """The second send with a key answers the first result."""
    provider = FakeWhatsAppProvider()
    first = await provider.send_text("5586", "a", idempotency_key="k")
    second = await provider.send_text("5586", "b", idempotency_key="k")
    third = await provider.send_text("5586", "c")
    assert first.message_id == second.message_id == "fake-1"
    assert third.message_id == "fake-2"
    assert [item.text for item in provider.sent] == ["a", "c"]


async def test_each_kind_of_send_is_recorded() -> None:
    """``sent`` keeps what a test needs to assert on."""
    provider = FakeWhatsAppProvider()
    image = WhatsAppMedia(content=b"x")
    location = WhatsAppLocation(latitude=1, longitude=2)
    await provider.send_image("+55 (86) 1", image, caption="c")
    await provider.send_location("5586", location, idempotency_key="k")
    assert provider.sent == [
        FakeSentMessage("image", "55861", "c", image, None, None, "fake-1"),
        FakeSentMessage("location", "5586", "", None, location, "k", "fake-2"),
    ]


async def test_download_media_answers_the_seeded_file() -> None:
    """Media is looked up by message id."""
    media = WhatsAppMedia(content=b"x", mimetype="image/png")
    provider = FakeWhatsAppProvider(media={"in-1": media})
    assert await provider.download_media(_image_message("in-1")) == media


async def test_download_media_of_unknown_id_is_unavailable() -> None:
    """An id with no seeded media is a missing resource."""
    provider = FakeWhatsAppProvider()
    with pytest.raises(WhatsAppMediaUnavailableError) as caught:
        await provider.download_media(_image_message("nope"))
    assert caught.value.message_id == "nope"


@pytest.mark.parametrize("connected", [True, False])
async def test_status_follows_the_constructor_flag(connected: bool) -> None:
    """``get_status`` reports what the fake was built with."""
    status = await FakeWhatsAppProvider(connected=connected).get_status()
    assert status.connected is connected


def test_built_body_parses_back_with_its_fields() -> None:
    """``make_whatsapp_inbound`` writes what ``parse_webhook`` reads."""
    provider = FakeWhatsAppProvider()
    location = WhatsAppLocation(latitude=1, longitude=2)
    body = make_whatsapp_inbound(
        sender="5511",
        text="",
        type=WhatsAppMessageTypeEnum.LOCATION,
        account="other",
        message_id="in-9",
        location=location,
    )
    headers = {FAKE_WEBHOOK_TOKEN_HEADER: "fake-token"}
    [message] = provider.parse_webhook(body, headers)
    assert (message.provider, message.account, message.message_id) == (
        "fake",
        "other",
        "in-9",
    )
    assert (message.sender, message.location) == ("5511", location)


def test_wrong_token_is_refused() -> None:
    """A token other than the configured one authenticates nothing."""
    headers = {FAKE_WEBHOOK_TOKEN_HEADER: "not-the-token"}
    with pytest.raises(WhatsAppWebhookSignatureError):
        FakeWhatsAppProvider().parse_webhook(make_whatsapp_inbound(), headers)


def test_signed_body_that_is_not_a_message_is_ignored() -> None:
    """Any other event reads as no message."""
    headers = {FAKE_WEBHOOK_TOKEN_HEADER: "fake-token"}
    assert FakeWhatsAppProvider().parse_webhook(b'{"event": "x"}', headers) == []
