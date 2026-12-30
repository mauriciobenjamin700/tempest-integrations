"""Tests of the helpers the WhatsApp adapters share."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from tempest_integrations.errors import (
    WhatsAppInvalidRecipientError,
    WhatsAppUnsupportedError,
)
from tempest_integrations.messaging.whatsapp import (
    WhatsAppCapabilityEnum,
    WhatsAppConnectionStatus,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppSendResult,
)
from tempest_integrations.messaging.whatsapp._common import (
    ALL_CAPABILITIES,
    header_value,
    normalize_recipient,
    require_capability,
    secret_matches,
)


class _TextOnlyProvider:
    """A provider that can only send text."""

    provider_name: str = "fake"
    account: str = "a"
    capabilities: frozenset[WhatsAppCapabilityEnum] = frozenset(
        {WhatsAppCapabilityEnum.SEND_TEXT}
    )

    async def send_text(
        self, to: str, text: str, *, idempotency_key: str | None = None
    ) -> WhatsAppSendResult:
        """Not used by these tests."""
        raise NotImplementedError

    async def send_image(
        self,
        to: str,
        image: WhatsAppMedia,
        *,
        caption: str = "",
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Not used by these tests."""
        raise NotImplementedError

    async def send_location(
        self,
        to: str,
        location: WhatsAppLocation,
        *,
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Not used by these tests."""
        raise NotImplementedError

    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia:
        """Not used by these tests."""
        raise NotImplementedError

    async def get_status(self) -> WhatsAppConnectionStatus:
        """Not used by these tests."""
        raise NotImplementedError

    def parse_webhook(
        self, body: bytes, headers: Mapping[str, str]
    ) -> list[WhatsAppInboundMessage]:
        """Not used by these tests."""
        raise NotImplementedError


@pytest.mark.parametrize("to", ["", "   ", "+-()", "\u0665\u0666", "\u00b2"])
def test_recipient_without_digits_is_refused(to: str) -> None:
    """Only ASCII digits count as a phone number."""
    with pytest.raises(WhatsAppInvalidRecipientError) as caught:
        normalize_recipient(to, provider="fake", account="a")
    assert caught.value.to == to


def test_recipient_keeps_only_digits() -> None:
    """Formatting is removed."""
    assert (
        normalize_recipient("+55 (86) 99999-0001", provider="fake", account="a")
        == "5586999990001"
    )


@pytest.mark.parametrize(
    "to",
    [
        "120363025246125486@g.us",
        "123@lid",
        "5586999990001@s.whatsapp.net",
        "tel:5586999990001",
        "55 86 99999-0001 ramal 2",
        "55.86.99999.0001",
    ],
)
def test_recipient_that_is_not_a_phone_number_is_refused(to: str) -> None:
    """A JID or free text is refused, never reduced to its digits."""
    with pytest.raises(WhatsAppInvalidRecipientError) as caught:
        normalize_recipient(to, provider="fake", account="a")
    assert caught.value.to == to


def test_recipient_with_parentheses_and_spaces_is_accepted() -> None:
    """The usual ways of writing a phone number are accepted."""
    assert (
        normalize_recipient("55 (11) 9 8888-7777", provider="fake", account="a")
        == "5511988887777"
    )


def test_header_lookup_ignores_case() -> None:
    """A plain ``dict`` works whatever the casing."""
    assert header_value({"x-webhook-token": "t"}, "X-Webhook-Token") == "t"


def test_absent_header_is_none() -> None:
    """A missing header is not an empty one."""
    assert header_value({"other": "t"}, "X-Webhook-Token") is None


@pytest.mark.parametrize("expected", ["", "   "])
def test_blank_secret_matches_nothing(expected: str) -> None:
    """An unconfigured secret accepts no webhook."""
    assert secret_matches(expected, expected) is False


@pytest.mark.parametrize("given", [None, "", "wrong"])
def test_wrong_or_absent_secret_does_not_match(given: str | None) -> None:
    """Only the configured value passes."""
    assert secret_matches(given, "right") is False


def test_non_ascii_secret_compares_without_raising() -> None:
    """The comparison is over bytes."""
    assert secret_matches("\u00e7\u00e3o", "\u00e7\u00e3o") is True


def test_present_capability_is_accepted() -> None:
    """A capability the provider has raises nothing."""
    require_capability(_TextOnlyProvider(), WhatsAppCapabilityEnum.SEND_TEXT)


def test_missing_capability_is_refused() -> None:
    """The error names the capability and the provider."""
    with pytest.raises(WhatsAppUnsupportedError) as caught:
        require_capability(_TextOnlyProvider(), WhatsAppCapabilityEnum.SEND_LOCATION)
    assert caught.value.capability == "send_location"
    assert (caught.value.provider, caught.value.account) == ("fake", "a")


def test_all_capabilities_is_the_whole_enum() -> None:
    """No member is left out."""
    assert frozenset(WhatsAppCapabilityEnum) == ALL_CAPABILITIES
