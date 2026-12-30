"""Tests of what only :class:`CloudApiWhatsAppProvider` does."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

import httpx
import pytest
from tempest_common.http import HTTPClient, RetryPolicy

from tempest_integrations.errors import (
    WhatsAppMediaUnavailableError,
    WhatsAppOutsideWindowError,
    WhatsAppRequestError,
    WhatsAppSendError,
    WhatsAppWebhookSignatureError,
)
from tempest_integrations.messaging.whatsapp import (
    CLOUD_API_BASE_URL,
    CLOUD_API_SIGNATURE_HEADER,
    DEFAULT_GRAPH_VERSION,
    CloudApiWhatsAppProvider,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
)
from tempest_integrations.messaging.whatsapp.adapters._cloud_api_parse import (
    parse_cloud_api_payload,
)
from tempest_integrations.testing import (
    make_cloud_api_webhook,
    sign_cloud_api_webhook,
)

_SECRET: str = "s3cret"
_VERIFY: str = "v3rify"
_NUMBER_ID: str = "1234567890"
_MEDIA_URL: str = (
    "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=9&ext=1&hash=x"
)


def _provider(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    verify_token: str = _VERIFY,
    app_secret: str = _SECRET,
    max_attempts: int = 1,
) -> CloudApiWhatsAppProvider:
    """Build a provider over a fake transport.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Answers requests.
        verify_token (str): Token of the ``GET`` handshake.
        app_secret (str): Secret that signs webhooks.
        max_attempts (int): Retry policy of the client.

    Returns:
        CloudApiWhatsAppProvider: The provider.
    """
    http = HTTPClient(
        base_url=CLOUD_API_BASE_URL,
        default_headers={"Authorization": "Bearer token"},
        transport=httpx.MockTransport(handler),
        retry_policy=RetryPolicy(max_attempts=max_attempts, backoff_max_seconds=0),
    )
    return CloudApiWhatsAppProvider(
        http,
        phone_number_id=_NUMBER_ID,
        app_secret=app_secret,
        verify_token=verify_token,
    )


def _scripted(
    *responses: httpx.Response,
) -> tuple[CloudApiWhatsAppProvider, list[httpx.Request]]:
    """Build a provider answered by a fixed sequence of responses.

    Args:
        *responses (httpx.Response): One per request, in order.

    Returns:
        tuple[CloudApiWhatsAppProvider, list[httpx.Request]]: The provider and
        the requests it makes.
    """
    queue: list[httpx.Response] = list(responses)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Record the request and answer the next response.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: The next scripted response.
        """
        requests.append(request)
        return queue.pop(0)

    return _provider(handler), requests


def _sent() -> httpx.Response:
    """Build Cloud API's reply to an accepted send.

    Returns:
        httpx.Response: The reply.
    """
    return httpx.Response(200, json={"messages": [{"id": "wamid.OUT"}]})


def _media_message(media_id: object = "555") -> WhatsAppInboundMessage:
    """Build a received image.

    Args:
        media_id (object): Value of ``raw["media_id"]``; ``None`` leaves it out.

    Returns:
        WhatsAppInboundMessage: The message.
    """
    return WhatsAppInboundMessage(
        provider="cloud_api",
        account=_NUMBER_ID,
        message_id="wamid.IN1",
        sender="5586999990001",
        type=WhatsAppMessageTypeEnum.IMAGE,
        file_name="a.jpg",
        raw={} if media_id is None else {"media_id": media_id},
    )


def _parse(body: bytes) -> list[WhatsAppInboundMessage]:
    """Parse a webhook body without authentication.

    Args:
        body (bytes): The JSON body.

    Returns:
        list[WhatsAppInboundMessage]: What it carries.
    """
    return parse_cloud_api_payload(json.loads(body))


def _one(message: Mapping[str, object]) -> WhatsAppInboundMessage:
    """Parse a webhook carrying one message.

    Args:
        message (Mapping[str, object]): The message's content fields.

    Returns:
        WhatsAppInboundMessage: The only message parsed.
    """
    [parsed] = _parse(make_cloud_api_webhook(message=message))
    return parsed


def test_base_url_names_the_version() -> None:
    """The base URL is Graph at the default version."""
    assert f"https://graph.facebook.com/{DEFAULT_GRAPH_VERSION}" == CLOUD_API_BASE_URL


async def test_text_send_body() -> None:
    """The body is the one Graph documents."""
    provider, requests = _scripted(_sent())
    await provider.send_text("+55 (86) 99999-0001", "oi")
    assert requests[0].url.path == f"/{DEFAULT_GRAPH_VERSION}/{_NUMBER_ID}/messages"
    assert json.loads(requests[0].content) == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "5586999990001",
        "type": "text",
        "text": {"body": "oi"},
    }


async def test_location_send_body() -> None:
    """A pin carries the four fields."""
    provider, requests = _scripted(_sent())
    await provider.send_location(
        "5586999990001",
        WhatsAppLocation(latitude=1.5, longitude=-2, name="n", address="a"),
    )
    body = json.loads(requests[0].content)
    assert body["type"] == "location"
    assert body["location"] == {
        "latitude": 1.5,
        "longitude": -2.0,
        "name": "n",
        "address": "a",
    }


async def test_image_uploads_then_sends_media_id() -> None:
    """The file is uploaded, then referenced by the id Graph answered."""
    provider, requests = _scripted(httpx.Response(200, json={"id": "M9"}), _sent())
    result = await provider.send_image(
        "5586999990001",
        WhatsAppMedia(content=b"PNGDATA", mimetype="image/png"),
        caption="olha",
    )
    upload, send = requests
    assert upload.url.path.endswith(f"/{_NUMBER_ID}/media")
    assert upload.headers["content-type"].startswith("multipart/form-data")
    assert b"PNGDATA" in upload.content
    assert b'filename="image.jpg"' in upload.content
    assert b'name="messaging_product"' in upload.content
    assert b"image/png" in upload.content
    assert json.loads(send.content)["image"] == {"id": "M9", "caption": "olha"}
    assert result.message_id == "wamid.OUT"


@pytest.mark.parametrize(
    "upload",
    [
        httpx.Response(200, json={}),
        httpx.Response(200, json={"id": " "}),
        httpx.Response(500),
    ],
)
async def test_failed_upload_sends_nothing(upload: httpx.Response) -> None:
    """Without a media id there is no second request."""
    provider, requests = _scripted(upload)
    with pytest.raises(WhatsAppSendError):
        await provider.send_image("5586999990001", WhatsAppMedia(content=b"x"))
    assert len(requests) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"messages": []},
        {"messages": [{}]},
        {"messages": [{"id": ""}]},
        {"messages": "x"},
    ],
)
async def test_success_without_id_is_not_sent(body: dict[str, object]) -> None:
    """A ``200`` without the message id is a failed send."""
    provider, _ = _scripted(httpx.Response(200, json=body))
    with pytest.raises(WhatsAppSendError):
        await provider.send_text("5586999990001", "oi")


async def test_outside_window_code_maps_to_its_error() -> None:
    """Graph's re-engagement code has its own class."""
    provider, _ = _scripted(
        httpx.Response(400, json={"error": {"code": 131047, "message": "late"}})
    )
    with pytest.raises(WhatsAppOutsideWindowError) as caught:
        await provider.send_text("5586999990001", "oi")
    assert caught.value.provider_code == "131047"
    assert caught.value.upstream_status == 400
    assert caught.value.reason == "late"


async def test_other_graph_error_is_send_error_with_code() -> None:
    """Every other code stays a plain send error."""
    provider, _ = _scripted(
        httpx.Response(401, json={"error": {"code": 190, "message": "token"}})
    )
    with pytest.raises(WhatsAppSendError) as caught:
        await provider.send_text("5586999990001", "oi")
    assert type(caught.value) is WhatsAppSendError
    assert caught.value.provider_code == "190"


@pytest.mark.parametrize(
    "content", [b"[]", b'{"error": 1}', b'{"error": {"code": "x"}}', b"[" * 100_000]
)
async def test_unreadable_error_body_has_no_code(content: bytes) -> None:
    """A refusal that is not Graph's shape still maps to a send error."""
    provider, _ = _scripted(httpx.Response(400, content=content))
    with pytest.raises(WhatsAppSendError) as caught:
        await provider.send_text("5586999990001", "oi")
    assert caught.value.provider_code == ""


async def test_media_is_downloaded_with_the_bearer() -> None:
    """Two GETs, the second to the URL Graph named."""
    provider, requests = _scripted(
        httpx.Response(200, json={"url": _MEDIA_URL, "mime_type": "image/jpeg"}),
        httpx.Response(200, content=b"bytes"),
    )
    media = await provider.download_media(_media_message())
    assert media == WhatsAppMedia(
        content=b"bytes", mimetype="image/jpeg", file_name="a.jpg"
    )
    assert requests[0].url.path == f"/{DEFAULT_GRAPH_VERSION}/555"
    assert str(requests[1].url) == _MEDIA_URL
    assert requests[1].headers["authorization"] == "Bearer token"


@pytest.mark.parametrize(
    "url",
    [
        "https://fbcdn.net.evil.example/x",
        "https://evil.example/x",
        "https://evilfbcdn.net/x",
        "https://evilfbsbx.com/x",
        "https://fbsbx.com.evil.net/x",
        "https://a.fbcdn.net@evil.example/x",
        "https://[oops/x",
        "https://a.fbcdn.net:abc/x",
        "//a.fbcdn.net/x",
    ],
)
async def test_media_url_on_foreign_host_is_refused_without_request(url: str) -> None:
    """The bearer only goes to a Meta host."""
    provider, requests = _scripted(httpx.Response(200, json={"url": url}))
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_media_message())
    assert len(requests) == 1


async def test_media_url_over_http_is_refused() -> None:
    """A Meta host over plain ``http`` does not get the bearer."""
    url = "http://lookaside.fbsbx.com/x"
    provider, requests = _scripted(httpx.Response(200, json={"url": url}))
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_media_message())
    assert len(requests) == 1


@pytest.mark.parametrize(
    "media_id",
    [None, "", 5, "https://evil.example/x", "//evil.example", "../me", "1/2", "1?a=b"],
)
async def test_unusable_media_id_makes_no_request(media_id: object) -> None:
    """The id is a path segment, never a URL."""
    provider, requests = _scripted()
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_media_message(media_id))
    assert requests == []


async def test_media_first_get_404_is_unavailable() -> None:
    """Graph no longer knows the media."""
    provider, _ = _scripted(httpx.Response(404))
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_media_message())


async def test_media_second_get_404_is_unavailable() -> None:
    """The file behind the URL is gone."""
    provider, _ = _scripted(
        httpx.Response(200, json={"url": _MEDIA_URL}), httpx.Response(404)
    )
    with pytest.raises(WhatsAppMediaUnavailableError):
        await provider.download_media(_media_message())


@pytest.mark.parametrize(
    "responses",
    [
        (httpx.Response(401),),
        (httpx.Response(200, content=b"<html>"),),
        (httpx.Response(200, json={}),),
        (
            httpx.Response(200, json={"url": _MEDIA_URL}),
            httpx.Response(302, headers={"location": "https://evil.example/x"}),
        ),
    ],
)
async def test_media_read_failures_are_request_errors(
    responses: tuple[httpx.Response, ...],
) -> None:
    """Refusals, unreadable answers and redirects are not followed or hidden."""
    provider, requests = _scripted(*responses)
    with pytest.raises(WhatsAppRequestError):
        await provider.download_media(_media_message())
    assert len(requests) == len(responses)


@pytest.mark.parametrize("operation", ["media", "status"])
async def test_reads_retry_and_hide_transport_errors(operation: str) -> None:
    """Reads keep the client's retries and raise no ``httpx`` error."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Time out.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: Never returns.

        Raises:
            httpx.ReadTimeout: Always.
        """
        requests.append(request)
        raise httpx.ReadTimeout("timed out", request=request)

    provider = _provider(handler, max_attempts=2)
    with pytest.raises(WhatsAppRequestError) as caught:
        if operation == "media":
            await provider.download_media(_media_message())
        else:
            await provider.get_status()
    assert caught.value.upstream_status is None
    assert len(requests) == 2


@pytest.mark.parametrize(
    ("body", "connected", "state"),
    [
        ({"status": "CONNECTED"}, True, "CONNECTED"),
        ({"status": "DISCONNECTED"}, False, "DISCONNECTED"),
        ({"status": "PENDING"}, False, "PENDING"),
        ({"id": "1"}, True, "ok"),
    ],
)
async def test_status(body: dict[str, object], connected: bool, state: str) -> None:
    """Only ``CONNECTED`` is connected; without the field, answering is enough."""
    provider, requests = _scripted(httpx.Response(200, json=body))
    status = await provider.get_status()
    assert status.connected is connected
    assert status.state == state
    assert requests[0].url.path == f"/{DEFAULT_GRAPH_VERSION}/{_NUMBER_ID}"
    assert dict(requests[0].url.params) == {"fields": "status"}


@pytest.mark.parametrize(
    "response", [httpx.Response(401), httpx.Response(200, content=b"<html>")]
)
async def test_unreadable_status_is_request_error(response: httpx.Response) -> None:
    """A refusal or a non-JSON answer is not a status."""
    provider, _ = _scripted(response)
    with pytest.raises(WhatsAppRequestError):
        await provider.get_status()


@pytest.mark.parametrize("prefix", ["", "sha1="])
def test_signature_needs_the_sha256_prefix(prefix: str) -> None:
    """The bare digest is not accepted."""
    provider = _provider(lambda request: _sent())
    body = make_cloud_api_webhook()
    digest = sign_cloud_api_webhook(body, _SECRET).removeprefix("sha256=")
    with pytest.raises(WhatsAppWebhookSignatureError):
        provider.parse_webhook(body, {CLOUD_API_SIGNATURE_HEADER: prefix + digest})


@pytest.mark.parametrize("body", [b"nope", b"[1]", b"[" * 100_000, b"\xff"])
def test_signed_garbage_yields_nothing(body: bytes) -> None:
    """An authentic body that is not a JSON object carries no message."""
    provider = _provider(lambda request: _sent())
    headers = {CLOUD_API_SIGNATURE_HEADER: sign_cloud_api_webhook(body, _SECRET)}
    assert provider.parse_webhook(body, headers) == []


def test_envelope_fields_are_read() -> None:
    """Account, id, name, time and raw object come from the payload."""
    [message] = _parse(make_cloud_api_webhook(phone_number_id="42"))
    assert message.provider == "cloud_api"
    assert message.account == "42"
    assert message.message_id == "wamid.IN1"
    assert message.sender == "5586999990001"
    assert message.sender_name == "Maria"
    assert message.timestamp == datetime.fromtimestamp(1_780_000_000, UTC)
    assert message.raw["text"] == {"body": "oi"}
    assert "media_id" not in message.raw


@pytest.mark.parametrize("kind", ["image", "video", "audio", "sticker", "document"])
def test_media_kinds(kind: str) -> None:
    """Each kind of media keeps its Graph id in ``raw``."""
    message = _one(
        {
            "type": kind,
            kind: {
                "id": "555",
                "mime_type": "x/y",
                "caption": " legenda ",
                "filename": "f.pdf",
            },
        }
    )
    assert message.type.value == kind
    assert message.raw["media_id"] == "555"
    assert message.mimetype == "x/y"
    assert message.file_name == "f.pdf"
    assert message.text == ("f.pdf" if kind == "document" else " legenda ")


def test_location_is_read() -> None:
    """A shared pin becomes a location."""
    message = _one(
        {"type": "location", "location": {"latitude": 1, "longitude": 2, "name": "n"}}
    )
    assert message.type is WhatsAppMessageTypeEnum.LOCATION
    assert message.location == WhatsAppLocation(latitude=1, longitude=2, name="n")


@pytest.mark.parametrize(
    "content",
    [
        {
            "type": "interactive",
            "interactive": {"type": "button_reply", "button_reply": {"id": "b1"}},
        },
        {
            "type": "interactive",
            "interactive": {"type": "list_reply", "list_reply": {"id": "b1"}},
        },
        {"type": "button", "button": {"payload": "b1", "text": "Sim"}},
    ],
)
def test_button_reply_becomes_reply(content: dict[str, object]) -> None:
    """Every interactive answer is a ``REPLY`` with the chosen id."""
    message = _one(content)
    assert message.type is WhatsAppMessageTypeEnum.REPLY
    assert message.reply_id == "b1"


@pytest.mark.parametrize(
    "content",
    [
        {"type": "order"},
        {"type": "interactive", "interactive": {"type": "nfm_reply"}},
        {"type": ["x"]},
        {"type": "unsupported"},
    ],
)
def test_unknown_type_becomes_unknown(content: dict[str, object]) -> None:
    """A kind this version does not know is still delivered."""
    assert _one(content).type is WhatsAppMessageTypeEnum.UNKNOWN


@pytest.mark.parametrize(
    "content",
    [
        {"type": "reaction", "reaction": {"emoji": "x"}},
        {"type": "system"},
        {"type": "edit"},
        {"type": "revoke"},
        {"group_id": "g1"},
        {"type": "location", "location": {"latitude": 999, "longitude": 0}},
    ],
)
def test_reaction_yields_nothing(content: dict[str, object]) -> None:
    """Noise, groups and unusable pins are dropped."""
    assert _parse(make_cloud_api_webhook(message=content)) == []


def test_statuses_only_payload_yields_nothing() -> None:
    """Delivery statuses are not inbound messages."""
    assert _parse(make_cloud_api_webhook(statuses_only=True)) == []


@pytest.mark.parametrize("content", [{"id": ""}, {"id": 5}, {"from": "abc"}])
def test_message_without_id_or_phone_is_dropped_quietly(
    content: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    """The drop is logged without anything from the payload."""
    with caplog.at_level(logging.WARNING):
        assert _parse(make_cloud_api_webhook(message=content, name="Segredo")) == []
    assert "Dropped" in caplog.text
    assert "Segredo" not in caplog.text
    assert "abc" not in caplog.text


def test_several_entries_and_senders_are_read() -> None:
    """Each message is named after its own contact."""
    value = {
        "metadata": {"phone_number_id": "1"},
        "contacts": [
            {"wa_id": "111", "profile": {"name": "A"}},
            {"wa_id": "222", "profile": {"name": "B"}},
        ],
        "messages": [
            {"from": "222", "id": "a", "type": "text", "text": {"body": "x"}},
            {"from": "111", "id": "b", "type": "text", "text": {"body": "y"}},
        ],
    }
    change = {"field": "messages", "value": value}
    payload: dict[str, object] = {
        "entry": [{"changes": [change]}, {"changes": [change]}]
    }
    parsed = parse_cloud_api_payload(payload)
    assert [message.sender_name for message in parsed] == ["B", "A", "B", "A"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"entry": "x"},
        {"entry": [1, None, {"changes": 1}]},
        {"entry": [{"changes": [{"field": "messages", "value": []}]}]},
        {"entry": [{"changes": [{"field": "messages", "value": {"messages": 1}}]}]},
        {"entry": [{"changes": [{"field": "messages", "value": {"messages": [1]}}]}]},
        {
            "entry": [
                {
                    "changes": [
                        {
                            "field": "account_update",
                            "value": {"messages": [{"from": "1", "id": "a"}]},
                        }
                    ]
                }
            ]
        },
    ],
)
def test_malformed_payload_yields_nothing(payload: dict[str, object]) -> None:
    """An unexpected shape is ignored, not an error."""
    assert parse_cloud_api_payload(payload) == []


def test_verify_subscription_returns_challenge() -> None:
    """The handshake echoes Meta's challenge."""
    params = {
        "hub.mode": "subscribe",
        "hub.verify_token": _VERIFY,
        "hub.challenge": "1158201444",
    }
    assert _provider(lambda r: _sent()).verify_subscription(params) == "1158201444"


@pytest.mark.parametrize(
    "params",
    [
        {"hub.mode": "subscribe", "hub.verify_token": "nope"},
        {"hub.mode": "unsubscribe", "hub.verify_token": _VERIFY},
        {"hub.mode": "subscribe"},
        {},
    ],
)
def test_verify_subscription_wrong_token_is_refused(params: dict[str, str]) -> None:
    """A wrong token or mode is refused."""
    with pytest.raises(WhatsAppWebhookSignatureError):
        _provider(lambda r: _sent()).verify_subscription(params)


@pytest.mark.parametrize("token", ["", "  "])
def test_verify_subscription_blank_token_is_refused(token: str) -> None:
    """A provider without a verify token accepts no handshake."""
    provider = _provider(lambda r: _sent(), verify_token=token)
    with pytest.raises(WhatsAppWebhookSignatureError):
        provider.verify_subscription(
            {"hub.mode": "subscribe", "hub.verify_token": token}
        )


@pytest.mark.parametrize(
    "challenge", ["<script>alert(1)</script>", "12a", " 12", "-1", "\u0661", "", None]
)
def test_verify_subscription_non_numeric_challenge_is_not_echoed(
    challenge: str | None,
) -> None:
    """Meta sends an integer, so nothing else is reflected back."""
    params = {"hub.mode": "subscribe", "hub.verify_token": _VERIFY}
    if challenge is not None:
        params["hub.challenge"] = challenge
    assert _provider(lambda r: _sent()).verify_subscription(params) is None


async def test_boolean_error_code_is_not_a_code() -> None:
    """``true`` is not Graph error number one."""
    provider, _ = _scripted(httpx.Response(400, json={"error": {"code": True}}))
    with pytest.raises(WhatsAppSendError) as caught:
        await provider.send_text("5586999990001", "oi")
    assert caught.value.provider_code == ""
