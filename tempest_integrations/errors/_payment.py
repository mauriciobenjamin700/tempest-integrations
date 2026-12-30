"""Errors of the Pix charge, refund and payout clients."""

from __future__ import annotations

from typing import Any, Self

from tempest_common.errors import ConflictError, TempestError, make_error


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
