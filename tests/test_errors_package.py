"""``tempest_integrations.errors`` became a package without losing a name."""

from __future__ import annotations

import pytest

from tempest_integrations import errors

PUBLIC_0_4_0: tuple[str, ...] = (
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
    "integration_disabled",
)


def test_errors_is_a_package() -> None:
    """The module is split into one file per domain."""
    assert hasattr(errors, "__path__")


@pytest.mark.parametrize("name", PUBLIC_0_4_0)
def test_every_0_4_0_name_is_still_exported(name: str) -> None:
    """``from tempest_integrations.errors import X`` keeps working."""
    assert hasattr(errors, name)
    assert name in errors.__all__
