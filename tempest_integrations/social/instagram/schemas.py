"""Typed enums and Pydantic schemas for Instagram OAuth and publishing."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, field_validator, model_validator
from tempest_common.enums import BaseStrEnum
from tempest_common.schemas import BaseSchema

INSTAGRAM_CAPTION_MAX_LENGTH: int = 2200
"""Longest caption Instagram accepts."""

INSTAGRAM_ALT_TEXT_MAX_LENGTH: int = 1000
"""Longest alternative text Instagram accepts."""

INSTAGRAM_CAROUSEL_MIN_ITEMS: int = 2
"""Fewest items in a carousel."""

INSTAGRAM_CAROUSEL_MAX_ITEMS: int = 20
"""Most items in a carousel."""

_ID_PATTERN: re.Pattern[str] = re.compile(r"^\d+$", re.ASCII)


def validate_instagram_id(value: str, *, field: str) -> str:
    """Validate a numeric Instagram identifier before it enters a path.

    Args:
        value (str): Candidate account, container or media id.
        field (str): Name used in the error.

    Returns:
        str: The id without surrounding spaces.

    Raises:
        ValueError: When ``value`` is not made of digits only.
    """
    normalized: str = value.strip()
    if not _ID_PATTERN.fullmatch(normalized):
        raise ValueError(f"invalid Instagram {field} {value!r}: expected only digits")
    return normalized


def validate_public_media_url(value: str) -> str:
    """Refuse a media URL that Instagram's servers could not download.

    Args:
        value (str): Candidate URL.

    Returns:
        str: The URL without surrounding spaces.

    Raises:
        ValueError: When the URL is not ``https``, carries credentials, has no
            host, or its host is ``localhost``, a name without a dot or a
            non-public IP address. A public name that resolves to a private
            address is not detected.
    """
    normalized: str = value.strip()
    parts = urlsplit(normalized)
    host: str = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme != "https" or not host:
        raise ValueError("media URL must be an absolute https:// URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError("media URL must not carry credentials")
    try:
        public: bool = ipaddress.ip_address(host).is_global
    except ValueError:
        public = "." in host and not host.endswith((".localhost", ".local"))
    if not public:
        raise ValueError(
            f"media URL host {host!r} is not public: Instagram downloads the file"
        )
    return normalized


class InstagramMediaTypeEnum(BaseStrEnum):
    """What a media container holds.

    Attributes:
        IMAGE (str): One photo. Not sent: it is what Instagram assumes.
        VIDEO (str): A video inside a carousel.
        REELS (str): A Reel, the format of every video outside a carousel.
        STORIES (str): A photo or video Story.
        CAROUSEL (str): An album of photos and videos.
    """

    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    REELS = "REELS"
    STORIES = "STORIES"
    CAROUSEL = "CAROUSEL"


class InstagramContainerStatusEnum(BaseStrEnum):
    """State of a media container.

    Attributes:
        IN_PROGRESS (str): Instagram is still downloading or processing it.
        FINISHED (str): Ready to publish.
        PUBLISHED (str): Already published.
        ERROR (str): Processing failed.
        EXPIRED (str): Not published within 24 hours.
    """

    IN_PROGRESS = "IN_PROGRESS"
    FINISHED = "FINISHED"
    PUBLISHED = "PUBLISHED"
    ERROR = "ERROR"
    EXPIRED = "EXPIRED"


class InstagramCarouselItemSchema(BaseSchema):
    """One photo or video of a carousel.

    Attributes:
        image_url (str | None): Public JPEG URL.
        video_url (str | None): Public MP4 or MOV URL.
        alt_text (str | None): Description of the photo.
    """

    image_url: str | None = Field(default=None, description="Public JPEG URL.")
    video_url: str | None = Field(default=None, description="Public video URL.")
    alt_text: str | None = Field(
        default=None,
        max_length=INSTAGRAM_ALT_TEXT_MAX_LENGTH,
        description="Description of the photo, for screen readers.",
    )

    @model_validator(mode="after")
    def _check_item(self) -> InstagramCarouselItemSchema:
        """Validate the item as the container it becomes.

        Returns:
            InstagramCarouselItemSchema: The validated instance.
        """
        self.to_container()
        return self

    def to_container(self) -> InstagramContainerCreateSchema:
        """Build the container of this item.

        Returns:
            InstagramContainerCreateSchema: A carousel item container.
        """
        return InstagramContainerCreateSchema(
            media_type=(
                InstagramMediaTypeEnum.IMAGE
                if self.video_url is None
                else InstagramMediaTypeEnum.VIDEO
            ),
            image_url=self.image_url,
            video_url=self.video_url,
            alt_text=self.alt_text,
            is_carousel_item=True,
        )


class InstagramContainerCreateSchema(BaseSchema):
    """Input of ``POST /{ig_user_id}/media``.

    Attributes:
        media_type (InstagramMediaTypeEnum): What the container holds.
        image_url (str | None): Public JPEG URL.
        video_url (str | None): Public MP4 or MOV URL.
        caption (str | None): Text of the post. Not for Stories or carousel
            items.
        alt_text (str | None): Description of a photo. Not for Stories.
        cover_url (str | None): Public JPEG URL of a Reel's cover.
        thumb_offset (int | None): Moment of a video to use as cover, in
            milliseconds.
        share_to_feed (bool | None): Whether a Reel also appears in the feed.
        is_carousel_item (bool): Whether it will be part of a carousel.
        children (list[str]): Container ids of a carousel, in order.
    """

    media_type: InstagramMediaTypeEnum = Field(
        default=InstagramMediaTypeEnum.IMAGE, description="What the container holds."
    )
    image_url: str | None = Field(default=None, description="Public JPEG URL.")
    video_url: str | None = Field(default=None, description="Public video URL.")
    caption: str | None = Field(
        default=None,
        max_length=INSTAGRAM_CAPTION_MAX_LENGTH,
        description="Text of the post.",
    )
    alt_text: str | None = Field(
        default=None,
        max_length=INSTAGRAM_ALT_TEXT_MAX_LENGTH,
        description="Description of a photo, for screen readers.",
    )
    cover_url: str | None = Field(default=None, description="Reel cover JPEG URL.")
    thumb_offset: int | None = Field(
        default=None, ge=0, description="Video moment used as cover, in milliseconds."
    )
    share_to_feed: bool | None = Field(
        default=None, description="Whether a Reel also appears in the feed."
    )
    is_carousel_item: bool = Field(
        default=False, description="Whether it will be part of a carousel."
    )
    children: list[str] = Field(
        default_factory=list, description="Carousel container ids, in order."
    )

    @field_validator("image_url", "video_url", "cover_url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        """Validate a media URL when given.

        Args:
            value (str | None): Candidate URL.

        Returns:
            str | None: The validated URL.
        """
        return None if value is None else validate_public_media_url(value)

    @field_validator("children")
    @classmethod
    def _check_children(cls, value: list[str]) -> list[str]:
        """Validate the id of every child.

        Args:
            value (list[str]): Candidate container ids.

        Returns:
            list[str]: The validated ids.
        """
        return [validate_instagram_id(item, field="container id") for item in value]

    @model_validator(mode="after")
    def _check_combination(self) -> InstagramContainerCreateSchema:
        """Refuse fields that do not belong to the media type.

        Returns:
            InstagramContainerCreateSchema: The validated instance.

        Raises:
            ValueError: When the media is missing or doubled, or a field does
                not apply to ``media_type``.
        """
        kind: str = str(self.media_type)
        carousel: bool = kind == InstagramMediaTypeEnum.CAROUSEL
        given: int = sum(url is not None for url in (self.image_url, self.video_url))
        if given != (0 if carousel else 1):
            raise ValueError(
                "a carousel takes children, not a media URL"
                if carousel
                else "exactly one of image_url and video_url is required"
            )
        if kind == InstagramMediaTypeEnum.IMAGE and self.image_url is None:
            raise ValueError("IMAGE requires image_url")
        if (
            kind in (InstagramMediaTypeEnum.REELS, InstagramMediaTypeEnum.VIDEO)
            and self.video_url is None
        ):
            raise ValueError(f"{kind} requires video_url")
        if kind == InstagramMediaTypeEnum.VIDEO and not self.is_carousel_item:
            raise ValueError("VIDEO is only for carousel items: use REELS")
        if self.is_carousel_item and kind not in (
            InstagramMediaTypeEnum.IMAGE,
            InstagramMediaTypeEnum.VIDEO,
        ):
            raise ValueError(f"{kind} cannot be a carousel item")
        if carousel and not (
            INSTAGRAM_CAROUSEL_MIN_ITEMS
            <= len(self.children)
            <= INSTAGRAM_CAROUSEL_MAX_ITEMS
        ):
            raise ValueError(
                f"a carousel takes {INSTAGRAM_CAROUSEL_MIN_ITEMS} to "
                f"{INSTAGRAM_CAROUSEL_MAX_ITEMS} items"
            )
        if self.children and not carousel:
            raise ValueError("children is only for CAROUSEL")
        if self.caption is not None and (
            self.is_carousel_item or kind == InstagramMediaTypeEnum.STORIES
        ):
            raise ValueError("caption does not apply to Stories or carousel items")
        if self.alt_text is not None and kind != InstagramMediaTypeEnum.IMAGE:
            raise ValueError("alt_text is only for photos")
        reel: bool = kind == InstagramMediaTypeEnum.REELS
        if not reel and (self.cover_url is not None or self.share_to_feed is not None):
            raise ValueError("cover_url and share_to_feed are only for REELS")
        if self.thumb_offset is not None and kind not in (
            InstagramMediaTypeEnum.REELS,
            InstagramMediaTypeEnum.VIDEO,
        ):
            raise ValueError("thumb_offset is only for videos")
        return self

    def to_instagram_payload(self) -> dict[str, JsonValue]:
        """Serialize into the JSON body of ``POST /{ig_user_id}/media``.

        Returns:
            dict[str, JsonValue]: The body, without the fields left out.
        """
        payload: dict[str, JsonValue] = {}
        if self.media_type != InstagramMediaTypeEnum.IMAGE:
            payload["media_type"] = str(self.media_type)
        optional: dict[str, str | int | None] = {
            "image_url": self.image_url,
            "video_url": self.video_url,
            "caption": self.caption,
            "alt_text": self.alt_text,
            "cover_url": self.cover_url,
            "thumb_offset": self.thumb_offset,
            "share_to_feed": self.share_to_feed,
        }
        for name, value in optional.items():
            if value is not None:
                payload[name] = value
        if self.is_carousel_item:
            payload["is_carousel_item"] = True
        if self.children:
            payload["children"] = ",".join(self.children)
        return payload


class InstagramContainerStatusSchema(BaseSchema):
    """Answer of ``GET /{container_id}?fields=status_code,status``.

    Attributes:
        status_code (InstagramContainerStatusEnum): State of the container.
        status (str | None): Meta's text about it. On ``ERROR``, it carries
            the error subcode.
    """

    status_code: InstagramContainerStatusEnum = Field(
        ..., description="State of the container."
    )
    status: str | None = Field(default=None, description="Meta's text about it.")


class InstagramPublishResultSchema(BaseSchema):
    """What was published.

    Attributes:
        media_id (str): Id of the published media.
        container_id (str): Container it came from.
    """

    media_id: str = Field(..., min_length=1, description="Published media id.")
    container_id: str = Field(..., min_length=1, description="Source container id.")


class InstagramPublishingLimitSchema(BaseSchema):
    """Use of the 24-hour publishing limit.

    Attributes:
        quota_usage (int): Posts published through the API in the window.
        quota_total (int | None): Posts allowed in the window.
        quota_duration (int | None): Length of the window in seconds.
    """

    quota_usage: int = Field(..., ge=0, description="Posts published in the window.")
    quota_total: int | None = Field(default=None, description="Posts allowed in it.")
    quota_duration: int | None = Field(default=None, description="Window in seconds.")


class InstagramShortLivedTokenSchema(BaseSchema):
    """One-hour token, answer of the code exchange.

    Attributes:
        access_token (str): The token. Left out of ``repr``.
        user_id (str | None): Id Instagram returns with it. To publish, use
            the ``user_id`` of :class:`InstagramProfileSchema`.
        permissions (list[str]): Scopes the user granted.
    """

    access_token: str = Field(
        ..., min_length=1, repr=False, description="One-hour access token."
    )
    user_id: str | None = Field(default=None, description="Id returned with it.")
    permissions: list[str] = Field(
        default_factory=list, description="Scopes the user granted."
    )

    @field_validator("user_id", mode="before")
    @classmethod
    def _id_as_text(cls, value: object) -> object:
        """Accept the id as a JSON number too.

        Args:
            value (object): Raw id.

        Returns:
            object: Text when it was a number.
        """
        return str(value) if isinstance(value, int) else value

    @field_validator("permissions", mode="before")
    @classmethod
    def _split_permissions(cls, value: object) -> object:
        """Accept the comma-separated form.

        Args:
            value (object): Raw permissions.

        Returns:
            object: A list when it was text or null.
        """
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


class InstagramTokenSchema(BaseSchema):
    """60-day token.

    Attributes:
        access_token (str): The token. Left out of ``repr``.
        expires_in (int): Lifetime in seconds.
        token_type (str): Token type.
    """

    access_token: str = Field(
        ..., min_length=1, repr=False, description="60-day access token."
    )
    expires_in: int = Field(..., ge=0, description="Lifetime in seconds.")
    token_type: str = Field(default="bearer", description="Token type.")


class InstagramProfileSchema(BaseSchema):
    """Professional account behind a token.

    Attributes:
        user_id (str): Account id, the ``ig_user_id`` of every publishing
            method.
        username (str | None): Handle without ``@``.
    """

    user_id: str = Field(..., min_length=1, description="Professional account id.")
    username: str | None = Field(default=None, description="Handle without @.")

    @field_validator("user_id", mode="before")
    @classmethod
    def _id_as_text(cls, value: object) -> object:
        """Accept the id as a JSON number too.

        Args:
            value (object): Raw id.

        Returns:
            object: Text when it was a number.
        """
        return str(value) if isinstance(value, int) else value


InstagramCarouselItemSchema.model_rebuild()

__all__: list[str] = [
    "INSTAGRAM_ALT_TEXT_MAX_LENGTH",
    "INSTAGRAM_CAPTION_MAX_LENGTH",
    "INSTAGRAM_CAROUSEL_MAX_ITEMS",
    "INSTAGRAM_CAROUSEL_MIN_ITEMS",
    "InstagramCarouselItemSchema",
    "InstagramContainerCreateSchema",
    "InstagramContainerStatusEnum",
    "InstagramContainerStatusSchema",
    "InstagramMediaTypeEnum",
    "InstagramProfileSchema",
    "InstagramPublishResultSchema",
    "InstagramPublishingLimitSchema",
    "InstagramShortLivedTokenSchema",
    "InstagramTokenSchema",
    "validate_instagram_id",
    "validate_public_media_url",
]
