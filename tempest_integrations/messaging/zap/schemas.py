"""Pydantic schemas generated from the zap-api OpenAPI specification.

Do not edit by hand — run `make zap-regen` to refresh.

Field names are Python-idiomatic; the wire name is attached as a
Pydantic ``alias`` whenever the two differ, and every model enables
``populate_by_name`` so both spellings are accepted on input. Call
``model_dump(by_alias=True)`` to serialize back to the wire shape.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import ConfigDict, Field
from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema


class AcceptedResponseStatus(BaseStrEnum):
    """Allowed values for AcceptedResponseStatus."""

    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"


class HistoryMessageDirection(BaseStrEnum):
    """Allowed values for HistoryMessageDirection."""

    INCOMING = "incoming"
    OUTGOING = "outgoing"


class SessionStatusResponseStatus(BaseStrEnum):
    """Allowed values for SessionStatusResponseStatus."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"


class TypingRequestState(BaseStrEnum):
    """Allowed values for TypingRequestState."""

    COMPOSING = "composing"
    RECORDING = "recording"
    PAUSED = "paused"


class AcceptedResponse(BaseSchema):
    """Schema generated for AcceptedResponse.

    Attributes:
        id (str | None): Undocumented in the spec.
        status (AcceptedResponseStatus | None): Undocumented in the spec.
        deduped (bool): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    id: str | None
    status: AcceptedResponseStatus | None
    deduped: bool


class CheckNumberResponse(BaseSchema):
    """Schema generated for CheckNumberResponse.

    Attributes:
        number (str): Undocumented in the spec.
        exists (bool): Undocumented in the spec.
        jid (str | None): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    number: str
    exists: bool
    jid: str | None


class ErrorResponse(BaseSchema):
    """Schema generated for ErrorResponse.

    Attributes:
        error (str): Undocumented in the spec.
        code (str | None): Machine-readable reason, stable across wording changes.
            Present on the `/group` endpoints.
        details (dict[str, Any] | None): Structured context, such as the fields that
            failed validation.
    """

    error: str
    code: str | None = Field(
        description=(
            "Machine-readable reason, stable across wording changes. Present on the "
            "`/group` endpoints."
        ),
        default=None,
    )
    details: dict[str, Any] | None = Field(
        description="Structured context, such as the fields that failed validation.",
        default=None,
    )


class GroupHistoryAcceptedResponse(BaseSchema):
    """Schema generated for GroupHistoryAcceptedResponse.

    Attributes:
        request_id (str): Undocumented in the spec.
        count (int): Undocumented in the spec.
        before (datetime): The search goes back from this instant.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    request_id: str = Field(
        validation_alias="requestId",
        serialization_alias="requestId",
    )
    count: int
    before: datetime = Field(description="The search goes back from this instant.")


class GroupHistoryRequest(BaseSchema):
    """Schema generated for GroupHistoryRequest.

    Attributes:
        count (int | None): How many older messages to ask for (1-50).
    """

    count: int | None = Field(
        description="How many older messages to ask for (1-50).",
        ge=1,
        le=50,
        default=None,
    )


class GroupMember(BaseSchema):
    """Schema generated for GroupMember.

    Attributes:
        participant (str): Undocumented in the spec.
        participant_number (str | None): Phone digits, or null when WhatsApp does not
            disclose them.
        admin (bool): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    participant: str
    participant_number: str | None = Field(
        validation_alias="participantNumber",
        serialization_alias="participantNumber",
        description="Phone digits, or null when WhatsApp does not disclose them.",
    )
    admin: bool


class GroupSender(BaseSchema):
    """Schema generated for GroupSender.

    Attributes:
        participant (str | None): Undocumented in the spec.
        participant_number (str | None): Undocumented in the spec.
        push_name (str | None): Undocumented in the spec.
        messages (int): How many stored messages they wrote.
        first_at (datetime): Undocumented in the spec.
        last_at (datetime): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    participant: str | None
    participant_number: str | None = Field(
        validation_alias="participantNumber",
        serialization_alias="participantNumber",
    )
    push_name: str | None = Field(
        validation_alias="pushName",
        serialization_alias="pushName",
    )
    messages: int = Field(description="How many stored messages they wrote.")
    first_at: datetime = Field(
        validation_alias="firstAt",
        serialization_alias="firstAt",
    )
    last_at: datetime = Field(validation_alias="lastAt", serialization_alias="lastAt")


class GroupSummary(BaseSchema):
    """Schema generated for GroupSummary.

    Attributes:
        chat (str): Group JID. Pass it as `chat` to send to the group.
        subject (str): Undocumented in the spec.
        size (int): Number of members.
        announce (bool): Whether only admins may write.
    """

    model_config = ConfigDict(extra="allow")

    chat: str = Field(description="Group JID. Pass it as `chat` to send to the group.")
    subject: str
    size: int = Field(description="Number of members.")
    announce: bool = Field(description="Whether only admins may write.")


class MessageLocation(BaseSchema):
    """Schema generated for MessageLocation.

    Attributes:
        latitude (float): Latitude in degrees. (0,0) is treated as missing and never
            delivered.
        longitude (float): Longitude in degrees. (0,0) is treated as missing and never
            delivered.
        name (str | None): Name of the place, cut at 256 characters; `null` when absent.
        address (str | None): Street address, cut at 1024 characters; `null` when
            absent.
        live (bool): `true` for a live location, which the sender keeps updating: the
            updates repeat.
    """

    model_config = ConfigDict(extra="allow")

    latitude: float = Field(
        description=(
            "Latitude in degrees. (0,0) is treated as missing and never delivered."
        ),
        ge=-90,
        le=90,
    )
    longitude: float = Field(
        description=(
            "Longitude in degrees. (0,0) is treated as missing and never delivered."
        ),
        ge=-180,
        le=180,
    )
    name: str | None = Field(
        description="Name of the place, cut at 256 characters; `null` when absent.",
    )
    address: str | None = Field(
        description="Street address, cut at 1024 characters; `null` when absent.",
    )
    live: bool = Field(
        description=(
            "`true` for a live location, which the sender keeps updating: the updates "
            "repeat."
        ),
    )


class QrResponse(BaseSchema):
    """Schema generated for QrResponse.

    Attributes:
        qr (str): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    qr: str


class ReactionRequest(BaseSchema):
    """Schema generated for ReactionRequest.

    Attributes:
        to (str): Undocumented in the spec.
        message_id (str): Undocumented in the spec.
        emoji (str): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str = Field(
        min_length=1,
        max_length=128,
        pattern="^\\d{10,15}(@s\\.whatsapp\\.net)?$",
    )
    message_id: str = Field(
        validation_alias="messageId",
        serialization_alias="messageId",
        min_length=1,
        max_length=128,
    )
    emoji: str = Field(max_length=16)


class ReadRequest(BaseSchema):
    """Schema generated for ReadRequest.

    Attributes:
        to (str): Undocumented in the spec.
        message_ids (list[str]): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str = Field(
        min_length=1,
        max_length=128,
        pattern="^\\d{10,15}(@s\\.whatsapp\\.net)?$",
    )
    message_ids: list[str] = Field(
        validation_alias="messageIds",
        serialization_alias="messageIds",
        min_length=1,
        max_length=100,
    )


class SendAudioBase64Request(BaseSchema):
    """Schema generated for SendAudioBase64Request.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        data (str): File contents, base64-encoded. A `data:` URL prefix is accepted.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    data: str = Field(
        description="File contents, base64-encoded. A `data:` URL prefix is accepted.",
        min_length=1,
        max_length=14000000,
    )


class SendAudioRequest(BaseSchema):
    """Schema generated for SendAudioRequest.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        media (str): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    media: str = Field(min_length=1, max_length=8192)


class SendDocumentBase64Request(BaseSchema):
    """Schema generated for SendDocumentBase64Request.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        data (str): File contents, base64-encoded. A `data:` URL prefix is accepted.
        file_name (str): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    data: str = Field(
        description="File contents, base64-encoded. A `data:` URL prefix is accepted.",
        min_length=1,
        max_length=14000000,
    )
    file_name: str = Field(
        validation_alias="fileName",
        serialization_alias="fileName",
        min_length=1,
        max_length=255,
        pattern="^[^\\\\/\\x00]+$",
    )


class SendDocumentRequest(BaseSchema):
    """Schema generated for SendDocumentRequest.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        media (str): Undocumented in the spec.
        file_name (str): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    media: str = Field(min_length=1, max_length=8192)
    file_name: str = Field(
        validation_alias="fileName",
        serialization_alias="fileName",
        min_length=1,
        max_length=255,
        pattern="^[^\\\\/\\x00]+$",
    )


class SendImageBase64Request(BaseSchema):
    """Schema generated for SendImageBase64Request.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        data (str): File contents, base64-encoded. A `data:` URL prefix is accepted.
        caption (str | None): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    data: str = Field(
        description="File contents, base64-encoded. A `data:` URL prefix is accepted.",
        min_length=1,
        max_length=14000000,
    )
    caption: str | None = Field(max_length=4096, default=None)


class SendImageRequest(BaseSchema):
    """Schema generated for SendImageRequest.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        media (str): Undocumented in the spec.
        caption (str | None): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    media: str = Field(min_length=1, max_length=8192)
    caption: str | None = Field(max_length=4096, default=None)


class SendLocationRequest(BaseSchema):
    """Schema generated for SendLocationRequest.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        latitude (float): Latitude in degrees, -90 to 90. Cannot be 0 together with
            `longitude`.
        longitude (float): Longitude in degrees, -180 to 180. Cannot be 0 together with
            `latitude`.
        name (str | None): Name of the place, shown as the pin's title.
        address (str | None): Street address, shown under the name.
    """

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    latitude: float = Field(
        description=(
            "Latitude in degrees, -90 to 90. Cannot be 0 together with `longitude`."
        ),
        ge=-90,
        le=90,
    )
    longitude: float = Field(
        description=(
            "Longitude in degrees, -180 to 180. Cannot be 0 together with `latitude`."
        ),
        ge=-180,
        le=180,
    )
    name: str | None = Field(
        description="Name of the place, shown as the pin's title.",
        min_length=1,
        max_length=256,
        default=None,
    )
    address: str | None = Field(
        description="Street address, shown under the name.",
        min_length=1,
        max_length=1024,
        default=None,
    )


class SendStatusRequest(BaseSchema):
    """Schema generated for SendStatusRequest.

    Attributes:
        text (str): Undocumented in the spec.
        recipients (list[str]): Phone numbers (digits only) that will see the status —
            Baileys' `statusJidList`. A number without a WhatsApp account is skipped.
        background_color (str | None): Background of the text status, `#RRGGBB` or
            `#AARRGGBB`.
        link_preview (bool | None): Build a link preview from the Open Graph tags of the
            first http(s) URL in the text (default `true`). A page that cannot be
            fetched sends the text without a preview; `false` skips the fetch.
    """

    model_config = ConfigDict(populate_by_name=True)

    text: str = Field(min_length=1, max_length=4096)
    recipients: list[str] = Field(
        description=(
            "Phone numbers (digits only) that will see the status — Baileys' "
            "`statusJidList`. A number without a WhatsApp account is skipped."
        ),
        min_length=1,
        max_length=256,
    )
    background_color: str | None = Field(
        validation_alias="backgroundColor",
        serialization_alias="backgroundColor",
        description="Background of the text status, `#RRGGBB` or `#AARRGGBB`.",
        pattern="^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$",
        default=None,
    )
    link_preview: bool | None = Field(
        validation_alias="linkPreview",
        serialization_alias="linkPreview",
        description=(
            "Build a link preview from the Open Graph tags of the first http(s) URL in "
            "the text (default `true`). A page that cannot be fetched sends the text "
            "without a preview; `false` skips the fetch."
        ),
        default=None,
    )


class SendTextRequest(BaseSchema):
    """Schema generated for SendTextRequest.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        text (str): Undocumented in the spec.
        link_preview (bool | None): Build a link preview from the Open Graph tags of the
            first http(s) URL in the text (default `true`). A page that cannot be
            fetched sends the text without a preview; `false` skips the fetch.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    text: str = Field(min_length=1, max_length=4096)
    link_preview: bool | None = Field(
        validation_alias="linkPreview",
        serialization_alias="linkPreview",
        description=(
            "Build a link preview from the Open Graph tags of the first http(s) URL in "
            "the text (default `true`). A page that cannot be fetched sends the text "
            "without a preview; `false` skips the fetch."
        ),
        default=None,
    )


class SendVideoBase64Request(BaseSchema):
    """Schema generated for SendVideoBase64Request.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        data (str): File contents, base64-encoded. A `data:` URL prefix is accepted.
        caption (str | None): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    data: str = Field(
        description="File contents, base64-encoded. A `data:` URL prefix is accepted.",
        min_length=1,
        max_length=14000000,
    )
    caption: str | None = Field(max_length=4096, default=None)


class SendVideoRequest(BaseSchema):
    """Schema generated for SendVideoRequest.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        reply_to (str | None): Undocumented in the spec.
        media (str): Undocumented in the spec.
        caption (str | None): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        min_length=1,
        max_length=128,
        default=None,
    )
    media: str = Field(min_length=1, max_length=8192)
    caption: str | None = Field(max_length=4096, default=None)


class SessionStartResponse(BaseSchema):
    """Schema generated for SessionStartResponse.

    Attributes:
        status (SessionStatusResponseStatus): Undocumented in the spec.
        qr (str | None): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    status: SessionStatusResponseStatus
    qr: str | None


class SessionStatusResponse(BaseSchema):
    """Schema generated for SessionStatusResponse.

    Attributes:
        status (SessionStatusResponseStatus): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    status: SessionStatusResponseStatus


class TypingRequest(BaseSchema):
    """Schema generated for TypingRequest.

    Attributes:
        to (str): Undocumented in the spec.
        state (TypingRequestState): Undocumented in the spec.
    """

    to: str = Field(
        min_length=1,
        max_length=128,
        pattern="^\\d{10,15}(@s\\.whatsapp\\.net)?$",
    )
    state: TypingRequestState


class UploadAudioForm(BaseSchema):
    """Schema generated for UploadAudioForm.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        file (bytes): The file itself — the form's only file part
        reply_to (str | None): Message id being replied to, quoted above this one
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    file: bytes = Field(description="The file itself — the form's only file part")
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        description="Message id being replied to, quoted above this one",
        max_length=128,
        default=None,
    )


class UploadDocumentForm(BaseSchema):
    """Schema generated for UploadDocumentForm.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        file (bytes): The file itself — the form's only file part
        file_name (str | None): Name the recipient sees. Falls back to the uploaded
            part's own file name.
        reply_to (str | None): Message id being replied to, quoted above this one
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    file: bytes = Field(description="The file itself — the form's only file part")
    file_name: str | None = Field(
        validation_alias="fileName",
        serialization_alias="fileName",
        description=(
            "Name the recipient sees. Falls back to the uploaded part's own file name."
        ),
        max_length=255,
        default=None,
    )
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        description="Message id being replied to, quoted above this one",
        max_length=128,
        default=None,
    )


class UploadImageForm(BaseSchema):
    """Schema generated for UploadImageForm.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        file (bytes): The file itself — the form's only file part
        caption (str | None): Undocumented in the spec.
        reply_to (str | None): Message id being replied to, quoted above this one
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    file: bytes = Field(description="The file itself — the form's only file part")
    caption: str | None = Field(max_length=4096, default=None)
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        description="Message id being replied to, quoted above this one",
        max_length=128,
        default=None,
    )


class UploadVideoForm(BaseSchema):
    """Schema generated for UploadVideoForm.

    Attributes:
        to (str | None): Recipient phone number, digits only. Mutually exclusive with
            `chat`.
        chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers it.
            Mutually exclusive with `to`.
        file (bytes): The file itself — the form's only file part
        caption (str | None): Undocumented in the spec.
        reply_to (str | None): Message id being replied to, quoted above this one
    """

    model_config = ConfigDict(populate_by_name=True)

    to: str | None = Field(
        description=(
            "Recipient phone number, digits only. Mutually exclusive with `chat`."
        ),
        pattern="^\\d{10,15}$",
        default=None,
    )
    chat: str | None = Field(
        description=(
            "Group JID (`<id>@g.us`), as the inbound webhook delivers it. Mutually "
            "exclusive with `to`."
        ),
        max_length=32,
        pattern="^\\d{5,20}(-\\d{5,15})?@g\\.us$",
        default=None,
    )
    file: bytes = Field(description="The file itself — the form's only file part")
    caption: str | None = Field(max_length=4096, default=None)
    reply_to: str | None = Field(
        validation_alias="replyTo",
        serialization_alias="replyTo",
        description="Message id being replied to, quoted above this one",
        max_length=128,
        default=None,
    )


class GroupDetailResponse(BaseSchema):
    """Schema generated for GroupDetailResponse.

    Attributes:
        chat (str): Group JID. Pass it as `chat` to send to the group.
        subject (str): Undocumented in the spec.
        size (int): Number of members.
        announce (bool): Whether only admins may write.
        description (str | None): Undocumented in the spec.
        created_at (datetime | None): Undocumented in the spec.
        members (list[GroupMember]): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    chat: str = Field(description="Group JID. Pass it as `chat` to send to the group.")
    subject: str
    size: int = Field(description="Number of members.")
    announce: bool = Field(description="Whether only admins may write.")
    description: str | None
    created_at: datetime | None = Field(
        validation_alias="createdAt",
        serialization_alias="createdAt",
    )
    members: list[GroupMember]


class GroupListResponse(BaseSchema):
    """Schema generated for GroupListResponse.

    Attributes:
        groups (list[GroupSummary]): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    groups: list[GroupSummary]


class GroupMessage(BaseSchema):
    """Schema generated for GroupMessage.

    Attributes:
        seq (int): Order the message was stored in. Use it as `after` on `changes`.
        message_id (str): Undocumented in the spec.
        direction (HistoryMessageDirection): Undocumented in the spec.
        participant (str | None): Who wrote, as WhatsApp addressed them. May be a LID.
        participant_number (str | None): Phone digits of who wrote, or null when
            unknown.
        push_name (str | None): Name the author set in their own profile. Not a verified
            identity.
        text (str | None): Undocumented in the spec.
        media_type (str | None): Undocumented in the spec.
        has_media (bool): Whether `GET /message/{messageId}/media` has the file.
        timestamp (datetime): Undocumented in the spec.
        backfilled (bool): True when the message was recovered later instead of arriving
            live. Check it before answering: the conversation may be long over.
        location (MessageLocation | None): Shared location; null unless the message is a
            location pin.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    seq: int = Field(
        description="Order the message was stored in. Use it as `after` on `changes`.",
    )
    message_id: str = Field(
        validation_alias="messageId",
        serialization_alias="messageId",
    )
    direction: HistoryMessageDirection
    participant: str | None = Field(
        description="Who wrote, as WhatsApp addressed them. May be a LID.",
    )
    participant_number: str | None = Field(
        validation_alias="participantNumber",
        serialization_alias="participantNumber",
        description="Phone digits of who wrote, or null when unknown.",
    )
    push_name: str | None = Field(
        validation_alias="pushName",
        serialization_alias="pushName",
        description=(
            "Name the author set in their own profile. Not a verified identity."
        ),
    )
    text: str | None
    media_type: str | None = Field(
        validation_alias="mediaType",
        serialization_alias="mediaType",
    )
    has_media: bool = Field(
        validation_alias="hasMedia",
        serialization_alias="hasMedia",
        description="Whether `GET /message/{messageId}/media` has the file.",
    )
    timestamp: datetime
    backfilled: bool = Field(
        description=(
            "True when the message was recovered later instead of arriving live. Check "
            "it before answering: the conversation may be long over."
        ),
    )
    location: MessageLocation | None = Field(
        description="Shared location; null unless the message is a location pin.",
        default=None,
    )


class GroupSendersResponse(BaseSchema):
    """Schema generated for GroupSendersResponse.

    Attributes:
        senders (list[GroupSender]): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    senders: list[GroupSender]


class HistoryMessage(BaseSchema):
    """Schema generated for HistoryMessage.

    Attributes:
        message_id (str): Undocumented in the spec.
        direction (HistoryMessageDirection): Undocumented in the spec.
        text (str | None): Undocumented in the spec.
        media_type (str | None): Undocumented in the spec.
        location (MessageLocation | None): Shared location; null unless the message is a
            location pin.
        timestamp (datetime): Undocumented in the spec.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    message_id: str = Field(
        validation_alias="messageId",
        serialization_alias="messageId",
    )
    direction: HistoryMessageDirection
    text: str | None
    media_type: str | None = Field(
        validation_alias="mediaType",
        serialization_alias="mediaType",
    )
    location: MessageLocation | None = Field(
        description="Shared location; null unless the message is a location pin.",
        default=None,
    )
    timestamp: datetime


class GroupChangesResponse(BaseSchema):
    """Schema generated for GroupChangesResponse.

    Attributes:
        items (list[GroupMessage]): Undocumented in the spec.
        next_after (int): Send it as `after` on the next call, even when `items` is
            empty.
        has_more (bool): Whether to call again right away instead of waiting.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    items: list[GroupMessage]
    next_after: int = Field(
        validation_alias="nextAfter",
        serialization_alias="nextAfter",
        description="Send it as `after` on the next call, even when `items` is empty.",
    )
    has_more: bool = Field(
        validation_alias="hasMore",
        serialization_alias="hasMore",
        description="Whether to call again right away instead of waiting.",
    )


class GroupMessagePageResponse(BaseSchema):
    """Schema generated for GroupMessagePageResponse.

    Attributes:
        items (list[GroupMessage]): The items on the current page.
        next_cursor (str | None): Cursor for the next page, or null when exhausted.
        has_more (bool): Whether another page is available.
        limit (int): The page size used.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    items: list[GroupMessage] = Field(description="The items on the current page.")
    next_cursor: str | None = Field(
        validation_alias="nextCursor",
        serialization_alias="nextCursor",
        description="Cursor for the next page, or null when exhausted.",
    )
    has_more: bool = Field(
        validation_alias="hasMore",
        serialization_alias="hasMore",
        description="Whether another page is available.",
    )
    limit: int = Field(description="The page size used.", ge=1)


class HistoryResponse(BaseSchema):
    """Schema generated for HistoryResponse.

    Attributes:
        chat (str): Undocumented in the spec.
        messages (list[HistoryMessage]): Undocumented in the spec.
    """

    model_config = ConfigDict(extra="allow")

    chat: str
    messages: list[HistoryMessage]


__all__: list[str] = [
    "AcceptedResponse",
    "AcceptedResponseStatus",
    "CheckNumberResponse",
    "ErrorResponse",
    "GroupChangesResponse",
    "GroupDetailResponse",
    "GroupHistoryAcceptedResponse",
    "GroupHistoryRequest",
    "GroupListResponse",
    "GroupMember",
    "GroupMessage",
    "GroupMessagePageResponse",
    "GroupSender",
    "GroupSendersResponse",
    "GroupSummary",
    "HistoryMessage",
    "HistoryMessageDirection",
    "HistoryResponse",
    "MessageLocation",
    "QrResponse",
    "ReactionRequest",
    "ReadRequest",
    "SendAudioBase64Request",
    "SendAudioRequest",
    "SendDocumentBase64Request",
    "SendDocumentRequest",
    "SendImageBase64Request",
    "SendImageRequest",
    "SendLocationRequest",
    "SendStatusRequest",
    "SendTextRequest",
    "SendVideoBase64Request",
    "SendVideoRequest",
    "SessionStartResponse",
    "SessionStatusResponse",
    "SessionStatusResponseStatus",
    "TypingRequest",
    "TypingRequestState",
    "UploadAudioForm",
    "UploadDocumentForm",
    "UploadImageForm",
    "UploadVideoForm",
]
