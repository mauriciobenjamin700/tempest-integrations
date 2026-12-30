"""The canonical WhatsApp contract over Meta's WhatsApp Cloud API.

The client given to :class:`CloudApiWhatsAppProvider` has
:data:`CLOUD_API_BASE_URL` as its base URL and carries
``Authorization: Bearer <token>`` in its default headers. It must not follow
redirects, which ``HTTPClient`` does not.

Meta signs each webhook body with the app secret
(:data:`CLOUD_API_SIGNATURE_HEADER`) and checks the endpoint once with a
``GET`` handshake, answered through
:meth:`CloudApiWhatsAppProvider.verify_subscription`.

A free-form message is only accepted within 24 hours of the recipient's last
one. A refusal Graph answers to the send itself raises
:class:`~tempest_integrations.errors.WhatsAppOutsideWindowError`; one reported
later in a delivery status is not read, statuses being ignored.

Cloud API has no idempotency key, so ``idempotency_key`` is ignored.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from collections.abc import Mapping
from typing import Final, cast
from urllib.parse import SplitResult, urlsplit

import httpx
from tempest_common.http import CircuitOpenError, HTTPClient

from tempest_integrations._http import single_attempt
from tempest_integrations.errors import (
    WhatsAppMediaUnavailableError,
    WhatsAppOutsideWindowError,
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
from tempest_integrations.messaging.whatsapp.adapters._cloud_api_parse import (
    parse_cloud_api_payload,
)
from tempest_integrations.messaging.whatsapp.base import (
    WhatsAppCapabilityEnum,
    WhatsAppConnectionStatus,
    WhatsAppInboundMessage,
    WhatsAppLocation,
    WhatsAppMedia,
    WhatsAppProviderNameEnum,
    WhatsAppSendResult,
)

_logger: logging.Logger = logging.getLogger(__name__)

DEFAULT_GRAPH_VERSION: Final[str] = "v27.0"
"""Graph API version used by :data:`CLOUD_API_BASE_URL`.

The newest one in Meta's Graph API changelog
(``https://developers.facebook.com/docs/graph-api/changelog``), released on
2026-11-04 and checked on 2026-12-30.
"""

CLOUD_API_BASE_URL: Final[str] = f"https://graph.facebook.com/{DEFAULT_GRAPH_VERSION}"
"""Base URL of the client given to :class:`CloudApiWhatsAppProvider`."""

CLOUD_API_SIGNATURE_HEADER: Final[str] = "X-Hub-Signature-256"
"""Header carrying the HMAC-SHA256 of a webhook body."""

CLOUD_API_OUTSIDE_WINDOW_CODES: Final[frozenset[int]] = frozenset({131047})
"""Graph error codes that mean the 24h customer service window is closed."""

META_MEDIA_HOST_SUFFIXES: Final[tuple[str, ...]] = (
    ".fbcdn.net",
    ".facebook.com",
    ".fbsbx.com",
    ".whatsapp.net",
)
"""Hosts a media URL may point to, since it is fetched with the bearer token."""

_DEFAULT_IMAGE_MIMETYPE: Final[str] = "image/jpeg"
"""Sent for an image without a MIME type."""

_DEFAULT_IMAGE_NAME: Final[str] = "image.jpg"
"""Sent for an image without a file name."""

_MEDIA_ID: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9_-]+")
"""What a media id may hold, so that it stays one path segment."""

_MAX_REASON: Final[int] = 200
"""Characters of Graph's error message kept in an error."""


def _identifier(value: object) -> str:
    """Read an id Graph answered.

    Args:
        value (object): Any JSON value.

    Returns:
        str: ``value`` when it is a non-blank string, else ``""``.
    """
    return value if isinstance(value, str) and value.strip() else ""


def _is_meta_url(url: str) -> bool:
    """Tell whether the bearer token may be sent to a URL.

    Both the standard library's reading and the one ``httpx`` connects by must
    agree, so that a URL the two parse differently is refused.

    Args:
        url (str): The media URL Graph named.

    Returns:
        bool: Whether it is ``https`` on a host under
        :data:`META_MEDIA_HOST_SUFFIXES`.
    """
    try:
        split: SplitResult = urlsplit(url)
        target: httpx.URL = httpx.URL(url)
        hosts: tuple[str, str] = (split.hostname or "", target.host)
    except (ValueError, httpx.InvalidURL):
        return False
    return (
        split.scheme == "https"
        and target.scheme == "https"
        and all(host.endswith(META_MEDIA_HOST_SUFFIXES) for host in hosts)
    )


class CloudApiWhatsAppProvider:
    """One Cloud API phone number.

    Sends and uploads are attempted once. Status and media reads keep the retry
    policy of the client.

    Attributes:
        provider_name (str): ``"cloud_api"``.
        account (str): The phone number id.
        capabilities (frozenset[WhatsAppCapabilityEnum]): All of them.
    """

    provider_name: str = WhatsAppProviderNameEnum.CLOUD_API.value
    capabilities: frozenset[WhatsAppCapabilityEnum] = ALL_CAPABILITIES

    def __init__(
        self,
        http: HTTPClient,
        *,
        phone_number_id: str,
        app_secret: str,
        verify_token: str,
    ) -> None:
        """Bind the provider to a phone number.

        Args:
            http (HTTPClient): Client whose base URL is
                :data:`CLOUD_API_BASE_URL` and whose default headers carry
                ``Authorization``.
            phone_number_id (str): Meta's id of the number.
            app_secret (str): Secret of the Meta app, which signs webhooks. A
                blank one refuses every webhook.
            verify_token (str): Token typed in Meta's webhook configuration. A
                blank one refuses every handshake.
        """
        self.account: str = phone_number_id
        self._http: HTTPClient = http
        self._send_http: HTTPClient = single_attempt(http)
        self._app_secret: str = app_secret
        self._verify_token: str = verify_token

    def _send_error(
        self, status: int | None, reason: str, provider_code: str = ""
    ) -> WhatsAppSendError:
        """Build the error of a failed send.

        Args:
            status (int | None): Graph's HTTP status, ``None`` without one.
            reason (str): Short failure detail.
            provider_code (str): Graph's error code.

        Returns:
            WhatsAppSendError: The error to raise.
        """
        return WhatsAppSendError.build(
            provider=self.provider_name,
            account=self.account,
            upstream_status=status,
            provider_code=provider_code,
            reason=reason,
        )

    def _refusal(self, response: httpx.Response) -> WhatsAppSendError:
        """Read Graph's error body into the error of a refused send.

        Args:
            response (httpx.Response): A response that is not a success.

        Returns:
            WhatsAppSendError: A
            :class:`~tempest_integrations.errors.WhatsAppOutsideWindowError`
            for a code in :data:`CLOUD_API_OUTSIDE_WINDOW_CODES`.
        """
        body: Mapping[str, object] = json_object(response) or {}
        nested: object = body.get("error")
        error: Mapping[str, object] = (
            cast("dict[str, object]", nested) if isinstance(nested, dict) else {}
        )
        code: object = error.get("code")
        message: object = error.get("message")
        reason: str = message[:_MAX_REASON] if isinstance(message, str) else "refused"
        if not isinstance(code, int) or isinstance(code, bool):
            return self._send_error(response.status_code, reason)
        if code in CLOUD_API_OUTSIDE_WINDOW_CODES:
            return WhatsAppOutsideWindowError.build(
                provider=self.provider_name,
                account=self.account,
                upstream_status=response.status_code,
                provider_code=str(code),
                reason=reason,
            )
        return self._send_error(response.status_code, reason, str(code))

    def _request_error(self, status: int | None, reason: str) -> WhatsAppRequestError:
        """Build the error of a failed read.

        Args:
            status (int | None): Graph's HTTP status, ``None`` without one.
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

    def _recipient(self, to: str) -> str:
        """Normalize a recipient of this number.

        Args:
            to (str): The recipient as the caller gave it.

        Returns:
            str: Its digits.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
        """
        return normalize_recipient(
            to, provider=self.provider_name, account=self.account
        )

    async def _post(
        self,
        edge: str,
        *,
        json_body: Mapping[str, object] | None = None,
        data: Mapping[str, str] | None = None,
        files: Mapping[str, tuple[str, bytes, str]] | None = None,
    ) -> tuple[int, Mapping[str, object]]:
        """Post to an edge of the phone number, once.

        Args:
            edge (str): ``messages`` or ``media``.
            json_body (Mapping[str, object] | None): JSON body.
            data (Mapping[str, str] | None): Multipart form fields.
            files (Mapping[str, tuple[str, bytes, str]] | None): Multipart
                files, as name, content and MIME type.

        Returns:
            tuple[int, Mapping[str, object]]: The status and the JSON object of
            a successful answer.

        Raises:
            WhatsAppSendError: If Graph cannot be reached, refuses, or answers
                something that is not a JSON object.
        """
        try:
            response: httpx.Response = await self._send_http.post(
                f"/{self.account}/{edge}", json=json_body, data=data, files=files
            )
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._send_error(None, type(error).__name__) from error
        if not response.is_success:
            raise self._refusal(response)
        body: Mapping[str, object] | None = json_object(response)
        if body is None:
            raise self._send_error(response.status_code, "unreadable response")
        return response.status_code, body

    async def _send(
        self, to: str, kind: str, content: Mapping[str, object]
    ) -> WhatsAppSendResult:
        """Send one message.

        Args:
            to (str): The recipient, digits only.
            kind (str): ``text``, ``image`` or ``location``.
            content (Mapping[str, object]): The object under that key.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppSendError: If the send fails or the answer carries no
                message id.
        """
        status, body = await self._post(
            "messages",
            json_body={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": kind,
                kind: content,
            },
        )
        messages: object = body.get("messages")
        first: object = messages[0] if isinstance(messages, list) and messages else None
        message_id: str = _identifier(
            cast("dict[str, object]", first).get("id")
            if isinstance(first, dict)
            else None
        )
        if not message_id:
            raise self._send_error(status, "unreadable response")
        return WhatsAppSendResult(
            provider=self.provider_name,
            account=self.account,
            message_id=message_id,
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
            WhatsAppOutsideWindowError: If the 24h window is closed.
            WhatsAppSendError: If the send is refused or fails.
        """
        require_capability(self, WhatsAppCapabilityEnum.SEND_TEXT)
        return await self._send(self._recipient(to), "text", {"body": text})

    async def send_image(
        self,
        to: str,
        image: WhatsAppMedia,
        *,
        caption: str = "",
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Upload an image, then send it by its media id.

        Args:
            to (str): The recipient's phone number, country code first.
            image (WhatsAppMedia): The image.
            caption (str): Text shown under it.
            idempotency_key (str | None): Ignored.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppInvalidRecipientError: If ``to`` is not a phone number.
            WhatsAppOutsideWindowError: If the 24h window is closed.
            WhatsAppSendError: If the upload or the send is refused or fails.
        """
        require_capability(self, WhatsAppCapabilityEnum.SEND_IMAGE)
        recipient: str = self._recipient(to)
        mimetype: str = image.mimetype or _DEFAULT_IMAGE_MIMETYPE
        status, body = await self._post(
            "media",
            data={"messaging_product": "whatsapp", "type": mimetype},
            files={
                "file": (
                    image.file_name or _DEFAULT_IMAGE_NAME,
                    image.content,
                    mimetype,
                )
            },
        )
        media_id: str = _identifier(body.get("id"))
        if not media_id:
            raise self._send_error(status, "unreadable response")
        return await self._send(
            recipient, "image", {"id": media_id, "caption": caption}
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
            WhatsAppOutsideWindowError: If the 24h window is closed.
            WhatsAppSendError: If the send is refused or fails.
        """
        require_capability(self, WhatsAppCapabilityEnum.SEND_LOCATION)
        return await self._send(
            self._recipient(to),
            "location",
            {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "name": location.name,
                "address": location.address,
            },
        )

    async def _read(
        self, url: str, *, params: Mapping[str, str] | None = None
    ) -> httpx.Response:
        """Get a URL or Graph path, with the client's retries.

        Args:
            url (str): Path under the base URL, or an absolute URL.
            params (Mapping[str, str] | None): Query parameters; ``None``
                keeps the query of ``url``.

        Returns:
            httpx.Response: The response, whatever its status.

        Raises:
            WhatsAppRequestError: If there is no answer.
        """
        try:
            return await self._http.get(url, params=params)
        except (httpx.HTTPError, CircuitOpenError) as error:
            raise self._request_error(None, type(error).__name__) from error

    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia:
        """Resolve a media id into a URL and fetch the file.

        The URL is fetched only when it is ``https`` on a Meta host, because
        the request carries the bearer token.

        Args:
            message (WhatsAppInboundMessage): A message of this number, with
                the Graph media id in ``raw["media_id"]``.

        Returns:
            WhatsAppMedia: The file.

        Raises:
            WhatsAppMediaUnavailableError: If the message has no usable media
                id, either request answers ``404``, the URL is not allowed, or
                the file is empty.
            WhatsAppRequestError: If Graph cannot be reached, refuses
                otherwise, or answers something that cannot be read.
        """
        require_capability(self, WhatsAppCapabilityEnum.DOWNLOAD_MEDIA)
        media_id: object = message.raw.get("media_id")
        if not isinstance(media_id, str) or not _MEDIA_ID.fullmatch(media_id):
            raise self._media_unavailable(message.message_id)
        lookup: httpx.Response = await self._read(f"/{media_id}")
        if lookup.status_code == 404:
            raise self._media_unavailable(message.message_id)
        if not lookup.is_success:
            raise self._request_error(lookup.status_code, "refused")
        body: Mapping[str, object] = json_object(lookup) or {}
        url: str = _identifier(body.get("url"))
        if not url:
            raise self._request_error(lookup.status_code, "unreadable response")
        if not _is_meta_url(url):
            _logger.warning("Refused a Cloud API media URL outside Meta's hosts")
            raise self._media_unavailable(message.message_id)
        response: httpx.Response = await self._read(url)
        if response.status_code == 404:
            raise self._media_unavailable(message.message_id)
        if not response.is_success:
            raise self._request_error(response.status_code, "refused")
        if not response.content:
            raise self._media_unavailable(message.message_id)
        mimetype: str = _identifier(body.get("mime_type"))
        return WhatsAppMedia(
            content=response.content,
            mimetype=mimetype or response.headers.get("content-type", ""),
            file_name=message.file_name,
        )

    async def get_status(self) -> WhatsAppConnectionStatus:
        """Ask Graph for the ``status`` field of the phone number.

        Returns:
            WhatsAppConnectionStatus: ``state`` is Graph's ``status`` and
            ``connected`` is ``True`` only when it is ``"CONNECTED"``. When
            Graph answers without the field, ``connected`` is ``True`` and
            ``state`` is ``"ok"``: that only says the number answered.

        Raises:
            WhatsAppRequestError: If Graph cannot be reached, refuses, or
                answers something that cannot be read.
        """
        response: httpx.Response = await self._read(
            f"/{self.account}", params={"fields": "status"}
        )
        if not response.is_success:
            raise self._request_error(response.status_code, "refused")
        body: Mapping[str, object] | None = json_object(response)
        if body is None:
            raise self._request_error(response.status_code, "unreadable response")
        state: str = _identifier(body.get("status"))
        return WhatsAppConnectionStatus(
            provider=self.provider_name,
            account=self.account,
            connected=state == "CONNECTED" if state else True,
            state=state or "ok",
        )

    def parse_webhook(
        self, body: bytes, headers: Mapping[str, str]
    ) -> list[WhatsAppInboundMessage]:
        """Check the signature and read the messages of a webhook request.

        Args:
            body (bytes): The request body, exactly as received.
            headers (Mapping[str, str]): The request headers.

        Returns:
            list[WhatsAppInboundMessage]: The one-to-one messages of contacts,
            possibly of other numbers of the app; ``[]`` for anything else, a
            body that is not a JSON object or is nested too deeply to decode
            included.

        Raises:
            WhatsAppWebhookSignatureError: If the signature is missing or
                wrong, or the app secret is blank.
        """
        expected: str = (
            "sha256="
            + hmac.new(
                self._app_secret.encode("utf-8"), body, hashlib.sha256
            ).hexdigest()
        )
        given: str | None = header_value(headers, CLOUD_API_SIGNATURE_HEADER)
        if not self._app_secret.strip() or not secret_matches(given, expected):
            raise WhatsAppWebhookSignatureError.build(
                provider=self.provider_name, account=self.account
            )
        try:
            payload: object = json.loads(body)
        except (ValueError, RecursionError):
            payload = None
        if not isinstance(payload, dict):
            _logger.warning("Cloud API webhook body is not a JSON object")
            return []
        return parse_cloud_api_payload(cast("dict[str, object]", payload))

    def verify_subscription(self, params: Mapping[str, str]) -> str | None:
        """Answer Meta's ``GET`` handshake of the webhook endpoint.

        Not part of
        :class:`~tempest_integrations.messaging.whatsapp.base.WhatsAppProvider`.

        Args:
            params (Mapping[str, str]): The query parameters of the request.

        Returns:
            str | None: ``hub.challenge``, to be answered as the response body,
            or ``None`` when it is missing or not all ASCII digits, which Meta
            never sends and the endpoint must not echo; answer ``400`` on
            ``None``.

        Raises:
            WhatsAppWebhookSignatureError: If ``hub.mode`` is not
                ``"subscribe"``, ``hub.verify_token`` does not match, or the
                configured token is blank.
        """
        if params.get("hub.mode") != "subscribe" or not secret_matches(
            params.get("hub.verify_token"), self._verify_token
        ):
            raise WhatsAppWebhookSignatureError.build(
                provider=self.provider_name, account=self.account
            )
        challenge: str = params.get("hub.challenge", "")
        return challenge if challenge.isascii() and challenge.isdigit() else None


__all__: list[str] = [
    "CLOUD_API_BASE_URL",
    "CLOUD_API_OUTSIDE_WINDOW_CODES",
    "CLOUD_API_SIGNATURE_HEADER",
    "DEFAULT_GRAPH_VERSION",
    "META_MEDIA_HOST_SUFFIXES",
    "CloudApiWhatsAppProvider",
]
