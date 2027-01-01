"""Async client for Instagram's content publishing endpoints."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import ValidationError
from tempest_common.http import HTTPClient

from tempest_integrations.social.instagram._transport import (
    call_instagram,
    invalid_response_error,
    unwrap_first,
)
from tempest_integrations.social.instagram.publisher import InstagramPublisher
from tempest_integrations.social.instagram.schemas import (
    InstagramContainerCreateSchema,
    InstagramContainerStatusSchema,
    InstagramPublishingLimitSchema,
    InstagramPublishResultSchema,
    validate_instagram_id,
)


def _read_text(
    body: Mapping[str, object], key: str, *, container_id: str | None = None
) -> str:
    """Read a required text field of an answer.

    Args:
        body (Mapping[str, object]): Decoded answer.
        key (str): Field name.
        container_id (str | None): Media container to name in the error.

    Returns:
        str: The value.

    Raises:
        InstagramApiError: When the field is missing or empty.
    """
    value: object = body.get(key)
    if not isinstance(value, str) or not value:
        raise invalid_response_error(container_id=container_id)
    return value


class InstagramClient(InstagramPublisher):
    """Publish to an Instagram professional account.

    Wraps the client of
    :func:`~tempest_integrations.social.instagram.instagram_http_client`.

    Example:
        >>> http = instagram_http_client("access-token")
        >>> async with InstagramClient(http) as client:
        ...     post = await client.publish_image_post(
        ...         "17841400000000000",
        ...         "https://cdn.example.com/photo.jpg",
        ...         caption="New release",
        ...     )
        ...     await client.get_media_permalink(post.media_id)
    """

    def __init__(self, http: HTTPClient, *, enabled: bool = True) -> None:
        """Initialize the client.

        Args:
            http (HTTPClient): Client from :func:`instagram_http_client`. One
                built by hand keeps its own retry policy, and that policy
                applies to :meth:`publish_container` too.
            enabled (bool): Kill-switch. When ``False``, every operation raises
                :class:`~tempest_integrations.errors.IntegrationDisabledError`.
        """
        self._http: HTTPClient = http
        self._enabled: bool = enabled

    async def __aenter__(self) -> InstagramClient:
        """Enter async context and return ``self``.

        Returns:
            InstagramClient: This client instance.
        """
        return self

    async def __aexit__(self, *_: object) -> None:
        """Close the wrapped HTTP client on context exit."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the wrapped :class:`HTTPClient`. Safe to call twice."""
        await self._http.aclose()

    def _ensure_enabled(self) -> None:
        """Refuse calls when the kill-switch is off.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
        """
        if not self._enabled:
            from tempest_integrations.errors import integration_disabled

            raise integration_disabled("instagram")

    async def create_media_container(
        self, ig_user_id: str, container: InstagramContainerCreateSchema
    ) -> str:
        """Create a container via ``POST /{ig_user_id}/media``.

        Args:
            ig_user_id (str): Professional account id.
            container (InstagramContainerCreateSchema): What it holds.

        Returns:
            str: The container id, valid for 24 hours.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``ig_user_id`` is malformed.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        account: str = validate_instagram_id(ig_user_id, field="ig_user_id")
        body = await call_instagram(
            self._http,
            "POST",
            f"/{account}/media",
            json=container.to_instagram_payload(),
        )
        return _read_text(body, "id")

    async def get_container_status(
        self, container_id: str
    ) -> InstagramContainerStatusSchema:
        """Read a container via ``GET /{container_id}?fields=status_code,status``.

        Args:
            container_id (str): The container.

        Returns:
            InstagramContainerStatusSchema: Its state.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``container_id`` is malformed.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        container: str = validate_instagram_id(container_id, field="container id")
        body = await call_instagram(
            self._http,
            "GET",
            f"/{container}",
            params={"fields": "status_code,status"},
            container_id=container,
        )
        try:
            return InstagramContainerStatusSchema.model_validate(body)
        except ValidationError:
            raise invalid_response_error(container_id=container) from None

    async def publish_container(
        self, ig_user_id: str, creation_id: str
    ) -> InstagramPublishResultSchema:
        """Publish a container via ``POST /{ig_user_id}/media_publish``.

        An error with reason ``"network_error"`` or a ``5xx`` status leaves the
        outcome unknown. Before repeating, read
        ``get_container_status(exc.container_id)``: ``PUBLISHED`` means it is
        online.

        Args:
            ig_user_id (str): Professional account id.
            creation_id (str): The container.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When an id is malformed.
            InstagramRateLimitError: When the 24-hour limit was reached.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        account: str = validate_instagram_id(ig_user_id, field="ig_user_id")
        container: str = validate_instagram_id(creation_id, field="container id")
        body = await call_instagram(
            self._http,
            "POST",
            f"/{account}/media_publish",
            json={"creation_id": container},
            container_id=container,
        )
        return InstagramPublishResultSchema(
            media_id=_read_text(body, "id", container_id=container),
            container_id=container,
        )

    async def get_media_permalink(self, media_id: str) -> str:
        """Read the URL of a media via ``GET /{media_id}?fields=permalink``.

        Args:
            media_id (str): The published media.

        Returns:
            str: Its URL on Instagram.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``media_id`` is malformed.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        media: str = validate_instagram_id(media_id, field="media id")
        body = await call_instagram(
            self._http, "GET", f"/{media}", params={"fields": "permalink"}
        )
        return _read_text(body, "permalink")

    async def get_publishing_limit(
        self, ig_user_id: str
    ) -> InstagramPublishingLimitSchema:
        """Read the limit via ``GET /{ig_user_id}/content_publishing_limit``.

        Args:
            ig_user_id (str): Professional account id.

        Returns:
            InstagramPublishingLimitSchema: Use and total.

        Raises:
            IntegrationDisabledError: When ``enabled`` is ``False``.
            ValueError: When ``ig_user_id`` is malformed.
            InstagramApiError: When Instagram refuses or cannot be reached.
        """
        self._ensure_enabled()
        account: str = validate_instagram_id(ig_user_id, field="ig_user_id")
        body = unwrap_first(
            await call_instagram(
                self._http,
                "GET",
                f"/{account}/content_publishing_limit",
                params={"fields": "quota_usage,config"},
            )
        )
        config: object = body.get("config")
        limits: Mapping[str, object] = config if isinstance(config, Mapping) else {}
        try:
            return InstagramPublishingLimitSchema.model_validate(
                {
                    "quota_usage": body.get("quota_usage"),
                    "quota_total": limits.get("quota_total"),
                    "quota_duration": limits.get("quota_duration"),
                }
            )
        except ValidationError:
            raise invalid_response_error() from None


__all__: list[str] = ["InstagramClient"]
