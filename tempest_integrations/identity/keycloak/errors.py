"""Errors of the Keycloak admin client.

Same contract as :mod:`tempest_integrations.errors`: every class descends
from :class:`tempest_common.errors.TempestError` and is built through
:func:`tempest_common.errors.make_error`, so a web layer can register its own
subclass.

``upstream_status`` always holds the status Keycloak answered. ``status_code``
is what a web layer should answer:

* :class:`KeycloakRefusedError`: Keycloak refused the operation; the same
  status it answered.
* :class:`KeycloakAuthError`: Keycloak refused the credential; ``502``.
* :class:`KeycloakUnavailableError`: no answer, or ``502`` to ``504``;
  ``503``.
* :class:`KeycloakAttributesIgnoredError`: the realm dropped attributes;
  ``502``.
* :class:`KeycloakError`: anything else; ``502``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Self

from tempest_common.errors import make_error

from tempest_integrations.errors import UpstreamError


class KeycloakError(UpstreamError):
    """Base of what the Keycloak admin client raises (``502``).

    Neither a password, the client secret nor a token appears in the message,
    in ``details`` or in the exceptions chained to it.

    Attributes:
        maybe_applied (bool): ``True`` when a write was sent and its outcome
            is unknown, or when it was applied and what came after it failed.
            Read the state before repeating the call. Also in
            ``details["maybe_applied"]``.
    """

    message: str = "Keycloak failed to process the request"
    code: str = "KEYCLOAK_ERROR"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error and read its attributes from ``details``.

        Args:
            message (str | None): Override the class-level message.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): ``status``, ``reason`` and
                ``maybe_applied``.
        """
        super().__init__(message, code=code, details=details)
        self.maybe_applied: bool = bool(self.details.get("maybe_applied", False))

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = None,
        reason: str | None = None,
        message: str | None = None,
        maybe_applied: bool = False,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): Keycloak's HTTP status, or ``None``
                when no answer arrived.
            reason (str | None): Machine-readable reason.
            message (str | None): Override the message.
            maybe_applied (bool): Whether a write may have been applied.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            message,
            details={
                "status": upstream_status,
                "reason": reason,
                "maybe_applied": maybe_applied,
            },
        )


class KeycloakUnavailableError(KeycloakError):
    """Keycloak did not answer, or a proxy answered for it (``503``).

    A read got here after its retries. A write is sent again only when the
    connection was never opened, so ``maybe_applied`` tells the two apart.
    """

    status_code: int = 503
    message: str = "Keycloak is unavailable"
    code: str = "KEYCLOAK_UNAVAILABLE"


class KeycloakAuthError(KeycloakError):
    """Keycloak refused the service account itself (``502``).

    Raised when the token endpoint refuses the client, and when the Admin
    REST API answers ``401`` to a token that was just renewed. Since Keycloak
    26.8.2 that second case is also what a client without the
    ``kc-admin-api`` client scope gets.

    ``status_code`` is ``502`` and not ``401``, so the end user's client does
    not take it for its own session expiring; ``upstream_status`` keeps the
    original.
    """

    message: str = "Keycloak refused the service account"
    code: str = "KEYCLOAK_AUTH_ERROR"


class KeycloakRefusedError(KeycloakError):
    """Keycloak refused the operation; ``status_code`` is the status it gave.

    ``message`` is Keycloak's own. A ``403`` means the service account lacks a
    ``realm-management`` role.
    """

    status_code: int = 400
    message: str = "Keycloak refused the request"
    code: str = "KEYCLOAK_REQUEST_REFUSED"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error with the status Keycloak answered.

        Args:
            message (str | None): Override the class-level message.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): As in :class:`KeycloakError`;
                ``status`` becomes ``status_code``.
        """
        super().__init__(message, code=code, details=details)
        if self.upstream_status is not None:
            self.status_code = self.upstream_status


class KeycloakNotFoundError(KeycloakRefusedError):
    """The user, or a role to grant, does not exist (``404``).

    For a role it also covers one the service account may not grant: Keycloak
    leaves both out of the same listing.
    """

    status_code: int = 404
    message: str = "Not found in Keycloak"
    code: str = "KEYCLOAK_NOT_FOUND"


class KeycloakConflictError(KeycloakRefusedError):
    """The username or the e-mail is already taken (``409``)."""

    status_code: int = 409
    message: str = "The account already exists in Keycloak"
    code: str = "KEYCLOAK_CONFLICT"


class KeycloakAttributesIgnoredError(KeycloakError):
    """Keycloak accepted the write and did not store some attributes (``502``).

    Keycloak answers success and drops an attribute the realm's user profile
    does not declare, or that its *unmanaged attributes* policy keeps
    read-only. Declare the attribute in *Realm settings, User profile*, or set
    that policy to *Only administrators can write*.

    Attributes:
        attributes (tuple[str, ...]): The names that were not stored.
    """

    message: str = "Keycloak did not store every attribute"
    code: str = "KEYCLOAK_ATTRIBUTES_IGNORED"

    def __init__(
        self,
        message: str | None = None,
        /,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error and read its attributes from ``details``.

        Args:
            message (str | None): Override the class-level message.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): As in :class:`KeycloakError`,
                plus ``attributes``.
        """
        super().__init__(message, code=code, details=details)
        self.attributes: tuple[str, ...] = tuple(self.details.get("attributes", ()))

    @classmethod
    def for_attributes(cls, names: Sequence[str], *, maybe_applied: bool) -> Self:
        """Build the error from the names that were not stored.

        Args:
            names (Sequence[str]): The attribute names.
            maybe_applied (bool): Whether the rest of the write stands.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            "Keycloak did not store these attributes, which the realm's user "
            f"profile does not let this client write: {', '.join(names)}",
            details={
                "status": None,
                "reason": "attributes_ignored",
                "maybe_applied": maybe_applied,
                "attributes": list(names),
            },
        )


__all__: list[str] = [
    "KeycloakAttributesIgnoredError",
    "KeycloakAuthError",
    "KeycloakConflictError",
    "KeycloakError",
    "KeycloakNotFoundError",
    "KeycloakRefusedError",
    "KeycloakUnavailableError",
]
