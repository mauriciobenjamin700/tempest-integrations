"""Framework-free errors the provider clients raise.

Every class descends from :class:`tempest_common.errors.TempestError`, so it
carries ``message``, ``code``, ``status_code`` and ``details`` without
inheriting from a web framework's exception. The codes, messages, statuses
and ``details`` keys are the ones ``tempest-fastapi-sdk`` 1.9.0 answers for
the ``*Exception`` class of the same failure.

A raise site calls :meth:`build`, which goes through
:func:`tempest_common.errors.make_error`. That is the translation point: a
web layer registers its own subclass with
:func:`tempest_common.errors.register_error_class` and receives that class
instead, while ``except GooglePlacesError`` keeps catching it.
"""

from __future__ import annotations

from typing import Any, Self

from tempest_common.errors import ConflictError, TempestError, make_error
from tempest_common.storage.errors import (
    IntegrationDisabledError as IntegrationDisabledError,
)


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


class PixRefundExceedsBalanceError(ConflictError):
    """Raised when a refund asks for more than the charge has left (``409``).

    "Left" is the charge's amount minus what
    :meth:`~tempest_integrations.payment.PixRefundProvider.get_refunded_cents`
    counts, so a refund still in flight already reduces it. A full refund
    (``amount_cents=None``) of a charge with nothing left raises this too:
    there is nothing to give back, and answering with an empty refund would
    look like one happened.

    Attributes:
        charge_id (str): The charge the refund was addressed to.
        requested_cents (int | None): What was asked for; ``None`` for a
            full refund.
        refundable_cents (int): What the charge had left.
    """

    message: str = "The refund exceeds what is left of the charge"
    code: str = "PIX_REFUND_EXCEEDS_BALANCE"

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
            details (dict[str, Any] | None): ``charge_id``,
                ``requested_cents`` and ``refundable_cents``.
        """
        super().__init__(message, code=code, details=details)
        self.charge_id: str = str(self.details.get("charge_id", ""))
        self.requested_cents: int | None = self.details.get("requested_cents")
        self.refundable_cents: int = self.details.get("refundable_cents", 0)

    @classmethod
    def build(
        cls,
        charge_id: str,
        *,
        requested_cents: int | None,
        refundable_cents: int,
    ) -> Self:
        """Build the error to raise.

        Args:
            charge_id (str): The charge the refund was addressed to.
            requested_cents (int | None): What was asked for; ``None`` for a
                full refund.
            refundable_cents (int): What the charge had left.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={
                "charge_id": charge_id,
                "requested_cents": requested_cents,
                "refundable_cents": refundable_cents,
            },
        )


class PixRefundReferenceConflictError(ConflictError):
    """Raised when a refund reference is reused for a different refund (``409``).

    The reference is the refund's idempotency key: the same reference with
    the same amount answers the refund that already exists, and the same
    reference with another amount is a second, different refund wearing
    the first one's key. Giving it back silently would let the caller
    believe the new amount went out.

    Attributes:
        charge_id (str): The charge the refund was addressed to.
        refund_reference (str): The reused reference.
    """

    message: str = "The refund reference was already used for another amount"
    code: str = "PIX_REFUND_REFERENCE_CONFLICT"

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
            details (dict[str, Any] | None): ``charge_id`` and
                ``refund_reference``.
        """
        super().__init__(message, code=code, details=details)
        self.charge_id: str = str(self.details.get("charge_id", ""))
        self.refund_reference: str = str(self.details.get("refund_reference", ""))

    @classmethod
    def build(cls, charge_id: str, *, refund_reference: str) -> Self:
        """Build the error to raise.

        Args:
            charge_id (str): The charge the refund was addressed to.
            refund_reference (str): The reused reference.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={"charge_id": charge_id, "refund_reference": refund_reference},
        )


class PixCreateError(TempestError):
    """Base of what a failed Pix create proves (``502``).

    Raise a subclass, never this one. What
    :class:`~tempest_integrations.payment.PixProviderRouter` does next
    depends on which: only :class:`PixCreateRejectedError` and
    :class:`PixCreateUnavailableError` let it try another provider.

    Attributes:
        provider (str): The provider that was asked.
        reference (str): :attr:`PixChargeRequest.reference` of the charge.
        upstream_status (int | None): The HTTP status it answered; ``None``
            when there was no answer.
        failures (tuple[PixCreateError, ...]): Filled by the router: the
            failure of every provider tried, in order, this one included.
            The original exception of each is its ``__cause__``.
    """

    status_code: int = 502
    message: str = "The Pix charge could not be created"
    code: str = "PIX_CREATE_FAILED"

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
            details (dict[str, Any] | None): ``provider``, ``reference`` and
                ``upstream_status``.
        """
        super().__init__(message, code=code, details=details)
        self.provider: str = str(self.details.get("provider", ""))
        self.reference: str = str(self.details.get("reference", ""))
        self.upstream_status: int | None = self.details.get("upstream_status")
        self.failures: tuple[PixCreateError, ...] = ()

    @classmethod
    def build(
        cls,
        provider: str,
        reference: str,
        *,
        upstream_status: int | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider that was asked.
            reference (str): The charge's reference.
            upstream_status (int | None): The HTTP status it answered.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={
                "provider": provider,
                "reference": reference,
                "upstream_status": upstream_status,
            },
        )


class PixCreateInvalidError(PixCreateError):
    """The provider refused the data of the charge (``422``).

    Another provider would get the same data, so no other is tried. For
    Mercado Pago it also covers a reference already used with other data: a
    charge for that reference then exists.
    """

    status_code: int = 422
    message: str = "The provider refused the data of the Pix charge"
    code: str = "PIX_CREATE_INVALID"


class PixCreateRejectedError(PixCreateError):
    """The provider refused the create, and no charge exists there (``502``).

    A wrong credential or an account not allowed to charge, for example.
    """

    message: str = "The provider refused to create the Pix charge"
    code: str = "PIX_CREATE_REJECTED"


class PixCreateUnavailableError(PixCreateError):
    """The request never reached the provider, so no charge exists (``503``)."""

    status_code: int = 503
    message: str = "The Pix provider could not be reached"
    code: str = "PIX_CREATE_UNAVAILABLE"


class PixCreateUncertainError(PixCreateError):
    """The charge may exist at :attr:`provider`, and nobody confirmed it (``502``).

    Repeat the create at that same provider, with the same request: the
    reference makes it answer the charge that exists.
    """

    message: str = "The Pix charge may have been created; the answer was lost"
    code: str = "PIX_CREATE_UNCERTAIN"


class PixCreateExhaustedError(PixCreateError):
    """Every provider failed, and none of them created the charge (``503``).

    :attr:`provider` is the last one tried, ``details["providers"]`` lists
    all, and ``__cause__`` is an ``ExceptionGroup`` with :attr:`failures`.
    """

    status_code: int = 503
    message: str = "No Pix provider could create the charge"
    code: str = "PIX_CREATE_EXHAUSTED"

    @classmethod
    def from_failures(cls, failures: tuple[PixCreateError, ...]) -> Self:
        """Build the error from the failure of each provider.

        Args:
            failures (tuple[PixCreateError, ...]): At least one, in the order
                the providers were tried.

        Returns:
            Self: The error, or its registered subclass.
        """
        last = failures[-1]
        error = make_error(
            cls,
            details={
                "provider": last.provider,
                "reference": last.reference,
                "upstream_status": last.upstream_status,
                "providers": [failure.provider for failure in failures],
            },
        )
        error.failures = failures
        return error


class PayoutRejectedError(TempestError):
    """Raised when the payout provider definitively refused the transfer (``502``).

    Definitive means the money did not leave: the provider answered with a
    refusal, so the caller can return the debit it had made.
    """

    status_code: int = 502
    message: str = "Payout rejected by the provider"
    code: str = "WALLET_PAYOUT_REJECTED"

    @classmethod
    def build(
        cls,
        message: str | None = None,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            message (str | None): Override the class-level message.
            code (str | None): Override the class-level ``code``.
            details (dict[str, Any] | None): Context for the caller.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(cls, message, code=code, details=details)


class UpstreamError(TempestError):
    """Base of the errors that quote a provider's refusal (``502``).

    ``details["status"]`` holds the provider's HTTP status, ``None`` when no
    answer arrived, and ``details["reason"]`` its machine-readable reason.

    Attributes:
        upstream_status (int | None): The provider's HTTP status, or ``None``.
        reason (str | None): The provider's machine-readable reason.
    """

    status_code: int = 502
    message: str = "The third-party service refused the request"
    code: str = "UPSTREAM_ERROR"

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
            details (dict[str, Any] | None): ``status`` and ``reason``.
        """
        super().__init__(message, code=code, details=details)
        self.upstream_status: int | None = self.details.get("status")
        self.reason: str | None = self.details.get("reason")


class GoogleDriveError(UpstreamError):
    """Raised when Google Drive, or Google's token endpoint, refuses a call.

    :mod:`tempest_integrations.storage.google_drive` raises it for every
    non-success answer it does not retry, and once its retries for
    ``429``/``5xx`` are spent. ``details["reason"]`` is the first
    ``error.errors[].reason`` of a Drive error body, or the OAuth ``error``
    of the token endpoint, such as ``invalid_grant``.

    Neither the access token, the signed assertion nor the private key
    appears in the message.
    """

    message: str = "Google Drive refused the request"
    code: str = "GOOGLE_DRIVE_ERROR"

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None,
        reason: str | None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): Google's HTTP status, or ``None``
                when the request never got an answer.
            reason (str | None): Google's reason string, when the body had
                one.
            message (str | None): Override the message. Already redacted
                by the caller when it quotes an upstream body.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls, message, details={"status": upstream_status, "reason": reason}
        )


class GoogleDriveAuthRevokedError(GoogleDriveError):
    """Raised when Google's token endpoint rejects a refresh token (``invalid_grant``).

    A user OAuth refresh token stops working when the user revokes access,
    changes their password under certain conditions, leaves the token unused,
    or, for an OAuth consent screen still in *Testing* mode, seven days
    after issuance. Retrying the same refresh token can never succeed, so
    the caller must ask the account owner to reconnect Google Drive.
    """

    message: str = (
        "Google Drive authorization was revoked or expired; reconnect Google Drive"
    )
    code: str = "GOOGLE_DRIVE_AUTH_REVOKED"

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = 400,
        reason: str | None = "invalid_grant",
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): Google's HTTP status, normally
                ``400``.
            reason (str | None): Google's OAuth error string, normally
                ``"invalid_grant"``.
            message (str | None): Override the message. Already redacted
                by the caller when it quotes an upstream body.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            message
            or (
                "Google Drive authorization was revoked or expired "
                f"({reason or 'invalid_grant'}). Reconnect Google Drive "
                "to grant a new refresh token."
            ),
            details={"status": upstream_status, "reason": reason},
        )


class ApifyRequestError(TempestError):
    """Raised when an Apify actor request fails or returns invalid data (``502``).

    :class:`~tempest_integrations.scraping.apify.ApifyClient` raises this for
    every non-2xx answer, network or timeout failure, circuit breaker
    rejection, and malformed JSON payload instead of swallowing the failure
    into an empty list. The API token is never placed in URLs or messages.

    Attributes:
        upstream_status (int | None): Apify's HTTP status code, or ``None``
            when the request failed before an HTTP response arrived.
        actor_id (str | None): The normalized actor identifier that was called.
        upstream_detail (str | None): Short detail extracted from the upstream
            response or transport error, also in ``details["detail"]``.
    """

    status_code: int = 502
    message: str = "Apify refused the request"
    code: str = "APIFY_REQUEST_FAILED"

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
            details (dict[str, Any] | None): ``status``, ``actor_id`` and
                ``detail``.
        """
        super().__init__(message, code=code, details=details)
        self.upstream_status: int | None = self.details.get("status")
        self.actor_id: str | None = self.details.get("actor_id")
        self.upstream_detail: str | None = self.details.get("detail")

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = None,
        actor_id: str | None = None,
        detail: str | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): Apify's HTTP status code, or ``None``
                when no response was received.
            actor_id (str | None): Normalized actor identifier invoked.
            detail (str | None): Short error detail from the response or
                transport failure.
            message (str | None): Optional message override.

        Returns:
            Self: The error, or its registered subclass.
        """
        details: dict[str, Any] = {"status": upstream_status}
        if actor_id is not None:
            details["actor_id"] = actor_id
        if detail is not None:
            details["detail"] = detail
        return make_error(cls, message, details=details)


class LinkedInApiError(UpstreamError):
    """Raised when LinkedIn's API or OAuth endpoint refuses a call.

    :mod:`tempest_integrations.social.linkedin` raises this hierarchy for
    every non-2xx or transport failure. When LinkedIn returns a numeric
    ``serviceErrorCode`` or a ``Retry-After`` header, they are attached as
    ``details["service_error_code"]`` and ``details["retry_after"]``. Access
    tokens and client secrets never appear in the message or ``details``.

    Attributes:
        service_error_code (int | None): LinkedIn's ``serviceErrorCode``,
            when present in the JSON error payload.
        retry_after (float | None): Seconds from the ``Retry-After``
            header when numeric, or ``None``.
    """

    message: str = "LinkedIn refused the request"
    code: str = "LINKEDIN_API_ERROR"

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
            details (dict[str, Any] | None): ``status``, ``reason``,
                ``service_error_code`` and ``retry_after``.
        """
        super().__init__(message, code=code, details=details)
        self.service_error_code: int | None = self.details.get("service_error_code")
        self.retry_after: float | None = self.details.get("retry_after")

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None,
        reason: str | None = None,
        service_error_code: int | None = None,
        retry_after: float | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): LinkedIn's HTTP status, or
                ``None`` for a transport failure.
            reason (str | None): Machine-readable classification or
                upstream error code.
            service_error_code (int | None): LinkedIn's numeric
                ``serviceErrorCode``, when present.
            retry_after (float | None): Numeric ``Retry-After`` value in
                seconds, when present.
            message (str | None): Optional human-readable override.

        Returns:
            Self: The error, or its registered subclass.
        """
        details: dict[str, Any] = {"status": upstream_status, "reason": reason}
        if service_error_code is not None:
            details["service_error_code"] = service_error_code
        if retry_after is not None:
            details["retry_after"] = retry_after
        return make_error(cls, message, details=details)


class LinkedInUnauthorizedError(LinkedInApiError):
    """Raised when LinkedIn answers ``401`` (invalid or expired token).

    Keeps ``status_code = 502`` rather than ``401`` so a downstream LinkedIn
    token expiration is not mistaken by the end user's client for their own
    session expiring.
    """

    message: str = "LinkedIn rejected or expired the access token"
    code: str = "LINKEDIN_UNAUTHORIZED"

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = 401,
        reason: str | None = "unauthorized",
        service_error_code: int | None = None,
        retry_after: float | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): LinkedIn's HTTP status, ``401``.
            reason (str | None): Upstream error code or ``"unauthorized"``.
            service_error_code (int | None): LinkedIn's numeric
                ``serviceErrorCode``, when present.
            retry_after (float | None): Numeric ``Retry-After`` seconds,
                when supplied by LinkedIn.
            message (str | None): Optional human-readable override.

        Returns:
            Self: The error, or its registered subclass.
        """
        return super().build(
            upstream_status=upstream_status,
            reason=reason or "unauthorized",
            service_error_code=service_error_code,
            retry_after=retry_after,
            message=message,
        )


class LinkedInForbiddenError(LinkedInApiError):
    """Raised when LinkedIn answers ``403`` (missing scope or permission).

    Typical causes are publishing on behalf of an organization without
    ``w_organization_social`` approved, or posting to an author URN the
    token owner cannot administer.
    """

    message: str = "LinkedIn denied the request due to missing permissions or scopes"
    code: str = "LINKEDIN_FORBIDDEN"

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = 403,
        reason: str | None = "forbidden",
        service_error_code: int | None = None,
        retry_after: float | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): LinkedIn's HTTP status, ``403``.
            reason (str | None): Upstream error code or ``"forbidden"``.
            service_error_code (int | None): LinkedIn's numeric
                ``serviceErrorCode``, when present.
            retry_after (float | None): Numeric ``Retry-After`` seconds,
                when supplied by LinkedIn.
            message (str | None): Optional human-readable override.

        Returns:
            Self: The error, or its registered subclass.
        """
        return super().build(
            upstream_status=upstream_status,
            reason=reason or "forbidden",
            service_error_code=service_error_code,
            retry_after=retry_after,
            message=message,
        )


class LinkedInRateLimitError(LinkedInApiError):
    """Raised when LinkedIn answers ``429`` (rate limit exceeded).

    ``status_code`` is ``503`` to signal a transient upstream throttle; a
    numeric ``Retry-After`` header is preserved in :attr:`retry_after`.
    """

    status_code: int = 503
    message: str = "LinkedIn rate limit reached; try again later"
    code: str = "LINKEDIN_RATE_LIMITED"

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = 429,
        reason: str | None = "rate_limited",
        service_error_code: int | None = None,
        retry_after: float | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): LinkedIn's HTTP status, ``429``.
            reason (str | None): Upstream error code or ``"rate_limited"``.
            service_error_code (int | None): LinkedIn's numeric
                ``serviceErrorCode``, when present.
            retry_after (float | None): Numeric ``Retry-After`` seconds,
                when supplied by LinkedIn.
            message (str | None): Optional human-readable override.

        Returns:
            Self: The error, or its registered subclass.
        """
        return super().build(
            upstream_status=upstream_status,
            reason=reason or "rate_limited",
            service_error_code=service_error_code,
            retry_after=retry_after,
            message=message,
        )


class GooglePlacesError(UpstreamError):
    """Raised when the Google Places API (New) v1 refuses a request or fails.

    :class:`~tempest_integrations.places.google_places.GooglePlacesClient`
    raises this for non-2xx responses (except ``404`` on detail/website
    lookups, which returns ``None``), transport or timeout failures, circuit
    breaker rejections, and malformed JSON payloads. API keys are never
    included in messages or details, and upstream error text is redacted
    before being surfaced.
    """

    message: str = "Google Places refused the request"
    code: str = "GOOGLE_PLACES_ERROR"

    @classmethod
    def build(
        cls,
        *,
        upstream_status: int | None = None,
        reason: str | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            upstream_status (int | None): Google Places HTTP status code, or
                ``None`` when no response arrived.
            reason (str | None): Machine-readable error status or reason, when
                available.
            message (str | None): Optional message override, already redacted
                when quoting upstream text.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls, message, details={"status": upstream_status, "reason": reason}
        )


class GmapsScraperJobError(TempestError):
    """Raised when a ``gosom/google-maps-scraper`` job fails or times out (``502``).

    :meth:`~tempest_integrations.places.gmaps_scraper.GmapsScraperClient.scrape`
    raises this error when the sidecar reports ``status="failed"``, returns an
    incomplete job response, or does not finish within ``wait_seconds``.

    Attributes:
        job_id (str | None): Sidecar job identifier, when known.
        status (str | None): Last job status observed (for example
            ``"failed"`` or ``"pending"`` on timeout).
        reason (str | None): Short failure detail from the sidecar, or
            ``"timeout"`` when polling exceeded the deadline.
    """

    status_code: int = 502
    message: str = "The Google Maps scraper job failed"
    code: str = "GMAPS_SCRAPER_JOB_ERROR"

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
            details (dict[str, Any] | None): ``job_id``, ``status`` and
                ``reason``.
        """
        super().__init__(message, code=code, details=details)
        self.job_id: str | None = self.details.get("job_id")
        self.status: str | None = self.details.get("status")
        self.reason: str | None = self.details.get("reason")

    @classmethod
    def build(
        cls,
        *,
        job_id: str | None = None,
        status: str | None = None,
        reason: str | None = None,
        message: str | None = None,
    ) -> Self:
        """Build the error to raise.

        Args:
            job_id (str | None): Sidecar job identifier, when known.
            status (str | None): Last status reported by the sidecar.
            reason (str | None): Failure reason or ``"timeout"``.
            message (str | None): Override the class-level message.

        Returns:
            Self: The error, or its registered subclass.
        """
        details: dict[str, Any] = {"job_id": job_id, "status": status}
        if reason is not None:
            details["reason"] = reason
        return make_error(cls, message, details=details)


__all__: list[str] = [
    "ApifyRequestError",
    "GmapsScraperJobError",
    "GoogleDriveAuthRevokedError",
    "GoogleDriveError",
    "GooglePlacesError",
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
]
