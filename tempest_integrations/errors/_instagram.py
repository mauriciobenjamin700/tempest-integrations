"""Errors raised by the Instagram publishing integration."""

from __future__ import annotations

from typing import Any, Self

from tempest_common.errors import make_error

from tempest_integrations.errors._upstream import UpstreamError


class InstagramApiError(UpstreamError):
    """Raised when Instagram's API or OAuth endpoint refuses a call.

    The text Meta writes is not copied: some of its messages quote the access
    token. ``details`` keeps the numbers that identify the problem in Meta's
    documentation and support.

    Attributes:
        error_code (int | None): Meta's ``error.code``.
        error_subcode (int | None): Meta's ``error.error_subcode``.
        fbtrace_id (str | None): Identifier Meta's support asks for.
        retry_after (float | None): Seconds until the limit ends, when Meta
            informs it.
        container_id (str | None): The media container involved, when there is
            one. After a failed publication, its status tells whether the
            post went out.
    """

    message: str = "Instagram refused the request"
    code: str = "INSTAGRAM_API_ERROR"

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
            details (dict[str, Any] | None): ``status``, ``reason`` and any
                of the attributes of this class.
        """
        super().__init__(message, code=code, details=details)
        self.error_code: int | None = self.details.get("error_code")
        self.error_subcode: int | None = self.details.get("error_subcode")
        self.fbtrace_id: str | None = self.details.get("fbtrace_id")
        self.retry_after: float | None = self.details.get("retry_after")
        self.container_id: str | None = self.details.get("container_id")

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = None,
        reason: str | None = None,
        error_code: int | None = None,
        error_subcode: int | None = None,
        fbtrace_id: str | None = None,
        retry_after: float | None = None,
        container_id: str | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): Instagram's HTTP status, or ``None``
                when no response arrived.
            reason (str | None): Machine-readable classification.
            error_code (int | None): Meta's ``error.code``.
            error_subcode (int | None): Meta's ``error.error_subcode``.
            fbtrace_id (str | None): Meta's trace identifier.
            retry_after (float | None): Seconds until the limit ends.
            container_id (str | None): The media container involved.
            message (str | None): Human-readable override.

        Returns:
            Self: The error, or its registered subclass.
        """
        optional: dict[str, Any] = {
            "error_code": error_code,
            "error_subcode": error_subcode,
            "fbtrace_id": fbtrace_id,
            "retry_after": retry_after,
            "container_id": container_id,
        }
        details: dict[str, Any] = {"status": upstream_status, "reason": reason}
        details.update(
            {name: value for name, value in optional.items() if value is not None}
        )
        return make_error(cls, message, details=details)


class InstagramUnauthorizedError(InstagramApiError):
    """Raised when the access token is invalid, revoked or expired.

    Keeps ``status_code = 502`` rather than ``401`` so an expired Instagram
    token is not mistaken by the end user's client for their own session
    expiring.
    """

    message: str = "Instagram rejected or expired the access token"
    code: str = "INSTAGRAM_UNAUTHORIZED"


class InstagramForbiddenError(InstagramApiError):
    """Raised when the token lacks a permission or the account is restricted."""

    message: str = "Instagram denied the request due to missing permissions"
    code: str = "INSTAGRAM_FORBIDDEN"


class InstagramRateLimitError(InstagramApiError):
    """Raised on a call limit or on the 24-hour publishing limit (``503``).

    ``details["reason"]`` is ``"publishing_limit"`` for the second one.
    """

    status_code: int = 503
    message: str = "Instagram's limit was reached"
    code: str = "INSTAGRAM_RATE_LIMITED"


class InstagramMediaProcessingError(InstagramApiError):
    """Raised when Instagram cannot fetch or process the media.

    ``details["reason"]`` tells a refused file from a slow one: with
    ``"processing_timeout"`` the container may still finish, and waiting on
    ``container_id`` again resumes it.
    """

    message: str = "Instagram could not process the media"
    code: str = "INSTAGRAM_MEDIA_PROCESSING_ERROR"


__all__: list[str] = [
    "InstagramApiError",
    "InstagramForbiddenError",
    "InstagramMediaProcessingError",
    "InstagramRateLimitError",
    "InstagramUnauthorizedError",
]
