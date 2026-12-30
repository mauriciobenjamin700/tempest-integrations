"""Read the ``messages`` webhook of the Cloud API into the canonical message.

A delivery is ``entry[].changes[].value``; only changes whose ``field`` is
``messages`` are read. ``value.statuses`` (delivery callbacks) is not read.
A media message carries an id rather than a file, kept in
``raw["media_id"]`` for the adapter's ``download_media``.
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

_MESSAGES_FIELD: Final[str] = "messages"
"""The only change field that carries received messages."""

_IGNORED_TYPES: Final[frozenset[str]] = frozenset(
    {"edit", "reaction", "revoke", "system"}
)
"""Types that are not a new thing a contact said, edits and deletions included."""

_MEDIA_TYPES: Final[dict[str, WhatsAppMessageTypeEnum]] = {
    "image": WhatsAppMessageTypeEnum.IMAGE,
    "video": WhatsAppMessageTypeEnum.VIDEO,
    "audio": WhatsAppMessageTypeEnum.AUDIO,
    "sticker": WhatsAppMessageTypeEnum.STICKER,
    "document": WhatsAppMessageTypeEnum.DOCUMENT,
}
"""Message type of each kind of media."""

_INTERACTIVE_REPLIES: Final[tuple[str, ...]] = ("button_reply", "list_reply")
"""Kinds of ``interactive`` answer that carry a chosen id."""


def _objects(value: object) -> list[Mapping[str, object]]:
    """Read a JSON value as a list of objects.

    Args:
        value (object): Any JSON value.

    Returns:
        list[Mapping[str, object]]: The items of ``value`` that are objects;
        ``[]`` when it is not a list.
    """
    if not isinstance(value, list):
        return []
    return [as_mapping(item) for item in value if isinstance(item, Mapping)]


def _location(value: Mapping[str, object]) -> WhatsAppLocation | None:
    """Read a ``location`` object.

    Args:
        value (Mapping[str, object]): The location object.

    Returns:
        WhatsAppLocation | None: The point, or ``None`` when a coordinate is
        missing or out of range.
    """
    try:
        return WhatsAppLocation.model_validate(
            {
                "latitude": value.get("latitude"),
                "longitude": value.get("longitude"),
                "name": as_text(value.get("name")),
                "address": as_text(value.get("address")),
            }
        )
    except ValidationError:
        return None


def _content(message: Mapping[str, object]) -> dict[str, object] | None:
    """Type a message and pick its fields.

    Args:
        message (Mapping[str, object]): One item of ``value.messages``.

    Returns:
        dict[str, object] | None: The content fields of
        :class:`WhatsAppInboundMessage`, ``raw`` included, or ``None`` when
        there is nothing to deliver.
    """
    kind: str = as_text(message.get("type"))
    if kind in _IGNORED_TYPES:
        return None
    raw: dict[str, object] = dict(message)
    raw.pop("media_id", None)
    body: Mapping[str, object] = as_mapping(message.get(kind))
    if kind == "text":
        return {
            "type": WhatsAppMessageTypeEnum.TEXT,
            "text": as_text(body.get("body")),
            "raw": raw,
        }
    if kind in _MEDIA_TYPES:
        media_type: WhatsAppMessageTypeEnum = _MEDIA_TYPES[kind]
        media_id: str = as_text(body.get("id"))
        if media_id:
            raw["media_id"] = media_id
        file_name: str = as_text(body.get("filename"))
        return {
            "type": media_type,
            "text": file_name
            if media_type is WhatsAppMessageTypeEnum.DOCUMENT
            else as_text(body.get("caption")),
            "file_name": file_name,
            "mimetype": as_text(body.get("mime_type")),
            "raw": raw,
        }
    if kind == "location":
        location: WhatsAppLocation | None = _location(body)
        if location is None:
            return None
        return {
            "type": WhatsAppMessageTypeEnum.LOCATION,
            "location": location,
            "raw": raw,
        }
    if kind == "button":
        return {
            "type": WhatsAppMessageTypeEnum.REPLY,
            "reply_id": as_text(body.get("payload")),
            "raw": raw,
        }
    if kind == "interactive":
        answer: str = as_text(body.get("type"))
        if answer in _INTERACTIVE_REPLIES:
            return {
                "type": WhatsAppMessageTypeEnum.REPLY,
                "reply_id": as_text(as_mapping(body.get(answer)).get("id")),
                "raw": raw,
            }
    return {"type": WhatsAppMessageTypeEnum.UNKNOWN, "raw": raw}


def _sender_name(contacts: list[Mapping[str, object]], sender: str) -> str:
    """Find the push name of who sent a message.

    Args:
        contacts (list[Mapping[str, object]]): ``value.contacts``.
        sender (str): The message's ``from``.

    Returns:
        str: The name of the contact whose ``wa_id`` is ``sender``, else of the
        only contact listed, else ``""``.
    """
    contact: Mapping[str, object] = next(
        (item for item in contacts if item.get("wa_id") == sender),
        contacts[0] if len(contacts) == 1 else {},
    )
    return as_text(as_mapping(contact.get("profile")).get("name"))


def _read_value(value: Mapping[str, object]) -> list[WhatsAppInboundMessage]:
    """Read the messages of one ``messages`` change.

    Args:
        value (Mapping[str, object]): The change's ``value``.

    Returns:
        list[WhatsAppInboundMessage]: The one-to-one messages it carries.
    """
    account: str = as_text(as_mapping(value.get("metadata")).get("phone_number_id"))
    contacts: list[Mapping[str, object]] = _objects(value.get("contacts"))
    parsed: list[WhatsAppInboundMessage] = []
    for message in _objects(value.get("messages")):
        if message.get("group_id"):
            continue
        sender: str = as_text(message.get("from"))
        if not (sender.isascii() and sender.isdigit()):
            _logger.warning("Dropped a Cloud API message without a phone sender")
            continue
        message_id: str = as_text(message.get("id"))
        if not message_id.strip():
            _logger.warning("Dropped a Cloud API message without an id")
            continue
        content: dict[str, object] | None = _content(message)
        if content is None:
            continue
        parsed.append(
            WhatsAppInboundMessage.model_validate(
                {
                    **content,
                    "provider": WhatsAppProviderNameEnum.CLOUD_API.value,
                    "account": account,
                    "message_id": message_id,
                    "sender": sender,
                    "sender_name": _sender_name(contacts, sender),
                    "timestamp": epoch_datetime(message.get("timestamp")),
                }
            )
        )
    return parsed


def parse_cloud_api_payload(
    payload: Mapping[str, object],
) -> list[WhatsAppInboundMessage]:
    """Read the one-to-one messages of a Cloud API webhook payload.

    The payload is not authenticated here.

    Args:
        payload (Mapping[str, object]): The decoded webhook body.

    Returns:
        list[WhatsAppInboundMessage]: The messages, in the order delivered;
        ``[]`` for another field or delivery statuses. A group message, noise
        such as reactions, edits and system notices, a message without an id
        or a phone sender, and a location without coordinates are left out.
        ``raw`` is the message object, plus ``media_id`` for media.
    """
    return [
        message
        for entry in _objects(payload.get("entry"))
        for change in _objects(entry.get("changes"))
        if change.get("field") == _MESSAGES_FIELD
        for message in _read_value(as_mapping(change.get("value")))
    ]


__all__: list[str] = ["parse_cloud_api_payload"]
