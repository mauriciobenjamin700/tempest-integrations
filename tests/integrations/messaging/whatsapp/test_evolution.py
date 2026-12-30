"""Tests of what only :class:`EvolutionWhatsAppProvider` does."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

import httpx
import pytest
from tempest_common.http import HTTPClient, RetryPolicy

from tempest_integrations.errors import (
    WhatsAppMediaUnavailableError,
    WhatsAppRequestError,
    WhatsAppSendError,
)
from tempest_integrations.messaging.whatsapp import (
    EVOLUTION_TOKEN_HEADER,
    EvolutionWhatsAppProvider,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
)
from tempest_integrations.messaging.whatsapp.adapters._evolution_parse import (
    parse_evolution_payload,
)
from tempest_integrations.testing import make_evolution_webhook

_SECRET: str = "s3cret"


def _parse(body: bytes) -> list[WhatsAppInboundMessage]:
    """Parse a webhook body without authentication.

    Args:
        body (bytes): The JSON body.

    Returns:
        list[WhatsAppInboundMessage]: What it carries.
    """
    return parse_evolution_payload(json.loads(body))


def _provider(
    handler: Callable[[httpx.Request], httpx.Response],
) -> EvolutionWhatsAppProvider:
    """Build a provider over a fake transport.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Answers requests.

    Returns:
        EvolutionWhatsAppProvider: The provider.
    """
    http = HTTPClient(
        base_url="http://evolution.test",
        transport=httpx.MockTransport(handler),
        retry_policy=RetryPolicy(max_attempts=1),
    )
    return EvolutionWhatsAppProvider(http, instance="shop", webhook_token=_SECRET)


def _image_message(message_id: str = "EV1") -> WhatsAppInboundMessage:
    """Build a received image.

    Args:
        message_id (str): Its id.

    Returns:
        WhatsAppInboundMessage: The message.
    """
    return WhatsAppInboundMessage(
        provider="evolution",
        account="shop",
        message_id=message_id,
        sender="5586999990001",
        type=WhatsAppMessageTypeEnum.IMAGE,
    )


def test_lid_without_sender_pn_is_dropped() -> None:
    """A LID is not a phone number, so the message is not emitted."""
    assert _parse(make_evolution_webhook(sender_jid="987654@lid")) == []


def test_lid_with_sender_pn_uses_the_phone_number() -> None:
    """The real number comes from ``key.senderPn``."""
    body = make_evolution_webhook(
        sender_jid="987654@lid", sender_pn="5586999990001@s.whatsapp.net"
    )
    [message] = _parse(body)
    assert message.sender == "5586999990001"


def test_lid_with_remote_jid_alt_uses_the_phone_number() -> None:
    """Baileys 7 names the real number ``key.remoteJidAlt``."""
    payload = json.loads(make_evolution_webhook(sender_jid="987654@lid"))
    payload["data"]["key"]["remoteJidAlt"] = "5586999990001@s.whatsapp.net"
    [message] = parse_evolution_payload(payload)
    assert message.sender == "5586999990001"


def test_builder_remote_jid_alt_is_read_as_the_phone_number() -> None:
    """The builder emits ``key.remoteJidAlt``, the field Evolution 2.3.7 sends."""
    body = make_evolution_webhook(
        sender_jid="987654@lid",
        remote_jid_alt="5586999990001@s.whatsapp.net",
    )
    key = json.loads(body)["data"]["key"]
    assert key["remoteJidAlt"] == "5586999990001@s.whatsapp.net"
    assert "senderPn" not in key
    [message] = _parse(body)
    assert message.sender == "5586999990001"


def test_builder_default_instance_is_neutral() -> None:
    """The published builder names no consumer."""
    assert json.loads(make_evolution_webhook())["instance"] == "main"


def test_lid_whose_alternative_is_a_lid_is_dropped() -> None:
    """A second LID is no better than the first."""
    body = make_evolution_webhook(sender_jid="987654@lid", sender_pn="123@lid")
    assert _parse(body) == []


@pytest.mark.parametrize("jid", ["123@g.us", "status@broadcast", "1@newsletter"])
def test_non_contact_chats_yield_nothing(jid: str) -> None:
    """Groups, status and newsletters are not one-to-one messages."""
    assert _parse(make_evolution_webhook(sender_jid=jid)) == []


def test_own_message_yields_nothing() -> None:
    """What the number itself sent is not inbound."""
    assert _parse(make_evolution_webhook(from_me=True)) == []


def test_other_event_yields_nothing() -> None:
    """Only ``messages.upsert`` carries received messages."""
    assert _parse(make_evolution_webhook(event="messages.update")) == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"event": "messages.upsert", "data": []},
        {"event": "messages.upsert", "data": {"key": "x", "message": {}}},
    ],
)
def test_malformed_payload_yields_nothing(payload: dict[str, object]) -> None:
    """An unexpected shape is ignored, not an error."""
    assert parse_evolution_payload(payload) == []


@pytest.mark.parametrize(
    "message",
    [
        {},
        {"reactionMessage": {"text": "x"}},
        {"protocolMessage": {"type": 0}, "messageContextInfo": {}},
        {"senderKeyDistributionMessage": {}},
        {"ephemeralMessage": {"message": {"protocolMessage": {}}}},
        {"editedMessage": {"message": {"protocolMessage": {"type": 14}}}},
    ],
)
def test_reaction_yields_nothing(message: Mapping[str, object]) -> None:
    """Noise kinds are dropped, wrapped or not."""
    assert _parse(make_evolution_webhook(message=message)) == []


def test_sender_key_beside_text_keeps_the_text() -> None:
    """Key distribution is only noise when it comes alone."""
    body = make_evolution_webhook(
        message={"senderKeyDistributionMessage": {}, "conversation": "oi"}
    )
    [message] = _parse(body)
    assert message.text == "oi"


@pytest.mark.parametrize(
    "wrapper",
    [
        "ephemeralMessage",
        "viewOnceMessage",
        "viewOnceMessageV2",
        "documentWithCaptionMessage",
    ],
)
def test_ephemeral_wrapper_is_unwrapped(wrapper: str) -> None:
    """The wrapped message is typed by its content."""
    body = make_evolution_webhook(
        message={wrapper: {"message": {"extendedTextMessage": {"text": " oi "}}}}
    )
    [message] = _parse(body)
    assert message.type is WhatsAppMessageTypeEnum.TEXT
    assert message.text == " oi "


def test_envelope_fields_are_read() -> None:
    """Account, id, name, time and raw object come from the payload."""
    [message] = _parse(make_evolution_webhook(instance="shop", message_id="ABC"))
    assert message.provider == "evolution"
    assert message.account == "shop"
    assert message.message_id == "ABC"
    assert message.sender_name == "Contato"
    assert message.timestamp == datetime.fromtimestamp(1_780_000_000, UTC)
    assert message.raw["message"] == {"conversation": "oi"}


@pytest.mark.parametrize(
    ("key", "kind"),
    [
        ("imageMessage", WhatsAppMessageTypeEnum.IMAGE),
        ("videoMessage", WhatsAppMessageTypeEnum.VIDEO),
        ("audioMessage", WhatsAppMessageTypeEnum.AUDIO),
        ("stickerMessage", WhatsAppMessageTypeEnum.STICKER),
    ],
)
def test_media_kinds_carry_caption_and_mimetype(
    key: str, kind: WhatsAppMessageTypeEnum
) -> None:
    """Each media key maps to its type."""
    caption: str = "c" if key in {"imageMessage", "videoMessage"} else ""
    body = make_evolution_webhook(
        message={
            key: {"caption": caption, "mimetype": "x/y"},
            "messageContextInfo": {},
        }
    )
    [message] = _parse(body)
    assert message.type is kind
    assert message.mimetype == "x/y"
    assert message.text == caption


def test_document_keeps_its_file_name() -> None:
    """A document's text is its file name."""
    body = make_evolution_webhook(
        message={"documentMessage": {"fileName": "a.xlsx", "mimetype": "x/y"}}
    )
    [message] = _parse(body)
    assert message.type is WhatsAppMessageTypeEnum.DOCUMENT
    assert message.text == message.file_name == "a.xlsx"


def test_location_is_read() -> None:
    """Coordinates, name and address become a location."""
    body = make_evolution_webhook(
        message={
            "locationMessage": {
                "degreesLatitude": -5.0,
                "degreesLongitude": -42,
                "name": "Loja",
                "address": "Rua A",
            }
        }
    )
    [message] = _parse(body)
    assert message.location == WhatsAppLocation(
        latitude=-5, longitude=-42, name="Loja", address="Rua A"
    )


@pytest.mark.parametrize(
    "location",
    [
        {"degreesLongitude": 1},
        {"degreesLatitude": 1},
        {"degreesLatitude": 91, "degreesLongitude": 1},
    ],
)
def test_location_without_latitude_is_dropped(location: dict[str, int]) -> None:
    """A pin without a usable coordinate is not emitted."""
    body = make_evolution_webhook(message={"locationMessage": location})
    assert _parse(body) == []


@pytest.mark.parametrize(
    "message",
    [
        {"listResponseMessage": {"singleSelectReply": {"selectedRowId": "row-2"}}},
        {"buttonsResponseMessage": {"selectedButtonId": "row-2"}},
        {"templateButtonReplyMessage": {"selectedId": "row-2"}},
    ],
)
def test_list_reply_becomes_reply_with_row_id(
    message: Mapping[str, object],
) -> None:
    """Every interactive answer is a ``REPLY``."""
    [parsed] = _parse(make_evolution_webhook(message=message))
    assert parsed.type is WhatsAppMessageTypeEnum.REPLY
    assert parsed.reply_id == "row-2"


def test_unknown_message_kind_is_kept_as_unknown_with_raw() -> None:
    """A kind this version does not know still reaches the consumer."""
    body = make_evolution_webhook(message={"pollCreationMessage": {"name": "?"}})
    [message] = _parse(body)
    assert message.type is WhatsAppMessageTypeEnum.UNKNOWN
    assert message.raw["message"] == {"pollCreationMessage": {"name": "?"}}


@pytest.mark.parametrize("body", [b"not json", b"[1]", b"\xff"])
def test_authentic_body_that_is_not_a_json_object_yields_nothing(body: bytes) -> None:
    """A garbled delivery is logged and ignored."""
    provider = _provider(lambda request: httpx.Response(200))
    assert provider.parse_webhook(body, {EVOLUTION_TOKEN_HEADER: _SECRET}) == []


async def test_send_location_posts_the_pin() -> None:
    """The location goes as flat fields."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Accept the send.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The reply.
        """
        seen.append(request)
        return httpx.Response(201, json={"key": {"id": "m1"}})

    await _provider(handler).send_location(
        "+55 86 1", WhatsAppLocation(latitude=1, longitude=2, name="n", address="a")
    )
    assert seen[0].url.path == "/message/sendLocation/shop"
    assert json.loads(seen[0].content) == {
        "number": "55861",
        "name": "n",
        "address": "a",
        "latitude": 1.0,
        "longitude": 2.0,
    }


async def test_send_image_posts_base64_media() -> None:
    """The image goes in the body, base64 encoded."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Accept the send.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The reply.
        """
        seen.append(request)
        return httpx.Response(201, json={"key": {"id": "m1"}})

    image = WhatsAppMedia(content=b"\x00png", mimetype="image/png", file_name="a.png")
    await _provider(handler).send_image("5586", image, caption="c")
    assert seen[0].url.path == "/message/sendMedia/shop"
    assert json.loads(seen[0].content) == {
        "number": "5586",
        "mediatype": "image",
        "mimetype": "image/png",
        "caption": "c",
        "media": base64.b64encode(b"\x00png").decode("ascii"),
        "fileName": "a.png",
    }


@pytest.mark.parametrize("reply", [{}, {"key": "m1"}, []])
async def test_send_reply_without_a_key_is_send_error(reply: object) -> None:
    """A ``2xx`` that is not a send reply is not reported as sent."""
    provider = _provider(lambda request: httpx.Response(201, json=reply))
    with pytest.raises(WhatsAppSendError):
        await provider.send_text("5586", "oi")


async def test_open_circuit_on_send_is_send_error() -> None:
    """The circuit breaker's own exception does not escape."""
    http = HTTPClient(
        base_url="http://evolution.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
        failure_threshold=1,
    )
    provider = EvolutionWhatsAppProvider(http, instance="shop", webhook_token="t")
    for _ in range(2):
        with pytest.raises(WhatsAppSendError) as caught:
            await provider.send_text("5586", "oi")
    assert caught.value.upstream_status is None


async def test_download_media_returns_the_file() -> None:
    """The decrypted file comes back from the message key."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Serve the file.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The reply.
        """
        seen.append(request)
        return httpx.Response(
            201,
            json={
                "base64": base64.b64encode(b"file").decode("ascii"),
                "mimetype": "image/png",
                "fileName": "a.png",
            },
        )

    media = await _provider(handler).download_media(_image_message())
    assert media == WhatsAppMedia(
        content=b"file", mimetype="image/png", file_name="a.png"
    )
    assert seen[0].url.path == "/chat/getBase64FromMediaMessage/shop"
    assert json.loads(seen[0].content) == {
        "message": {"key": {"id": "EV1"}},
        "convertToMp4": False,
    }


async def test_download_media_empty_base64_is_unavailable() -> None:
    """An answer without content means the media is gone."""
    provider = _provider(lambda request: httpx.Response(201, json={"base64": ""}))
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_image_message())


@pytest.mark.parametrize("status", [400, 404])
async def test_download_media_missing_message_is_unavailable(status: int) -> None:
    """Evolution answers ``400`` or ``404`` for a message it does not have."""
    provider = _provider(lambda request: httpx.Response(status))
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_image_message())


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401),
        httpx.Response(500),
        httpx.Response(200, content=b"<html>"),
        httpx.Response(201, json={"base64": "not base64!"}),
    ],
)
async def test_download_media_failure_is_request_error(
    response: httpx.Response,
) -> None:
    """A read that fails or cannot be parsed is a request error."""
    provider = _provider(lambda request: response)
    with pytest.raises(WhatsAppRequestError):
        await provider.download_media(_image_message())


async def test_download_media_of_a_text_makes_no_request() -> None:
    """A message without media is refused locally."""

    def handler(request: httpx.Request) -> httpx.Response:
        """Fail the test.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: Never returns.

        Raises:
            AssertionError: Always.
        """
        raise AssertionError("unexpected request")

    message = _image_message()
    message.type = WhatsAppMessageTypeEnum.TEXT
    with pytest.raises(WhatsAppMediaUnavailableError):
        await _provider(handler).download_media(message)


async def test_status_500_raises_request_error() -> None:
    """A failed status read carries the upstream status."""
    provider = _provider(lambda request: httpx.Response(500))
    with pytest.raises(WhatsAppRequestError) as caught:
        await provider.get_status()
    assert caught.value.upstream_status == 500


@pytest.mark.parametrize("reply", [{"instance": {"state": "open"}}, {"state": "open"}])
async def test_status_open_is_connected(reply: dict[str, object]) -> None:
    """The state is read nested or at the top level."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Answer the state.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The reply.
        """
        seen.append(request)
        return httpx.Response(200, json=reply)

    status = await _provider(handler).get_status()
    assert status.connected is True
    assert status.state == "open"
    assert status.account == "shop"
    assert seen[0].url.path == "/instance/connectionState/shop"


async def test_status_close_is_disconnected() -> None:
    """Any state other than ``open`` is disconnected."""
    provider = _provider(
        lambda request: httpx.Response(200, json={"instance": {"state": "close"}})
    )
    status = await provider.get_status()
    assert status.connected is False
    assert status.state == "close"


async def test_status_without_a_state_is_request_error() -> None:
    """A reply without a state cannot be read."""
    provider = _provider(lambda request: httpx.Response(200, json={}))
    with pytest.raises(WhatsAppRequestError):
        await provider.get_status()


@pytest.mark.parametrize("message_id", ["", "   ", None])
def test_message_without_an_id_is_dropped(
    message_id: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    """The id is the deduplication key, and the log carries no payload."""
    payload = json.loads(make_evolution_webhook())
    if message_id is None:
        del payload["data"]["key"]["id"]
    else:
        payload["data"]["key"]["id"] = message_id
    assert parse_evolution_payload(payload) == []
    assert "without an id" in caplog.text
    assert "5586999990001" not in caplog.text
    assert "Contato" not in caplog.text


@pytest.mark.parametrize(
    "body",
    [
        b"[" * 200_000,
        (
            b'{"event":"messages.upsert","data":{"key":{"id":"a",'
            b'"remoteJid":"5586@s.whatsapp.net"},"message":'
            + b'{"ephemeralMessage":{"message":' * 2000
            + b'{"conversation":"oi"}'
            + b"}}" * 2000
            + b"}}"
        ),
    ],
    ids=["arrays", "wrappers"],
)
def test_deeply_nested_body_does_not_raise(body: bytes) -> None:
    """Nesting past any real message neither recurses nor delivers text."""
    provider = _provider(lambda request: httpx.Response(200))
    messages = provider.parse_webhook(body, {EVOLUTION_TOKEN_HEADER: _SECRET})
    assert all(item.type is WhatsAppMessageTypeEnum.UNKNOWN for item in messages)


async def test_deeply_nested_reply_is_an_unreadable_response() -> None:
    """A ``2xx`` too nested to decode is reported like any unreadable one."""
    provider = _provider(lambda request: httpx.Response(201, content=b"[" * 200_000))
    with pytest.raises(WhatsAppSendError):
        await provider.send_text("5586", "oi")
    with pytest.raises(WhatsAppRequestError):
        await provider.download_media(_image_message())


@pytest.mark.parametrize("failure", ["transport", "circuit"])
@pytest.mark.parametrize("operation", ["download_media", "get_status"])
async def test_read_without_an_answer_is_request_error(
    operation: str, failure: str
) -> None:
    """Neither a transport failure nor an open circuit escapes a read."""

    def handler(request: httpx.Request) -> httpx.Response:
        """Fail to connect, or answer ``503`` to trip the breaker.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The ``503``.

        Raises:
            httpx.ConnectError: For the transport failure.
        """
        if failure == "transport":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(503)

    http = HTTPClient(
        base_url="http://evolution.test",
        transport=httpx.MockTransport(handler),
        retry_policy=RetryPolicy(max_attempts=1),
        failure_threshold=1,
    )
    provider = EvolutionWhatsAppProvider(http, instance="shop", webhook_token="t")

    async def read() -> object:
        """Run the operation under test.

        Returns:
            object: What it returns.
        """
        if operation == "get_status":
            return await provider.get_status()
        return await provider.download_media(_image_message())

    if failure == "circuit":
        with pytest.raises(WhatsAppRequestError):
            await read()
    with pytest.raises(WhatsAppRequestError) as caught:
        await read()
    assert caught.value.upstream_status is None
