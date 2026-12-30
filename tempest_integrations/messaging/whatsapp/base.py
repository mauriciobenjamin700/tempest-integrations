"""The canonical WhatsApp contract every bundled provider is mapped into.

A service that talks over WhatsApp should depend on this module, never on the
shape of a provider, so that changing provider is configuration. It covers
what a one-to-one bot needs: sending text, image and location, downloading the
media of a received message, reading the connection state, and reading the
webhook into :class:`WhatsAppInboundMessage`.

One provider object is bound to one number, exposed as
:attr:`WhatsAppProvider.account`.

The translation lives in ``messaging/whatsapp/adapters/``. The contract knows
no provider; an adapter knows both.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from pydantic import ConfigDict, Field
from tempest_common.enums import BaseStrEnum
from tempest_common.fields import RawTextField
from tempest_common.schemas import BaseSchema

from tempest_integrations._schema import EnumSafeSchema


class WhatsAppProviderNameEnum(BaseStrEnum):
    """The providers this package knows.

    Attributes:
        EVOLUTION (str): Evolution API.
        ZAP (str): The zap-api gateway.
        CLOUD_API (str): Meta's WhatsApp Cloud API.
        FAKE (str): The in-memory fake used in tests.
    """

    EVOLUTION = "evolution"
    ZAP = "zap"
    CLOUD_API = "cloud_api"
    FAKE = "fake"


class WhatsAppCapabilityEnum(BaseStrEnum):
    """What a provider may or may not be able to do.

    Attributes:
        SEND_TEXT (str): Send a text message.
        SEND_IMAGE (str): Send an image.
        SEND_LOCATION (str): Send a map pin.
        RECEIVE_LOCATION (str): Deliver a location the contact shared.
        DOWNLOAD_MEDIA (str): Download the media of a received message.
    """

    SEND_TEXT = "send_text"
    SEND_IMAGE = "send_image"
    SEND_LOCATION = "send_location"
    RECEIVE_LOCATION = "receive_location"
    DOWNLOAD_MEDIA = "download_media"


class WhatsAppMessageTypeEnum(BaseStrEnum):
    """The kind of a received message.

    Attributes:
        TEXT (str): Plain or extended text.
        IMAGE (str): An image.
        VIDEO (str): A video.
        AUDIO (str): An audio or voice note.
        DOCUMENT (str): A file.
        STICKER (str): A sticker.
        LOCATION (str): A shared location.
        REPLY (str): The choice of a button or list row.
        UNKNOWN (str): A type this version does not know.
    """

    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"
    DOCUMENT = "document"
    STICKER = "sticker"
    LOCATION = "location"
    REPLY = "reply"
    UNKNOWN = "unknown"


class WhatsAppLocation(EnumSafeSchema):
    """A point on the map.

    Attributes:
        latitude (float): Degrees, from -90 to 90.
        longitude (float): Degrees, from -180 to 180.
        name (str): Name of the place, or ``""``.
        address (str): Address of the place, or ``""``.
    """

    latitude: float = Field(ge=-90, le=90, description="Latitude em graus.")
    longitude: float = Field(ge=-180, le=180, description="Longitude em graus.")
    name: str = Field(default="", description="Nome do local.")
    address: str = Field(default="", description="Endereço do local.")


class WhatsAppMedia(BaseSchema):
    """The bytes of an image, audio, video or document.

    ``content`` is base64 in JSON, so a consumer that serializes the object,
    to hand it to a task queue for instance, gets the same bytes back.

    Attributes:
        content (bytes): The file itself.
        mimetype (str): Its MIME type, or ``""``.
        file_name (str): Its file name, or ``""``.
        model_config (ConfigDict): ``BaseSchema``'s configuration with bytes
            serialized and read as base64.
    """

    model_config = ConfigDict(
        extra="ignore",
        from_attributes=True,
        use_enum_values=True,
        str_strip_whitespace=True,
        validate_assignment=True,
        arbitrary_types_allowed=True,
        ser_json_bytes="base64",
        val_json_bytes="base64",
    )

    content: bytes = Field(description="Conteúdo do arquivo.")
    mimetype: str = Field(default="", description="Tipo MIME.")
    file_name: str = Field(default="", description="Nome do arquivo.")


class WhatsAppInboundMessage(EnumSafeSchema):
    """A one-to-one message a contact sent, whatever the provider.

    Attributes:
        provider (str): A :class:`WhatsAppProviderNameEnum` value.
        account (str): The number that received it.
        message_id (str): The provider's id; the deduplication key.
        sender (str): Digits only, country code first, as the provider
            delivered them.
        type (WhatsAppMessageTypeEnum): The kind of message.
        text (str): Text, caption or document file name, kept exactly as sent.
        reply_id (str): Id of the chosen button or list row, or ``""``.
        location (WhatsAppLocation | None): The shared location.
        mimetype (str): MIME type of the media, or ``""``.
        file_name (str): File name of the media, or ``""``.
        sender_name (str): The contact's push name, or ``""``.
        timestamp (datetime | None): When it was sent.
        raw (dict[str, object]): The provider's own message object.
    """

    provider: str = Field(description="Provedor que entregou a mensagem.")
    account: str = Field(description="Número que recebeu a mensagem.")
    message_id: str = Field(description="Identificador no provedor.")
    sender: str = Field(description="Telefone do remetente, só dígitos.")
    type: WhatsAppMessageTypeEnum = Field(description="Tipo da mensagem.")
    text: RawTextField = Field(default="", description="Texto ou legenda.")
    reply_id: str = Field(default="", description="Id da opção escolhida.")
    location: WhatsAppLocation | None = Field(
        default=None, description="Localização compartilhada."
    )
    mimetype: str = Field(default="", description="Tipo MIME da mídia.")
    file_name: str = Field(default="", description="Nome do arquivo.")
    sender_name: str = Field(default="", description="Nome do remetente.")
    timestamp: datetime | None = Field(default=None, description="Data do envio.")
    raw: dict[str, object] = Field(
        default_factory=dict, description="Mensagem original do provedor."
    )


class WhatsAppSendResult(EnumSafeSchema):
    """A send the provider accepted.

    Attributes:
        provider (str): A :class:`WhatsAppProviderNameEnum` value.
        account (str): The number that sent it.
        message_id (str): The provider's id; ``""`` when it answers none.
    """

    provider: str = Field(description="Provedor usado no envio.")
    account: str = Field(description="Número que enviou.")
    message_id: str = Field(description="Identificador no provedor.")


class WhatsAppConnectionStatus(EnumSafeSchema):
    """Whether the number is connected.

    Attributes:
        provider (str): A :class:`WhatsAppProviderNameEnum` value.
        account (str): The number asked about.
        connected (bool): Whether it can send and receive.
        state (str): The provider's own word for the state.
    """

    provider: str = Field(description="Provedor consultado.")
    account: str = Field(description="Número consultado.")
    connected: bool = Field(description="Se o número está conectado.")
    state: str = Field(description="Estado nas palavras do provedor.")


class WhatsAppProvider(Protocol):
    """One WhatsApp number, over whichever provider.

    A send that returns has been accepted; a failed one raises a
    :class:`~tempest_integrations.errors.WhatsAppError`.

    Attributes:
        provider_name (str): A :class:`WhatsAppProviderNameEnum` value.
        account (str): The instance, session or phone number id.
        capabilities (frozenset[WhatsAppCapabilityEnum]): What it can do.
            Anything else raises
            :class:`~tempest_integrations.errors.WhatsAppUnsupportedError`
            before a request is made.
    """

    provider_name: str
    account: str
    capabilities: frozenset[WhatsAppCapabilityEnum]

    async def send_text(
        self, to: str, text: str, *, idempotency_key: str | None = None
    ) -> WhatsAppSendResult:
        """Send a text message.

        Args:
            to (str): The recipient's phone number, country code first.
            text (str): The message.
            idempotency_key (str | None): Forwarded where the provider
                supports it.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppError: If the send is refused or fails.
        """
        ...

    async def send_image(
        self,
        to: str,
        image: WhatsAppMedia,
        *,
        caption: str = "",
        idempotency_key: str | None = None,
    ) -> WhatsAppSendResult:
        """Send an image.

        Args:
            to (str): The recipient's phone number, country code first.
            image (WhatsAppMedia): The image.
            caption (str): Text shown under it.
            idempotency_key (str | None): Forwarded where the provider
                supports it.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppError: If the send is refused or fails.
        """
        ...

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
            idempotency_key (str | None): Forwarded where the provider
                supports it.

        Returns:
            WhatsAppSendResult: The accepted send.

        Raises:
            WhatsAppError: If the send is refused or fails.
        """
        ...

    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia:
        """Download the media of a received message.

        Args:
            message (WhatsAppInboundMessage): A message this provider parsed.

        Returns:
            WhatsAppMedia: The file.

        Raises:
            WhatsAppError: If there is no media or it cannot be read.
        """
        ...

    async def get_status(self) -> WhatsAppConnectionStatus:
        """Read the connection state of the number.

        Returns:
            WhatsAppConnectionStatus: The state.

        Raises:
            WhatsAppError: If it cannot be read.
        """
        ...

    def parse_webhook(
        self, body: bytes, headers: Mapping[str, str]
    ) -> list[WhatsAppInboundMessage]:
        """Authenticate a webhook request and read its messages.

        Args:
            body (bytes): The request body, exactly as received.
            headers (Mapping[str, str]): The request headers.

        Returns:
            list[WhatsAppInboundMessage]: The one-to-one messages from
            contacts, possibly of another account; ``[]`` for any other
            event.

        Raises:
            WhatsAppWebhookSignatureError: If the request is not proven to
                come from the provider.
        """
        ...
