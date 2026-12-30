"""Read the ``messages.upsert`` webhook of Evolution into the canonical message.

The payload follows Evolution API v2: message wrappers are removed before
typing, and text, media, location and reply kinds are read.

A ``@lid`` address is an opaque WhatsApp identifier, not a phone number.
Verified against the source of Evolution 2.3.7, which runs Baileys
7.0.0-rc.9: Baileys takes the phone address from the stanza (``sender_pn`` or
``participant_pn``) and puts it in ``key.remoteJidAlt``
(``Utils/decode-wa-message.ts``), and Evolution copies that over
``key.remoteJid`` before sending the webhook
(``whatsapp.baileys.service.ts``). Neither of the two sets ``key.senderPn``,
the name Baileys 6 used; it is still read first, for a server of that
generation.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Final

from pydantic import ValidationError

from tempest_integrations.messaging.whatsapp._json import (
    as_mapping,
    as_text,
    epoch_datetime,
)
from tempest_integrations.messaging.whatsapp.base import (
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMessageTypeEnum,
    WhatsAppProviderNameEnum,
)

_logger: logging.Logger = logging.getLogger(__name__)

_MESSAGE_EVENT: Final[str] = "messages.upsert"
"""The only event that carries received messages."""

_CONTACT_SUFFIX: Final[str] = "@s.whatsapp.net"
"""Suffix of a contact addressed by phone number."""

_LID_SUFFIX: Final[str] = "@lid"
"""Suffix of a contact addressed by an opaque identifier."""

_WRAPPERS: Final[tuple[str, ...]] = (
    "ephemeralMessage",
    "viewOnceMessage",
    "viewOnceMessageV2",
    "documentWithCaptionMessage",
)
"""Kinds that carry the real message under ``.message``."""

_MAX_WRAPPERS: Final[int] = 8
"""Wrappers removed at most; a real message nests one or two."""

_METADATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "base64",
        "mediaUrl",
        "messageContextInfo",
        "senderKeyDistributionMessage",
    }
)
"""Keys that may sit beside the content; alone, they are not a message."""

_IGNORED_KINDS: Final[frozenset[str]] = frozenset(
    {"editedMessage", "protocolMessage", "reactionMessage"}
)
"""Kinds that are not a new thing a contact said, edits included."""

_MEDIA_KINDS: Final[dict[str, WhatsAppMessageTypeEnum]] = {
    "imageMessage": WhatsAppMessageTypeEnum.IMAGE,
    "videoMessage": WhatsAppMessageTypeEnum.VIDEO,
    "audioMessage": WhatsAppMessageTypeEnum.AUDIO,
    "stickerMessage": WhatsAppMessageTypeEnum.STICKER,
    "documentMessage": WhatsAppMessageTypeEnum.DOCUMENT,
}
"""Message key of each kind of media."""

_REPLY_PATHS: Final[dict[str, tuple[str, ...]]] = {
    "buttonsResponseMessage": ("selectedButtonId",),
    "listResponseMessage": ("singleSelectReply", "selectedRowId"),
    "templateButtonReplyMessage": ("selectedId",),
}
"""Where each interactive answer keeps the chosen id."""


def _phone(jid: str) -> str:
    """Take the phone number out of a contact address.

    Args:
        jid (str): An address, or bare digits.

    Returns:
        str: The digits, or ``""`` when ``jid`` is not a phone address.
    """
    number: str = jid.removesuffix(_CONTACT_SUFFIX)
    return number if number.isascii() and number.isdigit() else ""


def _sender(key: Mapping[str, object]) -> str:
    """Find the phone number of who sent a message.

    Args:
        key (Mapping[str, object]): The message's ``key``.

    Returns:
        str: The digits; ``""`` for a group, broadcast, newsletter or a
        ``@lid`` contact whose number the payload does not carry.
    """
    jid: str = as_text(key.get("remoteJid"))
    if jid.endswith(_CONTACT_SUFFIX):
        return _phone(jid)
    if not jid.endswith(_LID_SUFFIX):
        return ""
    number: str = _phone(as_text(key.get("senderPn"))) or _phone(
        as_text(key.get("remoteJidAlt"))
    )
    if not number:
        _logger.warning(
            "Dropped Evolution message %s: LID sender without a phone number",
            as_text(key.get("id")),
        )
    return number


def _unwrap(message: Mapping[str, object]) -> Mapping[str, object]:
    """Remove the wrappers around a message.

    Args:
        message (Mapping[str, object]): The ``data.message`` object.

    Returns:
        Mapping[str, object]: The innermost message, or the one reached after
        :data:`_MAX_WRAPPERS` wrappers, still wrapped.
    """
    for _ in range(_MAX_WRAPPERS):
        wrapper: str | None = next((key for key in _WRAPPERS if key in message), None)
        if wrapper is None:
            break
        message = as_mapping(as_mapping(message[wrapper]).get("message"))
    return message


def _location(value: Mapping[str, object]) -> WhatsAppLocation | None:
    """Read a ``locationMessage``.

    Args:
        value (Mapping[str, object]): The location object.

    Returns:
        WhatsAppLocation | None: The point, or ``None`` when a coordinate is
        missing or out of range.
    """
    try:
        return WhatsAppLocation.model_validate(
            {
                "latitude": value.get("degreesLatitude"),
                "longitude": value.get("degreesLongitude"),
                "name": as_text(value.get("name")),
                "address": as_text(value.get("address")),
            }
        )
    except ValidationError:
        return None


def _content(message: Mapping[str, object]) -> dict[str, object] | None:
    """Type an unwrapped message and pick its fields.

    Args:
        message (Mapping[str, object]): The unwrapped message.

    Returns:
        dict[str, object] | None: The content fields of
        :class:`WhatsAppInboundMessage`, or ``None`` when there is nothing to
        deliver.
    """
    if "conversation" in message:
        return {
            "type": WhatsAppMessageTypeEnum.TEXT,
            "text": as_text(message["conversation"]),
        }
    if "extendedTextMessage" in message:
        return {
            "type": WhatsAppMessageTypeEnum.TEXT,
            "text": as_text(as_mapping(message["extendedTextMessage"]).get("text")),
        }
    for key, kind in _MEDIA_KINDS.items():
        if key in message:
            media: Mapping[str, object] = as_mapping(message[key])
            file_name: str = as_text(media.get("fileName"))
            return {
                "type": kind,
                "text": file_name
                if kind is WhatsAppMessageTypeEnum.DOCUMENT
                else as_text(media.get("caption")),
                "file_name": file_name,
                "mimetype": as_text(media.get("mimetype")),
            }
    if "locationMessage" in message:
        location: WhatsAppLocation | None = _location(
            as_mapping(message["locationMessage"])
        )
        if location is None:
            return None
        return {"type": WhatsAppMessageTypeEnum.LOCATION, "location": location}
    for key, path in _REPLY_PATHS.items():
        if key in message:
            value: object = message[key]
            for step in path:
                value = as_mapping(value).get(step)
            return {"type": WhatsAppMessageTypeEnum.REPLY, "reply_id": as_text(value)}
    kinds: set[str] = set(message) - _METADATA_KEYS
    if not kinds or kinds & _IGNORED_KINDS:
        return None
    return {"type": WhatsAppMessageTypeEnum.UNKNOWN}


def parse_evolution_payload(
    payload: Mapping[str, object],
) -> list[WhatsAppInboundMessage]:
    """Read the one-to-one message of an Evolution webhook payload.

    The payload is not authenticated here.

    Args:
        payload (Mapping[str, object]): The decoded webhook body.

    Returns:
        list[WhatsAppInboundMessage]: The message; ``[]`` for another event, an
        own message, a chat that is not with a contact, a ``@lid`` sender
        without a phone number, a message without an id, noise such as reactions
        and edits, or a location without coordinates. ``raw`` is the payload's
        ``data`` object.
    """
    if payload.get("event") != _MESSAGE_EVENT:
        return []
    data: Mapping[str, object] = as_mapping(payload.get("data"))
    key: Mapping[str, object] = as_mapping(data.get("key"))
    if key.get("fromMe"):
        return []
    sender: str = _sender(key)
    if not sender:
        return []
    message_id: str = as_text(key.get("id"))
    if not message_id.strip():
        _logger.warning("Dropped an Evolution message without an id")
        return []
    content: dict[str, object] | None = _content(
        _unwrap(as_mapping(data.get("message")))
    )
    if content is None:
        return []
    return [
        WhatsAppInboundMessage.model_validate(
            {
                **content,
                "provider": WhatsAppProviderNameEnum.EVOLUTION.value,
                "account": as_text(payload.get("instance")),
                "message_id": message_id,
                "sender": sender,
                "sender_name": as_text(data.get("pushName")),
                "timestamp": epoch_datetime(data.get("messageTimestamp")),
                "raw": dict(data),
            }
        )
    ]


__all__: list[str] = ["parse_evolution_payload"]
