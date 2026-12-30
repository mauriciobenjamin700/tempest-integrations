"""Behaviour every WhatsApp provider must have, run against each one.

The tests read nothing but the :class:`Harness` fields, so a new provider is
covered by registering its factory in ``HARNESSES``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx
import pytest

from tempest_integrations.errors import (
    WhatsAppInvalidRecipientError,
    WhatsAppSendError,
    WhatsAppUnsupportedError,
    WhatsAppWebhookSignatureError,
)
from tempest_integrations.messaging.whatsapp import (
    WhatsAppCapabilityEnum,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
    WhatsAppProvider,
)
from tempest_integrations.testing import FakeWhatsAppProvider
from tests.integrations.messaging.whatsapp._harness import HARNESSES, Harness

pytestmark = pytest.mark.parametrize("name", sorted(HARNESSES))

_SECRET: str = "s3cret"
_RECIPIENT: str = "5586999990001"
_NO_HTTP: str = "the fake makes no HTTP request, so it has no transport failure"

_OPERATIONS: dict[
    WhatsAppCapabilityEnum, Callable[[WhatsAppProvider], Awaitable[object]]
] = {
    WhatsAppCapabilityEnum.SEND_TEXT: lambda provider: provider.send_text(
        _RECIPIENT, "oi"
    ),
    WhatsAppCapabilityEnum.SEND_IMAGE: lambda provider: provider.send_image(
        _RECIPIENT, WhatsAppMedia(content=b"x", mimetype="image/png")
    ),
    WhatsAppCapabilityEnum.SEND_LOCATION: lambda provider: provider.send_location(
        _RECIPIENT, WhatsAppLocation(latitude=0, longitude=0)
    ),
    WhatsAppCapabilityEnum.DOWNLOAD_MEDIA: lambda provider: provider.download_media(
        WhatsAppInboundMessage(
            provider=provider.provider_name,
            account=provider.account,
            message_id="in-1",
            sender=_RECIPIENT,
            type=WhatsAppMessageTypeEnum.IMAGE,
        )
    ),
}
"""The call each capability guards. ``RECEIVE_LOCATION`` guards none."""


def _unexpected(request: httpx.Request) -> httpx.Response:
    """Fail a test whose provider was not supposed to make a request.

    Args:
        request (httpx.Request): The request made.

    Returns:
        httpx.Response: Never returns.

    Raises:
        AssertionError: Always.
    """
    raise AssertionError(f"unexpected request: {request.method} {request.url}")


def _build(
    name: str,
    handler: Callable[[httpx.Request], httpx.Response] = _unexpected,
    secret: str = _SECRET,
) -> Harness:
    """Build the harness of one provider.

    Args:
        name (str): Key in ``HARNESSES``.
        handler (Callable[[httpx.Request], httpx.Response]): Answers its
            requests.
        secret (str): Its webhook secret.

    Returns:
        Harness: A fresh harness.
    """
    return HARNESSES[name](handler, secret)


async def test_send_text_returns_result_bound_to_account(name: str) -> None:
    """A successful send names the provider, the account and the message."""
    harness = _build(name, lambda request: harness.send_ok())
    result = await harness.provider.send_text(_RECIPIENT, "oi")
    assert result.provider == harness.provider.provider_name
    assert result.account == harness.provider.account
    assert result.message_id == harness.expected_first_id


async def test_invalid_recipient_makes_no_request(name: str) -> None:
    """A recipient without digits is refused locally."""
    harness = _build(name)
    with pytest.raises(WhatsAppInvalidRecipientError):
        await harness.provider.send_text("", "oi")
    assert harness.requests == []


async def test_timeout_on_send_is_not_retried(name: str) -> None:
    """A send that may have reached the provider is attempted once."""
    if name == "fake":
        pytest.skip(_NO_HTTP)

    def handler(request: httpx.Request) -> httpx.Response:
        """Time out.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: Never returns.

        Raises:
            httpx.ReadTimeout: Always.
        """
        raise httpx.ReadTimeout("timed out", request=request)

    harness = _build(name, handler)
    with pytest.raises(WhatsAppSendError) as caught:
        await harness.provider.send_text(_RECIPIENT, "oi")
    assert caught.value.upstream_status is None
    assert len(harness.requests) == 1


async def test_unreadable_success_body_is_send_error(name: str) -> None:
    """A ``200`` that is not the provider's JSON is a send error."""
    if name == "fake":
        pytest.skip(_NO_HTTP)
    harness = _build(name, lambda request: httpx.Response(200, content=b"<html>"))
    with pytest.raises(WhatsAppSendError):
        await harness.provider.send_text(_RECIPIENT, "oi")


async def test_server_error_on_send_is_not_retried(name: str) -> None:
    """A ``503`` is reported after a single attempt."""
    if name == "fake":
        pytest.skip(_NO_HTTP)
    harness = _build(name, lambda request: httpx.Response(503))
    with pytest.raises(WhatsAppSendError) as caught:
        await harness.provider.send_text(_RECIPIENT, "oi")
    assert caught.value.upstream_status == 503
    assert len(harness.requests) == 1


@pytest.mark.parametrize("secret", ["", "   "])
def test_blank_secret_refuses_signed_body(name: str, secret: str) -> None:
    """A provider without a secret authenticates nothing."""
    harness = _build(name, secret=secret)
    body = harness.inbound_text_body
    with pytest.raises(WhatsAppWebhookSignatureError):
        harness.provider.parse_webhook(body, harness.sign(body))


def test_missing_signature_is_refused(name: str) -> None:
    """A body with no authentication header is refused."""
    harness = _build(name)
    with pytest.raises(WhatsAppWebhookSignatureError):
        harness.provider.parse_webhook(harness.inbound_text_body, {})


def test_signature_of_another_secret_is_refused(name: str) -> None:
    """Carrying the header is not enough: it has to match the secret."""
    harness = _build(name)
    forger = _build(name, secret="another-secret")
    body = harness.inbound_text_body
    with pytest.raises(WhatsAppWebhookSignatureError):
        harness.provider.parse_webhook(body, forger.sign(body))


def test_signature_of_another_body_is_refused(name: str) -> None:
    """A signature does not carry over to a body it was not computed from."""
    harness = _build(name)
    if not harness.signs_body:
        pytest.skip("authenticated by a static token, which covers no body")
    body = harness.inbound_text_body
    with pytest.raises(WhatsAppWebhookSignatureError):
        harness.provider.parse_webhook(body + b" ", harness.sign(body))


def test_signed_text_body_parses_to_one_text_message(name: str) -> None:
    """An authentic text delivery becomes one normalized message."""
    harness = _build(name)
    body = harness.inbound_text_body
    [message] = harness.provider.parse_webhook(body, harness.sign(body))
    assert message.sender == _RECIPIENT
    assert message.text == "oi"
    assert message.type is WhatsAppMessageTypeEnum.TEXT


def test_signature_header_name_is_case_insensitive(name: str) -> None:
    """Frameworks differ on header casing; both are accepted."""
    harness = _build(name)
    body = harness.inbound_text_body
    signed = harness.sign(body)
    for recase in (str.lower, str.title):
        headers = {recase(key): value for key, value in signed.items()}
        assert len(harness.provider.parse_webhook(body, headers)) == 1


@pytest.mark.parametrize("capability", list(_OPERATIONS))
async def test_missing_capability_raises_before_any_request(
    name: str, capability: WhatsAppCapabilityEnum
) -> None:
    """An operation the provider lacks is refused without touching it.

    A provider that has the capability is replaced by a fake without it, so
    that no case passes without raising.
    """
    harness = _build(name)
    provider: WhatsAppProvider = harness.provider
    if capability in provider.capabilities:
        provider = FakeWhatsAppProvider(
            capabilities=frozenset(WhatsAppCapabilityEnum) - {capability}
        )
    with pytest.raises(WhatsAppUnsupportedError) as caught:
        await _OPERATIONS[capability](provider)
    assert caught.value.capability == capability.value
    assert harness.requests == []
