"""Tests of what only :class:`ZapWhatsAppProvider` does."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest

from tempest_integrations.errors import (
    WhatsAppInvalidRecipientError,
    WhatsAppMediaUnavailableError,
    WhatsAppRequestError,
    WhatsAppSendError,
)
from tempest_integrations.messaging.whatsapp import (
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
    ZapWhatsAppProvider,
)
from tempest_integrations.messaging.zap import (
    ZAP_WEBHOOK_SIGNATURE_HEADER,
    MessageLocation,
    ZapChatTypeEnum,
    ZapInboundMediaTypeEnum,
    ZapInboundMessage,
    zap_http_client,
)
from tempest_integrations.testing import (
    make_zap_inbound,
    make_zap_status,
    sign_zap_webhook,
)

_SECRET: str = "s3cret"
_RECIPIENT: str = "5586999990001"


def _provider(
    handler: Callable[[httpx.Request], httpx.Response],
) -> ZapWhatsAppProvider:
    """Build a provider over a fake transport.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Answers requests.

    Returns:
        ZapWhatsAppProvider: The provider.
    """
    http = zap_http_client(
        "http://zap.test", "key", transport=httpx.MockTransport(handler)
    )
    return ZapWhatsAppProvider(http, session="shop", webhook_secret=_SECRET)


def _accepted(requests: list[httpx.Request]) -> ZapWhatsAppProvider:
    """Build a provider whose gateway accepts every send.

    Args:
        requests (list[httpx.Request]): Receives each request made.

    Returns:
        ZapWhatsAppProvider: The provider.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        """Record the request and accept it.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The gateway's ``202``.
        """
        requests.append(request)
        return httpx.Response(
            202, json={"id": "out-1", "status": "queued", "deduped": False}
        )

    return _provider(handler)


def _parse(message: ZapInboundMessage) -> list[WhatsAppInboundMessage]:
    """Sign a delivery and parse it.

    Args:
        message (ZapInboundMessage): The message delivered.

    Returns:
        list[WhatsAppInboundMessage]: What the provider reads.
    """
    return _parse_body(message.model_dump_json(by_alias=True).encode())


def _parse_body(body: bytes) -> list[WhatsAppInboundMessage]:
    """Sign a raw body and parse it.

    Args:
        body (bytes): The body.

    Returns:
        list[WhatsAppInboundMessage]: What the provider reads.
    """
    provider = _provider(lambda request: httpx.Response(500))
    headers = {ZAP_WEBHOOK_SIGNATURE_HEADER: sign_zap_webhook(body, _SECRET)}
    return provider.parse_webhook(body, headers)


def _image(message_id: str = "M1") -> WhatsAppInboundMessage:
    """Build a received image.

    Args:
        message_id (str): Its id.

    Returns:
        WhatsAppInboundMessage: The message.
    """
    return WhatsAppInboundMessage(
        provider="zap",
        account="shop",
        message_id=message_id,
        sender=_RECIPIENT,
        type=WhatsAppMessageTypeEnum.IMAGE,
    )


async def test_null_id_from_gateway_is_empty_message_id() -> None:
    """A gateway without persistence accepts the send and names no row."""
    provider = _provider(
        lambda request: httpx.Response(
            202, json={"id": None, "status": None, "deduped": False}
        )
    )
    assert (await provider.send_text(_RECIPIENT, "oi")).message_id == ""


async def test_send_with_idempotency_key_forwards_header_and_retries() -> None:
    """The key goes on every attempt, which is what makes the retry safe."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Fail the first attempt and accept the second.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: ``503``, then ``202``.
        """
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(503)
        return httpx.Response(
            202, json={"id": "out-1", "status": "queued", "deduped": True}
        )

    result = await _provider(handler).send_text(_RECIPIENT, "oi", idempotency_key="k1")
    assert result.message_id == "out-1"
    assert [item.headers["idempotency-key"] for item in requests] == ["k1", "k1"]


async def test_image_goes_as_data_url_with_mimetype() -> None:
    """The MIME type travels in the data URL."""
    requests: list[httpx.Request] = []
    await _accepted(requests).send_image(
        _RECIPIENT, WhatsAppMedia(content=b"png", mimetype="image/png"), caption="foto"
    )
    assert requests[0].url.path == "/message/send-image-base64"
    body = json.loads(requests[0].content)
    encoded = base64.b64encode(b"png").decode()
    assert body == {
        "to": _RECIPIENT,
        "data": f"data:image/png;base64,{encoded}",
        "caption": "foto",
    }


async def test_send_location_posts_the_pin() -> None:
    """The point and its labels reach the gateway."""
    requests: list[httpx.Request] = []
    result = await _accepted(requests).send_location(
        "+55 (86) 99999-0001",
        WhatsAppLocation(latitude=-5.09, longitude=-42.8, name="Loja", address="Rua A"),
    )
    assert result.message_id == "out-1"
    assert requests[0].url.path == "/message/send-location"
    assert json.loads(requests[0].content) == {
        "to": _RECIPIENT,
        "latitude": -5.09,
        "longitude": -42.8,
        "name": "Loja",
        "address": "Rua A",
    }


async def test_send_location_omits_blank_labels() -> None:
    """The gateway refuses an empty name, so an absent one is not sent."""
    requests: list[httpx.Request] = []
    await _accepted(requests).send_location(
        _RECIPIENT, WhatsAppLocation(latitude=0, longitude=-42.8)
    )
    body = json.loads(requests[0].content)
    assert {key: value for key, value in body.items() if value is not None} == {
        "to": _RECIPIENT,
        "latitude": 0,
        "longitude": -42.8,
    }


async def test_message_over_a_gateway_limit_is_send_error() -> None:
    """A limit the generated model enforces surfaces as a contract error."""
    requests: list[httpx.Request] = []
    with pytest.raises(WhatsAppSendError) as caught:
        await _accepted(requests).send_location(
            _RECIPIENT, WhatsAppLocation(latitude=1, longitude=1, name="x" * 257)
        )
    assert caught.value.reason == "invalid name"
    assert requests == []


async def test_short_number_is_invalid_recipient() -> None:
    """Digits outside the length the gateway takes are not a phone number."""
    requests: list[httpx.Request] = []
    with pytest.raises(WhatsAppInvalidRecipientError):
        await _accepted(requests).send_text("123", "oi")
    assert requests == []


async def test_accepted_body_of_another_shape_is_send_error() -> None:
    """JSON that is not an accepted send is reported as unreadable."""
    provider = _provider(lambda request: httpx.Response(202, json={"ok": True}))
    with pytest.raises(WhatsAppSendError) as caught:
        await provider.send_text(_RECIPIENT, "oi")
    assert caught.value.reason == "unreadable response"


async def test_media_content_type_becomes_mimetype() -> None:
    """The MIME type drops its parameters, and the id is one path segment."""
    paths: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Serve the file.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The bytes.
        """
        paths.append(request.url.raw_path)
        return httpx.Response(
            200,
            content=b"jpeg",
            headers={"content-type": "image/jpeg; charset=binary"},
        )

    media = await _provider(handler).download_media(_image("A/B"))
    assert (media.content, media.mimetype) == (b"jpeg", "image/jpeg")
    assert paths == [b"/message/A%2FB/media"]


@pytest.mark.parametrize(
    "response", [httpx.Response(404), httpx.Response(200, content=b"")]
)
async def test_missing_media_is_unavailable(response: httpx.Response) -> None:
    """Media the gateway does not have is told apart from a failure."""
    with pytest.raises(WhatsAppMediaUnavailableError):
        await _provider(lambda request: response).download_media(_image())


@pytest.mark.parametrize("message_id", ["", ".", ".."])
async def test_unsafe_message_id_makes_no_request(message_id: str) -> None:
    """An id that would retarget the request is refused locally."""
    requests: list[httpx.Request] = []
    with pytest.raises(WhatsAppMediaUnavailableError):
        await _accepted(requests).download_media(_image(message_id))
    assert requests == []


async def test_media_refusal_is_request_error() -> None:
    """Any other refusal keeps its status."""
    with pytest.raises(WhatsAppRequestError) as caught:
        await _provider(lambda request: httpx.Response(401)).download_media(_image())
    assert caught.value.upstream_status == 401


@pytest.mark.parametrize(
    ("state", "connected"),
    [("connected", True), ("connecting", False), ("disconnected", False)],
)
async def test_status_reads_connection(state: str, connected: bool) -> None:
    """Only ``connected`` counts as connected."""
    status = await _provider(
        lambda request: httpx.Response(200, json={"status": state})
    ).get_status()
    assert (status.connected, status.state) == (connected, state)


@pytest.mark.parametrize(
    ("response", "upstream"),
    [(httpx.Response(401), 401), (httpx.Response(200, json={"status": "odd"}), None)],
)
async def test_unusable_status_is_request_error(
    response: httpx.Response, upstream: int | None
) -> None:
    """A refusal and an unknown state are both request errors."""
    with pytest.raises(WhatsAppRequestError) as caught:
        await _provider(lambda request: response).get_status()
    assert caught.value.upstream_status == upstream


def test_location_becomes_location_message() -> None:
    """A shared pin keeps its point, and ``raw`` keeps whether it is live."""
    [message] = _parse(
        make_zap_inbound(
            text=None,
            location=MessageLocation(
                latitude=-5.09, longitude=-42.8, name="Loja", address=None, live=True
            ),
        )
    )
    assert message.type is WhatsAppMessageTypeEnum.LOCATION
    assert message.text == ""
    assert message.location == WhatsAppLocation(
        latitude=-5.09, longitude=-42.8, name="Loja"
    )
    location = message.raw["location"]
    assert isinstance(location, dict)
    assert location["live"] is True


def test_text_message_from_gateway_without_new_fields() -> None:
    """A gateway older than location and session still delivers messages."""
    [message] = _parse_body(
        b'{"event":"message.received","messageId":"M1",'
        b'"from":"5511999999999@s.whatsapp.net","chatKey":"5511999999999",'
        b'"pushName":"Ana","text":" oi ","mediaType":null,"mediaUrl":null,'
        b'"timestamp":"2026-04-21T18:30:00.000Z"}'
    )
    assert message.type is WhatsAppMessageTypeEnum.TEXT
    assert message.text == " oi "
    assert message.location is None
    assert message.account == "shop"
    assert message.sender_name == "Ana"
    assert message.timestamp == datetime(2026, 4, 21, 18, 30, tzinfo=UTC)


def test_session_of_the_delivery_is_the_account() -> None:
    """The number that received the message wins over the configured one."""
    [message] = _parse(make_zap_inbound(session="north", chat_type=ZapChatTypeEnum.DM))
    assert message.account == "north"


@pytest.mark.parametrize("media_type", list(ZapInboundMediaTypeEnum))
def test_media_type_is_mapped(media_type: ZapInboundMediaTypeEnum) -> None:
    """Every media category of the gateway has a type in the contract."""
    [message] = _parse(make_zap_inbound(text="legenda", media_type=media_type))
    assert message.type.value == media_type.value
    assert message.text == "legenda"


def test_message_without_content_is_unknown() -> None:
    """A message with nothing readable is still announced."""
    [message] = _parse(make_zap_inbound(text=None))
    assert message.type is WhatsAppMessageTypeEnum.UNKNOWN


def test_group_message_yields_nothing() -> None:
    """The contract covers one-to-one conversations."""
    assert (
        _parse(
            make_zap_inbound(
                from_="120363000000000000@g.us", chat_type=ZapChatTypeEnum.GROUP
            )
        )
        == []
    )


def test_message_without_chat_key_yields_nothing() -> None:
    """A sender the gateway could not map to a number cannot be answered."""
    assert _parse(make_zap_inbound(from_="123@lid", chat_key=None)) == []


def test_status_callback_yields_nothing() -> None:
    """The status of a sent message is not a message."""
    assert _parse_body(make_zap_status().model_dump_json(by_alias=True).encode()) == []


@pytest.mark.parametrize("body", [b"[]", b"<html>", b'{"event":"message.edited"}'])
def test_invalid_delivery_yields_nothing(body: bytes) -> None:
    """An authentic body this version cannot read is not an error."""
    assert _parse_body(body) == []
