"""In-memory WhatsApp provider and webhook builders for tests.

:class:`FakeWhatsAppProvider` satisfies
:class:`~tempest_integrations.messaging.whatsapp.base.WhatsAppProvider`
without a number, a gateway or the network. It records what was sent in
:attr:`FakeWhatsAppProvider.sent`, serves seeded media, and reads the webhook
bodies :func:`make_whatsapp_inbound` builds, authenticated by a token in the
:data:`FAKE_WEBHOOK_TOKEN_HEADER` header.

:func:`make_evolution_webhook` builds what an Evolution server posts, to drive
:class:`~tempest_integrations.messaging.whatsapp.adapters.evolution.EvolutionWhatsAppProvider`.
:func:`make_cloud_api_webhook` and :func:`sign_cloud_api_webhook` build what
Meta posts, to drive
:class:`~tempest_integrations.messaging.whatsapp.adapters.cloud_api.CloudApiWhatsAppProvider`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from pydantic import ValidationError

from tempest_integrations.errors import (
    WhatsAppMediaUnavailableError,
    WhatsAppWebhookSignatureError,
)
from tempest_integrations.messaging.whatsapp._common import (
    ALL_CAPABILITIES,
    header_value,
    normalize_recipient,
    require_capability,
    secret_matches,
)
from tempest_integrations.messaging.whatsapp.base import (
    WhatsAppCapabilityEnum,
    WhatsAppConnectionStatus,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppMessageTypeEnum,
    WhatsAppProviderNameEnum,
    WhatsAppSendResult,
)

FAKE_WEBHOOK_TOKEN_HEADER: Final[str] = "x-fake-token"
"""Header carrying the webhook token of :class:`FakeWhatsAppProvider`."""


@dataclass(frozen=True)
class FakeSentMessage:
    """One send accepted by :class:`FakeWhatsAppProvider`.

    Attributes:
        kind (str): ``"text"``, ``"image"`` or ``"location"``.
        to (str): Recipient, digits only.
        text (str): The message or the image caption; ``""`` for a location.
        image (WhatsAppMedia | None): The image sent.
        location (WhatsAppLocation | None): The point sent.
        idempotency_key (str | None): The key given, if any.
        message_id (str): The id answered.
    """

    kind: str
    to: str
    text: str
    image: WhatsAppMedia | None
    location: WhatsAppLocation | None
    idempotency_key: str | None
    message_id: str


class FakeWhatsAppProvider:
    """In-memory WhatsApp number.

    Sent ids are ``"fake-1"``, ``"fake-2"`` and so on. A repeated
    ``idempotency_key`` returns the first result and records nothing.

    Attributes:
        provider_name (str): ``"fake"``.
        account (str): The number this object stands for.
        capabilities (frozenset[WhatsAppCapabilityEnum]): What it can do.
        sent (list[FakeSentMessage]): Accepted sends, in order.
    """

    provider_name: str = WhatsAppProviderNameEnum.FAKE.value

    def __init__(
        self,
        *,
        account: str = "fake",
        capabilities: frozenset[WhatsAppCapabilityEnum] = ALL_CAPABILITIES,
        media: Mapping[str, WhatsAppMedia] | None = None,
        webhook_token: str = "fake-token",
        connected: bool = True,
    ) -> None:
        """Build a fake number.

        Args:
            account (str): The number it stands for.
            capabilities (frozenset[WhatsAppCapabilityEnum]): What it can do;
                pass fewer to exercise the unsupported paths.
            media (Mapping[str, WhatsAppMedia] | None): Files served by
                :meth:`download_media`, by inbound ``message_id``.
            webhook_token (str): Value :meth:`parse_webhook` requires in
                :data:`FAKE_WEBHOOK_TOKEN_HEADER`. A blank one refuses every
                request.
            connected (bool): What :meth:`get_status` reports.
        """
        self.account: str = account
        self.capabilities: frozenset[WhatsAppCapabilityEnum] = capabilities
        self.sent: list[FakeSentMessage] = []
        self._media: dict[str, WhatsAppMedia] = dict(media or {})
        self._webhook_token: str = webhook_token
        self._connected: bool = connected
        self._by_key: dict[str, WhatsAppSendResult] = {}

    def _send(
        self,
        capability: WhatsAppCapabilityEnum,
        kind: str,
        to: str,
        *,
        text: str = "",
        image: WhatsAppMedia | None = None,
        location: WhatsAppLocation | None = None,
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Accept one send, or answer the earlier one with the same key.

        Args:
            capability (WhatsAppCapabilityEnum): What the send needs.
            kind (str): ``"text"``, ``"image"`` or ``"location"``.
            to (str): The recipient as the caller gave it.
            text (str): The message or caption.
            image (WhatsAppMedia | None): The image.
            location (WhatsAppLocation | None): The point.
            idempotency_key (str | None): Deduplicates repeated sends.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppUnsupportedError: If ``capability`` is missing.
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
        """
        require_capability(self, capability)
        recipient: str = normalize_recipient(
            to, provider=self.provider_name, account=self.account
        )
        if idempotency_key is not None and idempotency_key in self._by_key:
            return self._by_key[idempotency_key]
        result: WhatsAppSendResult = WhatsAppSendResult(
            provider=self.provider_name,
            account=self.account,
            message_id=f"fake-{len(self.sent) + 1}",
        )
        self.sent.append(
            FakeSentMessage(
                kind=kind,
                to=recipient,
                text=text,
                image=image,
                location=location,
                idempotency_key=idempotency_key,
                message_id=result.message_id,
            )
        )
        if idempotency_key is not None:
            self._by_key[idempotency_key] = result
        return result

    async def send_text(
        self, to: str, text: str, *, idempotency_key: str | None = None
    ) -> WhatsAppSendResult:
        """Record a text message.

        Args:
            to (str): The recipient's phone number, country code first.
            text (str): The message.
            idempotency_key (str | None): Deduplicates repeated sends.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppUnsupportedError: If ``SEND_TEXT`` is missing.
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
        """
        return self._send(
            WhatsAppCapabilityEnum.SEND_TEXT,
            "text",
            to,
            text=text,
            idempotency_key=idempotency_key,
        )

    async def send_image(
        self,
        to: str,
        image: WhatsAppMedia,
        *,
        caption: str = "",
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Record an image.

        Args:
            to (str): The recipient's phone number, country code first.
            image (WhatsAppMedia): The image.
            caption (str): Text shown under it.
            idempotency_key (str | None): Deduplicates repeated sends.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppUnsupportedError: If ``SEND_IMAGE`` is missing.
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
        """
        return self._send(
            WhatsAppCapabilityEnum.SEND_IMAGE,
            "image",
            to,
            text=caption,
            image=image,
            idempotency_key=idempotency_key,
        )

    async def send_location(
        self,
        to: str,
        location: WhatsAppLocation,
        *,
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Record a map pin.

        Args:
            to (str): The recipient's phone number, country code first.
            location (WhatsAppLocation): The point.
            idempotency_key (str | None): Deduplicates repeated sends.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppUnsupportedError: If ``SEND_LOCATION`` is missing.
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
        """
        return self._send(
            WhatsAppCapabilityEnum.SEND_LOCATION,
            "location",
            to,
            location=location,
            idempotency_key=idempotency_key,
        )

    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia:
        """Return the file seeded for a message.

        Args:
            message (WhatsAppInboundMessage): The received message.

        Returns:
            WhatsAppMedia: The file.

        Raises:
            WhatsAppUnsupportedError: If ``DOWNLOAD_MEDIA`` is missing.
            WhatsAppMediaUnavailableError: If nothing was seeded for its
                ``message_id``.
        """
        require_capability(self, WhatsAppCapabilityEnum.DOWNLOAD_MEDIA)
        media: WhatsAppMedia | None = self._media.get(message.message_id)
        if media is None:
            raise WhatsAppMediaUnavailableError.build(
                provider=self.provider_name,
                account=self.account,
                message_id=message.message_id,
            )
        return media

    async def get_status(self) -> WhatsAppConnectionStatus:
        """Report the state the fake was built with.

        Returns:
            WhatsAppConnectionStatus: ``"connected"`` or ``"disconnected"``.
        """
        return WhatsAppConnectionStatus(
            provider=self.provider_name,
            account=self.account,
            connected=self._connected,
            state="connected" if self._connected else "disconnected",
        )

    def parse_webhook(
        self, body: bytes, headers: Mapping[str, str]
    ) -> list[WhatsAppInboundMessage]:
        """Check the token and read a :func:`make_whatsapp_inbound` body.

        Args:
            body (bytes): The request body.
            headers (Mapping[str, str]): The request headers.

        Returns:
            list[WhatsAppInboundMessage]: The message, or ``[]`` when the body
            is not one.

        Raises:
            WhatsAppWebhookSignatureError: If the token is missing or wrong,
                or the fake's own token is blank.
        """
        if not secret_matches(
            header_value(headers, FAKE_WEBHOOK_TOKEN_HEADER), self._webhook_token
        ):
            raise WhatsAppWebhookSignatureError.build(
                provider=self.provider_name, account=self.account
            )
        try:
            return [WhatsAppInboundMessage.model_validate_json(body)]
        except ValidationError:
            return []


def make_whatsapp_inbound(
    *,
    sender: str = "5586999990001",
    text: str = "oi",
    type: WhatsAppMessageTypeEnum = WhatsAppMessageTypeEnum.TEXT,
    account: str = "fake",
    message_id: str = "in-1",
    location: WhatsAppLocation | None = None,
) -> bytes:
    """Build the webhook body :class:`FakeWhatsAppProvider` reads.

    Args:
        sender (str): The contact's phone digits.
        text (str): Text or caption.
        type (WhatsAppMessageTypeEnum): The kind of message.
        account (str): The number that received it.
        message_id (str): Its id.
        location (WhatsAppLocation | None): The shared location.

    Returns:
        bytes: The JSON body. Send it with the fake's token in
        :data:`FAKE_WEBHOOK_TOKEN_HEADER`.
    """
    message: WhatsAppInboundMessage = WhatsAppInboundMessage(
        provider=WhatsAppProviderNameEnum.FAKE,
        account=account,
        message_id=message_id,
        sender=sender,
        type=type,
        text=text,
        location=location,
    )
    return message.model_dump_json().encode("utf-8")


def make_evolution_webhook(
    *,
    sender_jid: str = "5586999990001@s.whatsapp.net",
    message: Mapping[str, object] | None = None,
    instance: str = "main",
    message_id: str = "EV1",
    from_me: bool = False,
    sender_pn: str | None = None,
    event: str = "messages.upsert",
    remote_jid_alt: str | None = None,
) -> bytes:
    """Build the webhook body Evolution posts for one message.

    Args:
        sender_jid (str): ``key.remoteJid``, the chat's address.
        message (Mapping[str, object] | None): ``data.message``; the text
            ``"oi"`` when ``None``.
        instance (str): The instance that received it.
        message_id (str): ``key.id``.
        from_me (bool): Whether the instance itself sent it.
        sender_pn (str | None): ``key.senderPn``, the phone address of a
            ``@lid`` sender; left out when ``None``.
        event (str): The webhook event.
        remote_jid_alt (str | None): ``key.remoteJidAlt``, the phone address
            Evolution 2.3.7 sends beside a ``@lid`` sender; left out when
            ``None``.

    Returns:
        bytes: The JSON body. Send it with the instance's webhook token in the
        ``X-Webhook-Token`` header.
    """
    key: dict[str, object] = {
        "remoteJid": sender_jid,
        "fromMe": from_me,
        "id": message_id,
    }
    if sender_pn is not None:
        key["senderPn"] = sender_pn
    if remote_jid_alt is not None:
        key["remoteJidAlt"] = remote_jid_alt
    payload: dict[str, object] = {
        "event": event,
        "instance": instance,
        "data": {
            "key": key,
            "pushName": "Contato",
            "message": {"conversation": "oi"} if message is None else dict(message),
            "messageTimestamp": 1_780_000_000,
        },
    }
    return json.dumps(payload).encode("utf-8")


def make_cloud_api_webhook(
    *,
    message: Mapping[str, object] | None = None,
    phone_number_id: str = "1234567890",
    sender: str = "5586999990001",
    name: str = "Maria",
    statuses_only: bool = False,
) -> bytes:
    """Build the webhook body the Cloud API posts for one message.

    Args:
        message (Mapping[str, object] | None): Fields of the message object,
            laid over its ``from``, ``id`` (``"wamid.IN1"``) and
            ``timestamp``; the text ``"oi"`` when ``None``.
        phone_number_id (str): The number that received it.
        sender (str): The contact's phone digits.
        name (str): The contact's profile name.
        statuses_only (bool): Build a delivery status callback instead, which
            carries no message.

    Returns:
        bytes: The JSON body. Sign it with :func:`sign_cloud_api_webhook`.
    """
    value: dict[str, object] = {
        "messaging_product": "whatsapp",
        "metadata": {
            "display_phone_number": "5586999990000",
            "phone_number_id": phone_number_id,
        },
    }
    if statuses_only:
        value["statuses"] = [
            {
                "id": "wamid.OUT1",
                "status": "delivered",
                "timestamp": "1780000000",
                "recipient_id": sender,
            }
        ]
    else:
        value["contacts"] = [{"profile": {"name": name}, "wa_id": sender}]
        value["messages"] = [
            {
                "from": sender,
                "id": "wamid.IN1",
                "timestamp": "1780000000",
                **(
                    {"type": "text", "text": {"body": "oi"}}
                    if message is None
                    else message
                ),
            }
        ]
    payload: dict[str, object] = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "0", "changes": [{"value": value, "field": "messages"}]}],
    }
    return json.dumps(payload).encode("utf-8")


def sign_cloud_api_webhook(body: bytes, app_secret: str) -> str:
    """Sign a webhook body as Meta does.

    Args:
        body (bytes): The body exactly as it will be sent.
        app_secret (str): Secret of the Meta app.

    Returns:
        str: The value of the ``X-Hub-Signature-256`` header,
        ``"sha256=<hex>"``.
    """
    digest: str = hmac.new(app_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


__all__: list[str] = [
    "FAKE_WEBHOOK_TOKEN_HEADER",
    "FakeSentMessage",
    "FakeWhatsAppProvider",
    "make_cloud_api_webhook",
    "make_evolution_webhook",
    "make_whatsapp_inbound",
    "sign_cloud_api_webhook",
]
