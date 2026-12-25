"""LinkedIn OAuth 2.0 and versioned Posts / Images API integration.

Import everything needed for LinkedIn publishing from this package:

.. code-block:: python

    from tempest_integrations.social.linkedin import (
        LINKEDIN_ORGANIZATION_SCOPES,
        LINKEDIN_PERSONAL_SCOPES,
        LinkedInClient,
        LinkedInOAuthClient,
        linkedin_http_client,
    )
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from tempest_integrations.social.linkedin.client import (
    LinkedInClient as LinkedInClient,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_API_VERSION as LINKEDIN_API_VERSION,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_AUTH_URL as LINKEDIN_AUTH_URL,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_BASE_URL as LINKEDIN_BASE_URL,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_ORGANIZATION_SCOPES as LINKEDIN_ORGANIZATION_SCOPES,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_PERSONAL_SCOPES as LINKEDIN_PERSONAL_SCOPES,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_RESTLI_ID_HEADER as LINKEDIN_RESTLI_ID_HEADER,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_RESTLI_PROTOCOL_HEADER as LINKEDIN_RESTLI_PROTOCOL_HEADER,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_RESTLI_PROTOCOL_VERSION as LINKEDIN_RESTLI_PROTOCOL_VERSION,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_TOKEN_URL as LINKEDIN_TOKEN_URL,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_USERINFO_PATH as LINKEDIN_USERINFO_PATH,
)
from tempest_integrations.social.linkedin.environment import (
    LINKEDIN_VERSION_HEADER as LINKEDIN_VERSION_HEADER,
)
from tempest_integrations.social.linkedin.environment import (
    linkedin_http_client as linkedin_http_client,
)
from tempest_integrations.social.linkedin.environment import (
    validate_linkedin_api_version as validate_linkedin_api_version,
)
from tempest_integrations.social.linkedin.oauth import (
    LinkedInOAuthClient as LinkedInOAuthClient,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInArticleContentSchema as LinkedInArticleContentSchema,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInFeedDistributionEnum as LinkedInFeedDistributionEnum,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInLifecycleStateEnum as LinkedInLifecycleStateEnum,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInMediaUploadSchema as LinkedInMediaUploadSchema,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInPostCreateSchema as LinkedInPostCreateSchema,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInPostResultSchema as LinkedInPostResultSchema,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInTokenSchema as LinkedInTokenSchema,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInUserInfoSchema as LinkedInUserInfoSchema,
)
from tempest_integrations.social.linkedin.schemas import (
    LinkedInVisibilityEnum as LinkedInVisibilityEnum,
)

if TYPE_CHECKING:
    from tempest_integrations.errors import (
        LinkedInApiError as LinkedInApiError,
    )
    from tempest_integrations.errors import (
        LinkedInForbiddenError as LinkedInForbiddenError,
    )
    from tempest_integrations.errors import (
        LinkedInRateLimitError as LinkedInRateLimitError,
    )
    from tempest_integrations.errors import (
        LinkedInUnauthorizedError as LinkedInUnauthorizedError,
    )

_LAZY_EXCEPTION_NAMES: frozenset[str] = frozenset(
    {
        "LinkedInApiError",
        "LinkedInForbiddenError",
        "LinkedInRateLimitError",
        "LinkedInUnauthorizedError",
    }
)

if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        """Resolve LinkedIn exception classes on first use."""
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
    "LINKEDIN_API_VERSION",
    "LINKEDIN_AUTH_URL",
    "LINKEDIN_BASE_URL",
    "LINKEDIN_ORGANIZATION_SCOPES",
    "LINKEDIN_PERSONAL_SCOPES",
    "LINKEDIN_RESTLI_ID_HEADER",
    "LINKEDIN_RESTLI_PROTOCOL_HEADER",
    "LINKEDIN_RESTLI_PROTOCOL_VERSION",
    "LINKEDIN_TOKEN_URL",
    "LINKEDIN_USERINFO_PATH",
    "LINKEDIN_VERSION_HEADER",
    "LinkedInApiError",
    "LinkedInArticleContentSchema",
    "LinkedInClient",
    "LinkedInFeedDistributionEnum",
    "LinkedInForbiddenError",
    "LinkedInLifecycleStateEnum",
    "LinkedInMediaUploadSchema",
    "LinkedInOAuthClient",
    "LinkedInPostCreateSchema",
    "LinkedInPostResultSchema",
    "LinkedInRateLimitError",
    "LinkedInTokenSchema",
    "LinkedInUnauthorizedError",
    "LinkedInUserInfoSchema",
    "LinkedInVisibilityEnum",
    "linkedin_http_client",
    "validate_linkedin_api_version",
]
