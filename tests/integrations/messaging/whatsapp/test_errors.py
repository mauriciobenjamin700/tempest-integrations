"""The WhatsApp error family: codes, statuses, attributes and details."""

from __future__ import annotations

import pytest

from tempest_integrations.errors import (
    WhatsAppError,
    WhatsAppInvalidRecipientError,
    WhatsAppMediaUnavailableError,
    WhatsAppOutsideWindowError,
    WhatsAppRequestError,
    WhatsAppSendError,
    WhatsAppUnsupportedError,
    WhatsAppWebhookSignatureError,
)


def test_send_error_keeps_upstream_status_apart_from_status_code() -> None:
    """The provider's status never becomes the status the web layer answers."""
    error = WhatsAppSendError.build(
        provider="zap", account="vendas", upstream_status=503, reason="down"
    )
    assert error.status_code == 502
    assert error.upstream_status == 503
    assert error.details["upstream_status"] == 503
    assert (error.provider, error.account) == ("zap", "vendas")
    assert (error.provider_code, error.reason) == ("", "down")


def test_outside_window_is_a_send_error() -> None:
    """A closed 24h window is caught by ``except WhatsAppSendError``."""
    error = WhatsAppOutsideWindowError.build(
        provider="cloud_api",
        account="123",
        upstream_status=400,
        provider_code="131047",
    )
    assert isinstance(error, WhatsAppSendError)
    assert error.code == "WHATSAPP_OUTSIDE_WINDOW"
    assert error.provider_code == "131047"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (WhatsAppError(), 502, "WHATSAPP_ERROR"),
        (
            WhatsAppSendError.build(provider="p", account="a", upstream_status=None),
            502,
            "WHATSAPP_SEND_FAILED",
        ),
        (
            WhatsAppOutsideWindowError.build(
                provider="p", account="a", upstream_status=400
            ),
            502,
            "WHATSAPP_OUTSIDE_WINDOW",
        ),
        (
            WhatsAppRequestError.build(provider="p", account="a", upstream_status=401),
            502,
            "WHATSAPP_REQUEST_FAILED",
        ),
        (
            WhatsAppUnsupportedError.build(
                provider="p", account="a", capability="location"
            ),
            501,
            "WHATSAPP_UNSUPPORTED",
        ),
        (
            WhatsAppInvalidRecipientError.build(provider="p", account="a", to="abc"),
            400,
            "WHATSAPP_INVALID_RECIPIENT",
        ),
        (
            WhatsAppWebhookSignatureError.build(provider="p", account="a"),
            401,
            "WHATSAPP_WEBHOOK_SIGNATURE",
        ),
        (
            WhatsAppMediaUnavailableError.build(
                provider="p", account="a", message_id="m1"
            ),
            404,
            "WHATSAPP_MEDIA_UNAVAILABLE",
        ),
    ],
)
def test_each_error_answers_its_own_status(
    error: WhatsAppError, status: int, code: str
) -> None:
    """Every class of the family sets its own ``status_code`` and ``code``."""
    assert isinstance(error, WhatsAppError)
    assert error.status_code == status
    assert error.code == code


def test_specific_attributes_are_read_from_details() -> None:
    """Each class exposes the extra detail it carries as a typed attribute."""
    request = WhatsAppRequestError.build(
        provider="zap", account="vendas", upstream_status=None, reason="timeout"
    )
    unsupported = WhatsAppUnsupportedError.build(
        provider="evolution", account="loja", capability="location"
    )
    recipient = WhatsAppInvalidRecipientError.build(
        provider="zap", account="vendas", to="abc"
    )
    media = WhatsAppMediaUnavailableError.build(
        provider="zap", account="vendas", message_id="m1"
    )
    assert (request.upstream_status, request.reason) == (None, "timeout")
    assert unsupported.capability == "location"
    assert recipient.to == "abc"
    assert media.message_id == "m1"


def test_signature_error_details_hold_no_secret() -> None:
    """A refused webhook names only the provider and the account."""
    error = WhatsAppWebhookSignatureError.build(provider="evolution", account="loja")
    assert set(error.details) == {"provider", "account"}
