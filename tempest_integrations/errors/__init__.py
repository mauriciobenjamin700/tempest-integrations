"""Framework-free errors the provider clients raise.

Every class descends from :class:`tempest_common.errors.TempestError`, so it
carries ``message``, ``code``, ``status_code`` and ``details`` without
inheriting from a web framework's exception. Except for the WhatsApp family,
which has no counterpart in ``tempest-fastapi-sdk``, the codes, messages,
statuses and ``details`` keys are the ones ``tempest-fastapi-sdk`` 1.9.0
answers for the ``*Exception`` class of the same failure.

A raise site calls :meth:`build`, which goes through
:func:`tempest_common.errors.make_error`. That is the translation point: a
web layer registers its own subclass with
:func:`tempest_common.errors.register_error_class` and receives that class
instead, while ``except GooglePlacesError`` keeps catching it.
"""

from __future__ import annotations

from tempest_common.storage.errors import (
    IntegrationDisabledError as IntegrationDisabledError,
)

from tempest_integrations.errors._common import (
    integration_disabled as integration_disabled,
)
from tempest_integrations.errors._instagram import (
    InstagramApiError as InstagramApiError,
)
from tempest_integrations.errors._instagram import (
    InstagramForbiddenError as InstagramForbiddenError,
)
from tempest_integrations.errors._instagram import (
    InstagramMediaProcessingError as InstagramMediaProcessingError,
)
from tempest_integrations.errors._instagram import (
    InstagramRateLimitError as InstagramRateLimitError,
)
from tempest_integrations.errors._instagram import (
    InstagramUnauthorizedError as InstagramUnauthorizedError,
)
from tempest_integrations.errors._payment import (
    PayoutRejectedError as PayoutRejectedError,
)
from tempest_integrations.errors._payment import (
    PixCreateError as PixCreateError,
)
from tempest_integrations.errors._payment import (
    PixCreateExhaustedError as PixCreateExhaustedError,
)
from tempest_integrations.errors._payment import (
    PixCreateInvalidError as PixCreateInvalidError,
)
from tempest_integrations.errors._payment import (
    PixCreateRejectedError as PixCreateRejectedError,
)
from tempest_integrations.errors._payment import (
    PixCreateUnavailableError as PixCreateUnavailableError,
)
from tempest_integrations.errors._payment import (
    PixCreateUncertainError as PixCreateUncertainError,
)
from tempest_integrations.errors._payment import (
    PixRefundExceedsBalanceError as PixRefundExceedsBalanceError,
)
from tempest_integrations.errors._payment import (
    PixRefundReferenceConflictError as PixRefundReferenceConflictError,
)
from tempest_integrations.errors._upstream import (
    ApifyRequestError as ApifyRequestError,
)
from tempest_integrations.errors._upstream import (
    GmapsScraperJobError as GmapsScraperJobError,
)
from tempest_integrations.errors._upstream import (
    GoogleDriveAuthRevokedError as GoogleDriveAuthRevokedError,
)
from tempest_integrations.errors._upstream import (
    GoogleDriveError as GoogleDriveError,
)
from tempest_integrations.errors._upstream import (
    GooglePlacesError as GooglePlacesError,
)
from tempest_integrations.errors._upstream import (
    LinkedInApiError as LinkedInApiError,
)
from tempest_integrations.errors._upstream import (
    LinkedInForbiddenError as LinkedInForbiddenError,
)
from tempest_integrations.errors._upstream import (
    LinkedInRateLimitError as LinkedInRateLimitError,
)
from tempest_integrations.errors._upstream import (
    LinkedInUnauthorizedError as LinkedInUnauthorizedError,
)
from tempest_integrations.errors._upstream import (
    UpstreamError as UpstreamError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppError as WhatsAppError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppInvalidRecipientError as WhatsAppInvalidRecipientError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppMediaUnavailableError as WhatsAppMediaUnavailableError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppOutsideWindowError as WhatsAppOutsideWindowError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppRequestError as WhatsAppRequestError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppSendError as WhatsAppSendError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppUnsupportedError as WhatsAppUnsupportedError,
)
from tempest_integrations.errors._whatsapp import (
    WhatsAppWebhookSignatureError as WhatsAppWebhookSignatureError,
)

__all__: list[str] = [
    "ApifyRequestError",
    "GmapsScraperJobError",
    "GoogleDriveAuthRevokedError",
    "GoogleDriveError",
    "GooglePlacesError",
    "InstagramApiError",
    "InstagramForbiddenError",
    "InstagramMediaProcessingError",
    "InstagramRateLimitError",
    "InstagramUnauthorizedError",
    "IntegrationDisabledError",
    "LinkedInApiError",
    "LinkedInForbiddenError",
    "LinkedInRateLimitError",
    "LinkedInUnauthorizedError",
    "PayoutRejectedError",
    "PixCreateError",
    "PixCreateExhaustedError",
    "PixCreateInvalidError",
    "PixCreateRejectedError",
    "PixCreateUnavailableError",
    "PixCreateUncertainError",
    "PixRefundExceedsBalanceError",
    "PixRefundReferenceConflictError",
    "UpstreamError",
    "WhatsAppError",
    "WhatsAppInvalidRecipientError",
    "WhatsAppMediaUnavailableError",
    "WhatsAppOutsideWindowError",
    "WhatsAppRequestError",
    "WhatsAppSendError",
    "WhatsAppUnsupportedError",
    "WhatsAppWebhookSignatureError",
    "integration_disabled",
]
