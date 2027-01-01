"""Instagram OAuth and content publishing (photos, Reels, carousels, Stories).

Import everything needed for Instagram publishing from this package:

.. code-block:: python

    from tempest_integrations.social.instagram import (
        InstagramClient,
        InstagramOAuthClient,
        instagram_http_client,
    )
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from tempest_integrations.social.instagram.client import (
    InstagramClient as InstagramClient,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_AUTH_URL as INSTAGRAM_AUTH_URL,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_BASE_URL as INSTAGRAM_BASE_URL,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_FACEBOOK_BASE_URL as INSTAGRAM_FACEBOOK_BASE_URL,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_GRAPH_VERSION as INSTAGRAM_GRAPH_VERSION,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_LONG_LIVED_TOKEN_PATH as INSTAGRAM_LONG_LIVED_TOKEN_PATH,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_PUBLISHING_SCOPES as INSTAGRAM_PUBLISHING_SCOPES,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_REFRESH_TOKEN_PATH as INSTAGRAM_REFRESH_TOKEN_PATH,
)
from tempest_integrations.social.instagram.environment import (
    INSTAGRAM_TOKEN_URL as INSTAGRAM_TOKEN_URL,
)
from tempest_integrations.social.instagram.environment import (
    instagram_http_client as instagram_http_client,
)
from tempest_integrations.social.instagram.environment import (
    validate_instagram_graph_version as validate_instagram_graph_version,
)
from tempest_integrations.social.instagram.oauth import (
    InstagramOAuthClient as InstagramOAuthClient,
)
from tempest_integrations.social.instagram.publisher import (
    INSTAGRAM_MAX_POLL_INTERVAL as INSTAGRAM_MAX_POLL_INTERVAL,
)
from tempest_integrations.social.instagram.publisher import (
    INSTAGRAM_POLL_INTERVAL as INSTAGRAM_POLL_INTERVAL,
)
from tempest_integrations.social.instagram.publisher import (
    INSTAGRAM_PROCESSING_TIMEOUT as INSTAGRAM_PROCESSING_TIMEOUT,
)
from tempest_integrations.social.instagram.publisher import (
    InstagramPublisher as InstagramPublisher,
)
from tempest_integrations.social.instagram.schemas import (
    INSTAGRAM_ALT_TEXT_MAX_LENGTH as INSTAGRAM_ALT_TEXT_MAX_LENGTH,
)
from tempest_integrations.social.instagram.schemas import (
    INSTAGRAM_CAPTION_MAX_LENGTH as INSTAGRAM_CAPTION_MAX_LENGTH,
)
from tempest_integrations.social.instagram.schemas import (
    INSTAGRAM_CAROUSEL_MAX_ITEMS as INSTAGRAM_CAROUSEL_MAX_ITEMS,
)
from tempest_integrations.social.instagram.schemas import (
    INSTAGRAM_CAROUSEL_MIN_ITEMS as INSTAGRAM_CAROUSEL_MIN_ITEMS,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramCarouselItemSchema as InstagramCarouselItemSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramContainerCreateSchema as InstagramContainerCreateSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramContainerStatusEnum as InstagramContainerStatusEnum,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramContainerStatusSchema as InstagramContainerStatusSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramMediaTypeEnum as InstagramMediaTypeEnum,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramProfileSchema as InstagramProfileSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramPublishingLimitSchema as InstagramPublishingLimitSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramPublishResultSchema as InstagramPublishResultSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramShortLivedTokenSchema as InstagramShortLivedTokenSchema,
)
from tempest_integrations.social.instagram.schemas import (
    InstagramTokenSchema as InstagramTokenSchema,
)
from tempest_integrations.social.instagram.schemas import (
    validate_instagram_id as validate_instagram_id,
)
from tempest_integrations.social.instagram.schemas import (
    validate_public_media_url as validate_public_media_url,
)

if TYPE_CHECKING:
    from tempest_integrations.errors import (
        InstagramApiError as InstagramApiError,
    )
    from tempest_integrations.errors import (
        InstagramForbiddenError as InstagramForbiddenError,
    )
    from tempest_integrations.errors import (
        InstagramMediaProcessingError as InstagramMediaProcessingError,
    )
    from tempest_integrations.errors import (
        InstagramRateLimitError as InstagramRateLimitError,
    )
    from tempest_integrations.errors import (
        InstagramUnauthorizedError as InstagramUnauthorizedError,
    )

_LAZY_EXCEPTION_NAMES: frozenset[str] = frozenset(
    {
        "InstagramApiError",
        "InstagramForbiddenError",
        "InstagramMediaProcessingError",
        "InstagramRateLimitError",
        "InstagramUnauthorizedError",
    }
)

if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        """Resolve Instagram exception classes on first use."""
        if name in _LAZY_EXCEPTION_NAMES:
            from importlib import import_module

            value = getattr(import_module("tempest_integrations.errors"), name)
            globals()[name] = value
            return value
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """List exported names, lazy exception classes included."""
    return sorted({*globals(), *__all__})


__all__: list[str] = [
    "INSTAGRAM_ALT_TEXT_MAX_LENGTH",
    "INSTAGRAM_AUTH_URL",
    "INSTAGRAM_BASE_URL",
    "INSTAGRAM_CAPTION_MAX_LENGTH",
    "INSTAGRAM_CAROUSEL_MAX_ITEMS",
    "INSTAGRAM_CAROUSEL_MIN_ITEMS",
    "INSTAGRAM_FACEBOOK_BASE_URL",
    "INSTAGRAM_GRAPH_VERSION",
    "INSTAGRAM_LONG_LIVED_TOKEN_PATH",
    "INSTAGRAM_MAX_POLL_INTERVAL",
    "INSTAGRAM_POLL_INTERVAL",
    "INSTAGRAM_PROCESSING_TIMEOUT",
    "INSTAGRAM_PUBLISHING_SCOPES",
    "INSTAGRAM_REFRESH_TOKEN_PATH",
    "INSTAGRAM_TOKEN_URL",
    "InstagramApiError",
    "InstagramCarouselItemSchema",
    "InstagramClient",
    "InstagramContainerCreateSchema",
    "InstagramContainerStatusEnum",
    "InstagramContainerStatusSchema",
    "InstagramForbiddenError",
    "InstagramMediaProcessingError",
    "InstagramMediaTypeEnum",
    "InstagramOAuthClient",
    "InstagramProfileSchema",
    "InstagramPublishResultSchema",
    "InstagramPublisher",
    "InstagramPublishingLimitSchema",
    "InstagramRateLimitError",
    "InstagramShortLivedTokenSchema",
    "InstagramTokenSchema",
    "InstagramUnauthorizedError",
    "instagram_http_client",
    "validate_instagram_graph_version",
    "validate_instagram_id",
    "validate_public_media_url",
]
