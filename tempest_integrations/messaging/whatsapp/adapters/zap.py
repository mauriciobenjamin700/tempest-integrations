"""The canonical WhatsApp contract over the zap-api gateway.

It sits on the generated :class:`~tempest_integrations.messaging.zap.ZapClient`
and on the webhook reader of :mod:`tempest_integrations.messaging.zap`.

The gateway answers a send once it is queued, and its ``message_id`` is the id
of the queued row, which the status notifications carry. A gateway without
persistence answers no id, so ``message_id`` is ``""``.

It is the one provider here with an idempotency key. A send that carries one
keeps the retry policy of the client, because the gateway drops the repeat; a
send without one is attempted once.

Sending and receiving locations needs a gateway that has the
``/message/send-location`` route. An older one answers ``404`` to the send and
delivers no location.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Final
from urllib.parse import quote

import httpx
from pydantic import ValidationError
from tempest_common.http import CircuitOpenError, HTTPClient

from tempest_integrations._http import single_attempt
from tempest_integrations.errors import (
    WhatsAppInvalidRecipientError,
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
from tempest_integrations.messaging.zap.client import ZapClient
from tempest_integrations.messaging.zap.schemas import (
    AcceptedResponse,
    MessageLocation,
    SendImageBase64Request,
    SendLocationRequest,
    SendTextRequest,
    SessionStatusResponse,
    SessionStatusResponseStatus,
)
from tempest_integrations.messaging.zap.webhooks import (
    ZAP_WEBHOOK_SIGNATURE_HEADER,
    ZapChatTypeEnum,
    ZapInboundMediaTypeEnum,
    ZapInboundMessage,
    ZapWebhookDelivery,
    parse_delivery,
    verify_signature,
)

_logger: logging.Logger = logging.getLogger(__name__)

_DEFAULT_IMAGE_MIMETYPE: Final[str] = "image/jpeg"
"""Sent for an image without a MIME type."""

_NOT_FOUND: Final[int] = 404
"""What the gateway answers for media it does not have."""

_UNSAFE_SEGMENTS: Final[frozenset[str]] = frozenset({"", ".", ".."})
"""Message ids that would change the path of the media request."""

_MESSAGE_TYPES: Final[dict[str, WhatsAppMessageTypeEnum]] = {
    ZapInboundMediaTypeEnum.IMAGE.value: WhatsAppMessageTypeEnum.IMAGE,
    ZapInboundMediaTypeEnum.VIDEO.value: WhatsAppMessageTypeEnum.VIDEO,
    ZapInboundMediaTypeEnum.AUDIO.value: WhatsAppMessageTypeEnum.AUDIO,
    ZapInboundMediaTypeEnum.DOCUMENT.value: WhatsAppMessageTypeEnum.DOCUMENT,
    ZapInboundMediaTypeEnum.STICKER.value: WhatsAppMessageTypeEnum.STICKER,
}
"""The gateway's media type to the contract's message type."""

_WITHOUT_MEDIA: Final[frozenset[WhatsAppMessageTypeEnum]] = frozenset(
    {
        WhatsAppMessageTypeEnum.TEXT,
        WhatsAppMessageTypeEnum.LOCATION,
        WhatsAppMessageTypeEnum.REPLY,
    }
)
"""Kinds of message that have no file."""


def _message_type(message: ZapInboundMessage) -> WhatsAppMessageTypeEnum:
    """Read the kind of a received message.

    Args:
        message (ZapInboundMessage): The message.

    Returns:
        WhatsAppMessageTypeEnum: ``UNKNOWN`` when it has no location, media or
        text.
    """
    if message.location is not None:
        return WhatsAppMessageTypeEnum.LOCATION
    if message.media_type is not None:
        return _MESSAGE_TYPES.get(message.media_type, WhatsAppMessageTypeEnum.UNKNOWN)
    if message.text is not None:
        return WhatsAppMessageTypeEnum.TEXT
    return WhatsAppMessageTypeEnum.UNKNOWN


def _location(location: MessageLocation | None) -> WhatsAppLocation | None:
    """Translate a received location.

    Args:
        location (MessageLocation | None): What the gateway delivered.

    Returns:
        WhatsAppLocation | None: The same point, ``None`` without one.
    """
    if location is None:
        return None
    return WhatsAppLocation(
        latitude=location.latitude,
        longitude=location.longitude,
        name=location.name or "",
        address=location.address or "",
    )


class ZapWhatsAppProvider:
    """One number of a zap-api gateway, the one its API key is bound to.

    Status and media reads keep the retry policy of the client.

    Attributes:
        provider_name (str): ``"zap"``.
        account (str): The gateway session.
        capabilities (frozenset[WhatsAppCapabilityEnum]): All of them.
    """

    provider_name: str = WhatsAppProviderNameEnum.ZAP.value
    capabilities: frozenset[WhatsAppCapabilityEnum] = ALL_CAPABILITIES

    def __init__(self, http: HTTPClient, *, session: str, webhook_secret: str) -> None:
        """Bind the provider to a session.

        Args:
            http (HTTPClient): Client built by
                :func:`~tempest_integrations.messaging.zap.zap_http_client`
                with the API key of the session.
            session (str): The session slug. The key is what selects the
                number; this names it in results and errors.
            webhook_secret (str): Secret registered with the webhook on the
                gateway. A blank one refuses every request.
        """
        self.account: str = session
        self._http: HTTPClient = http
        self._client: ZapClient = ZapClient(http)
        self._single_client: ZapClient = ZapClient(single_attempt(http))
        self._webhook_secret: str = webhook_secret

    def _send_error(self, status: int | None, reason: str) -> WhatsAppSendError:
        """Build the error of a failed send.

        Args:
            status (int | None): The gateway's HTTP status, ``None`` without
                one.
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
            status (int | None): The gateway's HTTP status, ``None`` without
                one.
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
        to: str,
        idempotency_key: str | None,
        call: Callable[[ZapClient, str], Awaitable[AcceptedResponse]],
    ) -> WhatsAppSendResult:
        """Make one send and translate its answer and its failures.

        Args:
            capability (WhatsAppCapabilityEnum): What the send needs.
            to (str): The recipient as the caller gave it.
            idempotency_key (str | None): The key, which decides whether the
                send may be retried.
            call (Callable[[ZapClient, str], Awaitable[AcceptedResponse]]):
                Builds the body and sends it, given the client to use and the
                recipient's digits.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppUnsupportedError: If ``capability`` is missing.
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number of
                10 to 15 digits.
            WhatsAppSendError: If the message breaks a limit of the gateway,
                or the gateway cannot be reached, refuses, or answers something
                that is not a send reply.
        """
        require_capability(self, capability)
        number: str = normalize_recipient(
            to, provider=self.provider_name, account=self.account
        )
        client: ZapClient = (
            self._single_client if idempotency_key is None else self._client
        )
        try:
            accepted: AcceptedResponse = await call(client, number)
        except httpx.HTTPStatusError as error:
            raise self._send_error(error.response.status_code, "refused") from error
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._send_error(None, type(error).__name__) from error
        except ValidationError as error:
            if error.title == AcceptedResponse.__name__:
                raise self._send_error(None, "unreadable response") from None
            fields: set[str] = {str(item["loc"][0]) for item in error.errors()}
            if "to" in fields:
                raise WhatsAppInvalidRecipientError.build(
                    provider=self.provider_name, account=self.account, to=to
                ) from None
            raise self._send_error(
                None, f"invalid {', '.join(sorted(fields))}"
            ) from None
        except (ValueError, RecursionError) as error:
            raise self._send_error(None, "unreadable response") from error
        return WhatsAppSendResult(
            provider=self.provider_name,
            account=self.account,
            message_id=accepted.id or "",
        )

    async def send_text(
        self, to: str, text: str, *, idempotency_key: str | None = None
    ) -> WhatsAppSendResult:
        """Send a text message.

        Args:
            to (str): The recipient's phone number, country code first.
            text (str): The message.
            idempotency_key (str | None): A new key per message, repeated when
                that message is retried.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If the send is refused or fails.
        """
        return await self._send(
            WhatsAppCapabilityEnum.SEND_TEXT,
            to,
            idempotency_key,
            lambda client, number: client.send_text(
                body=SendTextRequest(to=number, text=text),
                idempotency_key=idempotency_key,
            ),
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
            image (WhatsAppMedia): The image. Its file name is not sent.
            caption (str): Text shown under it.
            idempotency_key (str | None): A new key per message, repeated when
                that message is retried.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If the send is refused or fails.
        """
        mimetype: str = image.mimetype or _DEFAULT_IMAGE_MIMETYPE
        encoded: str = base64.b64encode(image.content).decode("ascii")
        return await self._send(
            WhatsAppCapabilityEnum.SEND_IMAGE,
            to,
            idempotency_key,
            lambda client, number: client.send_image_base64(
                body=SendImageBase64Request(
                    to=number,
                    data=f"data:{mimetype};base64,{encoded}",
                    caption=caption or None,
                ),
                idempotency_key=idempotency_key,
            ),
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
            location (WhatsAppLocation): The point. The gateway refuses
                latitude and longitude both ``0``.
            idempotency_key (str | None): A new key per message, repeated when
                that message is retried.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppSendError: If the send is refused or fails.
        """
        return await self._send(
            WhatsAppCapabilityEnum.SEND_LOCATION,
            to,
            idempotency_key,
            lambda client, number: client.send_location(
                body=SendLocationRequest(
                    to=number,
                    latitude=location.latitude,
                    longitude=location.longitude,
                    name=location.name or None,
                    address=location.address or None,
                ),
                idempotency_key=idempotency_key,
            ),
        )

    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia:
        """Fetch the stored file of a received message.

        The request is made here rather than through
        :meth:`ZapClient.get_message_media`, which returns the bytes without
        the ``Content-Type`` that names their MIME type.

        Args:
            message (WhatsAppInboundMessage): A message of this session.

        Returns:
            WhatsAppMedia: The file, without a name.

        Raises:
            WhatsAppMediaUnavailableError: If the message has no media, or the
                gateway answers ``404`` or an empty file.
            WhatsAppRequestError: If it cannot be reached or refuses otherwise.
        """
        require_capability(self, WhatsAppCapabilityEnum.DOWNLOAD_MEDIA)
        message_id: str = message.message_id
        if message_id in _UNSAFE_SEGMENTS or message.type in _WITHOUT_MEDIA:
            raise self._media_unavailable(message_id)
        try:
            response: httpx.Response = await self._http.get(
                f"/message/{quote(message_id, safe='')}/media"
            )
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._request_error(None, type(error).__name__) from error
        if response.status_code == _NOT_FOUND:
            raise self._media_unavailable(message_id)
        if not response.is_success:
            raise self._request_error(response.status_code, "refused")
        if not response.content:
            raise self._media_unavailable(message_id)
        content_type: str = response.headers.get("content-type", "")
        return WhatsAppMedia(
            content=response.content,
            mimetype=content_type.partition(";")[0].strip(),
        )

    async def get_status(self) -> WhatsAppConnectionStatus:
        """Read the connection state of the session.

        Returns:
            WhatsAppConnectionStatus: Connected when the state is
            ``"connected"``.

        Raises:
            WhatsAppRequestError: If the gateway cannot be reached, refuses, or
                answers something that is not a status.
        """
        try:
            answer: SessionStatusResponse = await self._client.get_session_status()
        except httpx.HTTPStatusError as error:
            raise self._request_error(error.response.status_code, "refused") from error
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._request_error(None, type(error).__name__) from error
        except (ValueError, RecursionError) as error:
            raise self._request_error(None, "unreadable response") from error
        state: SessionStatusResponseStatus = SessionStatusResponseStatus(answer.status)
        return WhatsAppConnectionStatus(
            provider=self.provider_name,
            account=self.account,
            connected=state is SessionStatusResponseStatus.CONNECTED,
            state=state.value,
        )

    def parse_webhook(
        self, body: bytes, headers: Mapping[str, str]
    ) -> list[WhatsAppInboundMessage]:
        """Check the signature and read the message of a webhook request.

        A live location arrives as ``LOCATION`` like a pin, once per update;
        ``raw["location"]["live"]`` tells it apart.

        Args:
            body (bytes): The request body, exactly as received.
            headers (Mapping[str, str]): The request headers.

        Returns:
            list[WhatsAppInboundMessage]: The one-to-one message of a contact,
            possibly of another session; ``[]`` for a group, a status
            notification, a sender whose number the gateway does not know, or a
            body this version cannot read.

        Raises:
            WhatsAppWebhookSignatureError: If the signature is missing or
                wrong, or the configured secret is blank.
        """
        signature: str | None = header_value(headers, ZAP_WEBHOOK_SIGNATURE_HEADER)
        if not verify_signature(body, signature, self._webhook_secret):
            raise WhatsAppWebhookSignatureError.build(
                provider=self.provider_name, account=self.account
            )
        delivery: ZapWebhookDelivery = parse_delivery(body)
        if delivery.event is None:
            _logger.warning("zap webhook not understood: event %r", delivery.event_name)
            return []
        inbound: ZapInboundMessage | None = delivery.inbound
        if inbound is None or inbound.chat_type not in (None, ZapChatTypeEnum.DM):
            return []
        if not inbound.chat_key:
            _logger.warning(
                "zap message %s dropped: sender number unknown", inbound.message_id
            )
            return []
        return [
            WhatsAppInboundMessage(
                provider=self.provider_name,
                account=inbound.session or self.account,
                message_id=inbound.message_id,
                sender=inbound.chat_key,
                type=_message_type(inbound),
                text=inbound.text or "",
                location=_location(inbound.location),
                sender_name=inbound.push_name or "",
                timestamp=inbound.timestamp,
                raw=dict(delivery.payload),
            )
        ]


__all__: list[str] = ["ZapWhatsAppProvider"]
