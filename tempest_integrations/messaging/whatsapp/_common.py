"""Helpers the WhatsApp adapters share."""

from __future__ import annotations

import hmac
import re
from collections.abc import Mapping
from typing import Final

from tempest_integrations.errors import (
    WhatsAppInvalidRecipientError,
    WhatsAppUnsupportedError,
)
from tempest_integrations.messaging.whatsapp.base import (
    WhatsAppCapabilityEnum,
    WhatsAppProvider,
)

ALL_CAPABILITIES: Final[frozenset[WhatsAppCapabilityEnum]] = frozenset(
    WhatsAppCapabilityEnum
)
"""Every capability of the contract."""

_PHONE_NUMBER: Final[re.Pattern[str]] = re.compile(r"[0-9+\-() ]*")
"""What a phone number may be written with."""


def normalize_recipient(to: str, *, provider: str, account: str) -> str:
    """Reduce a recipient to the digits of its phone number.

    A value that is not written as a phone number is refused, so that a JID
    such as ``...@g.us`` or ``...@lid`` never becomes a send to the number its
    digits happen to spell.

    Args:
        to (str): The recipient as the caller gave it.
        provider (str): The adapter's ``provider_name``.
        account (str): The adapter's ``account``.

    Returns:
        str: The ASCII digits of ``to``, in order.

    Raises:
        WhatsAppInvalidRecipientError: If ``to`` has no digit, or holds
            anything but digits, ``+``, ``-``, ``(``, ``)`` and spaces.
    """
    digits = re.sub(r"[^0-9]", "", to)
    if not digits or not _PHONE_NUMBER.fullmatch(to):
        raise WhatsAppInvalidRecipientError.build(
            provider=provider, account=account, to=to
        )
    return digits


def header_value(headers: Mapping[str, str], name: str) -> str | None:
    """Read a header whatever the casing of its name.

    Args:
        headers (Mapping[str, str]): The request headers, possibly a plain
            ``dict``.
        name (str): The header wanted.

    Returns:
        str | None: Its value, or ``None`` when it is absent.
    """
    wanted = name.lower()
    return next(
        (value for key, value in headers.items() if key.lower() == wanted), None
    )


def secret_matches(given: str | None, expected: str) -> bool:
    """Compare a received secret with the configured one in constant time.

    Args:
        given (str | None): What the request carried.
        expected (str): The configured secret.

    Returns:
        bool: ``False`` when ``expected`` is blank or ``given`` is ``None``;
        otherwise whether their UTF-8 bytes are equal. Comparing bytes keeps
        a non-ASCII value from raising.
    """
    if not expected.strip() or given is None:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def require_capability(
    provider: WhatsAppProvider, capability: WhatsAppCapabilityEnum
) -> None:
    """Refuse an operation the provider cannot do, before any request.

    Args:
        provider (WhatsAppProvider): The adapter being called.
        capability (WhatsAppCapabilityEnum): What the operation needs.

    Raises:
        WhatsAppUnsupportedError: If ``provider`` lacks ``capability``.
    """
    if capability not in provider.capabilities:
        raise WhatsAppUnsupportedError.build(
            provider=provider.provider_name,
            account=provider.account,
            capability=capability.value,
        )
