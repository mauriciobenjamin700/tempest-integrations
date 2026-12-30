"""Errors any client raises, whatever its domain."""

from __future__ import annotations

from tempest_common.errors import make_error
from tempest_common.storage.errors import IntegrationDisabledError


def integration_disabled(integration: str) -> IntegrationDisabledError:
    """Build the error a client answers with when it was switched off.

    Args:
        integration (str): Name of the integration, such as ``"linkedin"``.

    Returns:
        IntegrationDisabledError: The error (or its registered subclass),
        naming the integration in the message and in
        ``details["integration"]``.
    """
    return make_error(
        IntegrationDisabledError,
        f"The {integration} integration is disabled in this environment",
        details={"integration": integration},
    )
