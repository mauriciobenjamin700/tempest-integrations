"""The canonical WhatsApp contract over Evolution API.

The wire format follows Evolution API v2, verified against 2.3.7; how a webhook
body is read, ``@lid`` senders included, is documented in ``_evolution_parse``.

Evolution does not sign its webhooks: the per-instance webhook can be told to
send a header, and that static token in :data:`EVOLUTION_TOKEN_HEADER` is what
authenticates a request. The global webhook cannot send headers, so its
requests are refused.

Downloading media needs ``DATABASE_SAVE_DATA_NEW_MESSAGE=true`` on the server,
which looks the message up in its own database by id.

Evolution has no idempotency key, so ``idempotency_key`` is ignored.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from collections.abc import Mapping
from typing import Final, cast

import httpx
from tempest_common.http import CircuitOpenError, HTTPClient

from tempest_integrations._http import single_attempt
from tempest_integrations.errors import (
    WhatsAppMediaUnavailableError,
    WhatsAppRequestError,
    WhatsAppSendError,
    WhatsAppWebhookSignatureError,
)
from tempest_integrations.messaging.whatsapp._common import (
    ALL_CAPABILITIES,
    header_value,
    normalize_recipient,
    require_capability,
    secret_matches,
)
from tempest_integrations.messaging.whatsapp._json import json_object
from tempest_integrations.messaging.whatsapp.adapters._evolution_parse import (
    parse_evolution_payload,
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

_logger: logging.Logger = logging.getLogger(__name__)

EVOLUTION_TOKEN_HEADER: Final[str] = "X-Webhook-Token"
"""Header carrying the webhook token of :class:`EvolutionWhatsAppProvider`."""

_DEFAULT_IMAGE_MIMETYPE: Final[str] = "image/jpeg"
"""Sent for an image without a MIME type."""

_DEFAULT_IMAGE_NAME: Final[str] = "foto.jpg"
"""Sent for an image without a file name."""

_MEDIA_GONE_STATUSES: Final[frozenset[int]] = frozenset({400, 404})
"""What Evolution answers for a message it cannot find or decrypt."""

_WITHOUT_MEDIA: Final[frozenset[WhatsAppMessageTypeEnum]] = frozenset(
    {
        WhatsAppMessageTypeEnum.TEXT,
        WhatsAppMessageTypeEnum.LOCATION,
        WhatsAppMessageTypeEnum.REPLY,
    }
)
"""Kinds of message that have no file."""


def _transport_reason(error: Exception) -> str:
    """Name why there was no answer.

    Args:
        error (Exception): An ``httpx.HTTPError`` or ``CircuitOpenError``.

    Returns:
        str: The exception's class name, which carries no request data.
    """
    return type(error).__name__


class EvolutionWhatsAppProvider:
    """One Evolution instance.

    Sends are attempted once. Status and media reads keep the retry policy of
    the client.

    Attributes:
        provider_name (str): ``"evolution"``.
        account (str): The instance name.
        capabilities (frozenset[WhatsAppCapabilityEnum]): All of them.
    """

    provider_name: str = WhatsAppProviderNameEnum.EVOLUTION.value
    capabilities: frozenset[WhatsAppCapabilityEnum] = ALL_CAPABILITIES

    def __init__(self, http: HTTPClient, *, instance: str, webhook_token: str) -> None:
        """Bind the provider to an instance.

        Args:
            http (HTTPClient): Client whose base URL is the Evolution server and
                whose default headers carry ``apikey``.
            instance (str): The instance name.
            webhook_token (str): Value :meth:`parse_webhook` requires in
                :data:`EVOLUTION_TOKEN_HEADER`. A blank one refuses every
                request.
        """
        self.account: str = instance
        self._http: HTTPClient = http
        self._send_http: HTTPClient = single_attempt(http)
        self._webhook_token: str = webhook_token

    def _send_error(self, status: int | None, reason: str) -> WhatsAppSendError:
        """Build the error of a failed send.

        Args:
            status (int | None): Evolution's HTTP status, ``None`` without one.
            reason (str): Short failure detail.

        Returns:
            WhatsAppSendError: The error to raise.
        """
        return WhatsAppSendError.build(
            provider=self.provider_name,
            account=self.account,
            upstream_status=status,
            reason=reason,
        )

    def _request_error(self, status: int | None, reason: str) -> WhatsAppRequestError:
        """Build the error of a failed read.

        Args:
            status (int | None): Evolution's HTTP status, ``None`` without one.
            reason (str): Short failure detail.

        Returns:
            WhatsAppRequestError: The error to raise.
        """
        return WhatsAppRequestError.build(
            provider=self.provider_name,
            account=self.account,
            upstream_status=status,
            reason=reason,
        )

    def _media_unavailable(self, message_id: str) -> WhatsAppMediaUnavailableError:
        """Build the error of media that cannot be had.

        Args:
            message_id (str): The message asked about.

        Returns:
            WhatsAppMediaUnavailableError: The error to raise.
        """
        return WhatsAppMediaUnavailableError.build(
            provider=self.provider_name,
            account=self.account,
            message_id=message_id,
        )

    async def _send(
        self,
        capability: WhatsAppCapabilityEnum,
        endpoint: str,
        to: str,
        fields: Mapping[str, object],
    ) -> WhatsAppSendResult:
        """Post to one of the ``/message`` endpoints, once.

        Args:
            capability (WhatsAppCapabilityEnum): What the send needs.
            endpoint (str): ``sendText``, ``sendLocation`` or ``sendMedia``.
            to (str): The recipient as the caller gave it.
            fields (Mapping[str, object]): The body besides ``number``.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppUnsupportedError: If ``capability`` is missing.
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If Evolution cannot be reached, refuses, or
                answers something that is not a send reply.
        """
        require_capability(self, capability)
        number: str = normalize_recipient(
            to, provider=self.provider_name, account=self.account
        )
        try:
            response: httpx.Response = await self._send_http.post(
                f"/message/{endpoint}/{self.account}",
                json={"number": number, **fields},
            )
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._send_error(None, _transport_reason(error)) from error
        if not response.is_success:
            raise self._send_error(response.status_code, "refused")
        body: Mapping[str, object] | None = json_object(response)
        key: object = None if body is None else body.get("key")
        if not isinstance(key, dict):
            raise self._send_error(response.status_code, "unreadable response")
        message_id: object = cast("dict[str, object]", key).get("id")
        return WhatsAppSendResult(
            provider=self.provider_name,
            account=self.account,
            message_id=message_id if isinstance(message_id, str) else "",
        )

    async def send_text(
        self, to: str, text: str, *, idempotency_key: str | None = None
    ) -> WhatsAppSendResult:
        """Send a text message.

        Args:
            to (str): The recipient's phone number, country code first.
            text (str): The message.
            idempotency_key (str | None): Ignored.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If the send is refused or fails.
        """
        return await self._send(
            WhatsAppCapabilityEnum.SEND_TEXT, "sendText", to, {"text": text}
        )

    async def send_image(
        self,
        to: str,
        image: WhatsAppMedia,
        *,
        caption: str = "",
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Send an image, base64 encoded in the request body.

        Args:
            to (str): The recipient's phone number, country code first.
            image (WhatsAppMedia): The image.
            caption (str): Text shown under it.
            idempotency_key (str | None): Ignored.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If the send is refused or fails.
        """
        return await self._send(
            WhatsAppCapabilityEnum.SEND_IMAGE,
            "sendMedia",
            to,
            {
                "mediatype": "image",
                "mimetype": image.mimetype or _DEFAULT_IMAGE_MIMETYPE,
                "caption": caption,
                "media": base64.b64encode(image.content).decode("ascii"),
                "fileName": image.file_name or _DEFAULT_IMAGE_NAME,
            },
        )

    async def send_location(
        self,
        to: str,
        location: WhatsAppLocation,
        *,
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Send a map pin.

        Args:
            to (str): The recipient's phone number, country code first.
            location (WhatsAppLocation): The point.
            idempotency_key (str | None): Ignored.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If the send is refused or fails.
        """
        return await self._send(
            WhatsAppCapabilityEnum.SEND_LOCATION,
            "sendLocation",
            to,
            {
                "name": location.name,
                "address": location.address,
                "latitude": location.latitude,
                "longitude": location.longitude,
            },
        )

    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia:
        """Ask Evolution for the decrypted file of a received message.

        Args:
            message (WhatsAppInboundMessage): A message of this instance.

        Returns:
            WhatsAppMedia: The file.

        Raises:
            WhatsAppMediaUnavailableError: If the message has no media, or
                Evolution answers ``400``, ``404`` or an empty file.
            WhatsAppRequestError: If it cannot be reached, refuses otherwise,
                or answers something that cannot be read.
        """
        require_capability(self, WhatsAppCapabilityEnum.DOWNLOAD_MEDIA)
        if not message.message_id or message.type in _WITHOUT_MEDIA:
            raise self._media_unavailable(message.message_id)
        try:
            response: httpx.Response = await self._http.post(
                f"/chat/getBase64FromMediaMessage/{self.account}",
                json={
                    "message": {"key": {"id": message.message_id}},
                    "convertToMp4": False,
                },
            )
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._request_error(None, _transport_reason(error)) from error
        if response.status_code in _MEDIA_GONE_STATUSES:
            raise self._media_unavailable(message.message_id)
        if not response.is_success:
            raise self._request_error(response.status_code, "refused")
        body: Mapping[str, object] | None = json_object(response)
        if body is None:
            raise self._request_error(response.status_code, "unreadable response")
        encoded: object = body.get("base64")
        if not encoded:
            raise self._media_unavailable(message.message_id)
        if not isinstance(encoded, str):
            raise self._request_error(response.status_code, "unreadable response")
        try:
            content: bytes = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise self._request_error(
                response.status_code, "unreadable response"
            ) from error
        mimetype: object = body.get("mimetype")
        file_name: object = body.get("fileName")
        return WhatsAppMedia(
            content=content,
            mimetype=mimetype if isinstance(mimetype, str) else "",
            file_name=file_name if isinstance(file_name, str) else "",
        )

    async def get_status(self) -> WhatsAppConnectionStatus:
        """Read the connection state of the instance.

        Returns:
            WhatsAppConnectionStatus: Connected when the state is ``"open"``.

        Raises:
            WhatsAppRequestError: If Evolution cannot be reached, refuses, or
                answers without a state.
        """
        try:
            response: httpx.Response = await self._http.get(
                f"/instance/connectionState/{self.account}"
            )
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._request_error(None, _transport_reason(error)) from error
        if not response.is_success:
            raise self._request_error(response.status_code, "refused")
        body: Mapping[str, object] = json_object(response) or {}
        nested: object = body.get("instance")
        source: Mapping[str, object] = (
            cast("dict[str, object]", nested) if isinstance(nested, dict) else body
        )
        state: object = source.get("state")
        if not isinstance(state, str):
            raise self._request_error(response.status_code, "unreadable response")
        return WhatsAppConnectionStatus(
            provider=self.provider_name,
            account=self.account,
            connected=state == "open",
            state=state,
        )

    def parse_webhook(
        self, body: bytes, headers: Mapping[str, str]
    ) -> list[WhatsAppInboundMessage]:
        """Check the token and read the message of a webhook request.

        Args:
            body (bytes): The request body.
            headers (Mapping[str, str]): The request headers.

        Returns:
            list[WhatsAppInboundMessage]: The one-to-one message of a contact,
            possibly of another instance; ``[]`` for anything else, a body that
            is not a JSON object or is nested too deeply to decode included.

        Raises:
            WhatsAppWebhookSignatureError: If the token is missing or wrong, or
                the configured one is blank.
        """
        if not secret_matches(
            header_value(headers, EVOLUTION_TOKEN_HEADER), self._webhook_token
        ):
            raise WhatsAppWebhookSignatureError.build(
                provider=self.provider_name, account=self.account
            )
        try:
            payload: object = json.loads(body)
        except (ValueError, RecursionError):
            payload = None
        if not isinstance(payload, dict):
            _logger.warning("Evolution webhook body is not a JSON object")
            return []
        return parse_evolution_payload(cast("dict[str, object]", payload))


__all__: list[str] = ["EVOLUTION_TOKEN_HEADER", "EvolutionWhatsAppProvider"]
