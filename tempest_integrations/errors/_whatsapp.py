"""Errors of the provider-agnostic WhatsApp clients.

``status_code`` is what the consumer's web layer answers; the provider's own
HTTP status stays apart, in ``upstream_status``.
"""

from __future__ import annotations

from typing import Any, Self

from tempest_common.errors import TempestError, make_error


class WhatsAppError(TempestError):
    """Base of the WhatsApp errors (``502``).

    Attributes:
        provider (str): The provider behind the client, such as ``"zap"``.
        account (str): The account, instance or phone number id that was used.
    """

    status_code: int = 502
    message: str = "The WhatsApp operation failed"
    code: str = "WHATSAPP_ERROR"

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
            details (dict[str, Any] | None): ``provider`` and ``account``.
        """
        super().__init__(message, code=code, details=details)
        self.provider: str = str(self.details.get("provider", ""))
        self.account: str = str(self.details.get("account", ""))


class WhatsAppSendError(WhatsAppError):
    """Raised when the provider refused or failed a send (``502``).

    Attributes:
        upstream_status (int | None): The provider's HTTP status; ``None``
            when there was no answer.
        provider_code (str): The provider's own error code, or ``""``.
        reason (str): Short failure detail, or ``""``.
    """

    message: str = "The WhatsApp message could not be sent"
    code: str = "WHATSAPP_SEND_FAILED"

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
            details (dict[str, Any] | None): ``provider``, ``account``,
                ``upstream_status``, ``provider_code`` and ``reason``.
        """
        super().__init__(message, code=code, details=details)
        self.upstream_status: int | None = self.details.get("upstream_status")
        self.provider_code: str = str(self.details.get("provider_code", ""))
        self.reason: str = str(self.details.get("reason", ""))

    @classmethod
    def build(
        cls,
        *,
        provider: str,
        account: str,
        upstream_status: int | None,
        provider_code: str = "",
        reason: str = "",
    ) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider that was asked.
            account (str): The account that was used.
            upstream_status (int | None): The HTTP status it answered;
                ``None`` for a transport failure.
            provider_code (str): The provider's own error code.
            reason (str): Short failure detail.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={
                "provider": provider,
                "account": account,
                "upstream_status": upstream_status,
                "provider_code": provider_code,
                "reason": reason,
            },
        )


class WhatsAppOutsideWindowError(WhatsAppSendError):
    """Raised when the 24h customer service window is closed (``502``).

    The WhatsApp Cloud API only accepts a free-form message within 24 hours
    of the recipient's last one. Retrying the same send cannot succeed.
    """

    message: str = "The 24-hour WhatsApp messaging window is closed"
    code: str = "WHATSAPP_OUTSIDE_WINDOW"


class WhatsAppRequestError(WhatsAppError):
    """Raised when a status or media read failed (``502``).

    Covers a refused credential, a ``5xx`` answer, a network failure and an
    open circuit breaker.

    Attributes:
        upstream_status (int | None): The provider's HTTP status; ``None``
            when there was no answer.
        reason (str): Short failure detail, or ``""``.
    """

    message: str = "The WhatsApp provider request failed"
    code: str = "WHATSAPP_REQUEST_FAILED"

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
            details (dict[str, Any] | None): ``provider``, ``account``,
                ``upstream_status`` and ``reason``.
        """
        super().__init__(message, code=code, details=details)
        self.upstream_status: int | None = self.details.get("upstream_status")
        self.reason: str = str(self.details.get("reason", ""))

    @classmethod
    def build(
        cls,
        *,
        provider: str,
        account: str,
        upstream_status: int | None,
        reason: str = "",
    ) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider that was asked.
            account (str): The account that was used.
            upstream_status (int | None): The HTTP status it answered;
                ``None`` for a transport failure.
            reason (str): Short failure detail.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={
                "provider": provider,
                "account": account,
                "upstream_status": upstream_status,
                "reason": reason,
            },
        )


class WhatsAppUnsupportedError(WhatsAppError):
    """Raised when the provider lacks the capability asked for (``501``).

    Attributes:
        capability (str): The missing capability.
    """

    status_code: int = 501
    message: str = "The WhatsApp provider does not support this operation"
    code: str = "WHATSAPP_UNSUPPORTED"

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
            details (dict[str, Any] | None): ``provider``, ``account`` and
                ``capability``.
        """
        super().__init__(message, code=code, details=details)
        self.capability: str = str(self.details.get("capability", ""))

    @classmethod
    def build(cls, *, provider: str, account: str, capability: str) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider that was asked.
            account (str): The account that was used.
            capability (str): The missing capability.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={
                "provider": provider,
                "account": account,
                "capability": capability,
            },
        )


class WhatsAppInvalidRecipientError(WhatsAppError):
    """Raised when the recipient is not a phone number (``400``).

    Attributes:
        to (str): The recipient as the caller gave it.
    """

    status_code: int = 400
    message: str = "The WhatsApp recipient is not a phone number"
    code: str = "WHATSAPP_INVALID_RECIPIENT"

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
            details (dict[str, Any] | None): ``provider``, ``account`` and
                ``to``.
        """
        super().__init__(message, code=code, details=details)
        self.to: str = str(self.details.get("to", ""))

    @classmethod
    def build(cls, *, provider: str, account: str, to: str) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider that would have been asked.
            account (str): The account that would have been used.
            to (str): The recipient as the caller gave it.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls, details={"provider": provider, "account": account, "to": to}
        )


class WhatsAppWebhookSignatureError(WhatsAppError):
    """Raised when a webhook is not proven to come from the provider (``401``).

    Covers a missing or wrong token, signature or verify token. Neither the
    secret nor the received header value is put in the message or
    ``details``.
    """

    status_code: int = 401
    message: str = "The WhatsApp webhook signature is missing or invalid"
    code: str = "WHATSAPP_WEBHOOK_SIGNATURE"

    @classmethod
    def build(cls, *, provider: str, account: str) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider the webhook claims to come from.
            account (str): The account the webhook was checked for.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(cls, details={"provider": provider, "account": account})


class WhatsAppMediaUnavailableError(WhatsAppError):
    """Raised when a message's media cannot be had (``404``).

    Either the message carries no media, or the provider no longer has it.

    Attributes:
        message_id (str): The message whose media was asked for.
    """

    status_code: int = 404
    message: str = "The media of the WhatsApp message is not available"
    code: str = "WHATSAPP_MEDIA_UNAVAILABLE"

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
            details (dict[str, Any] | None): ``provider``, ``account`` and
                ``message_id``.
        """
        super().__init__(message, code=code, details=details)
        self.message_id: str = str(self.details.get("message_id", ""))

    @classmethod
    def build(cls, *, provider: str, account: str, message_id: str) -> Self:
        """Build the error to raise.

        Args:
            provider (str): The provider that was asked.
            account (str): The account that was used.
            message_id (str): The message whose media was asked for.

        Returns:
            Self: The error, or its registered subclass.
        """
        return make_error(
            cls,
            details={
                "provider": provider,
                "account": account,
                "message_id": message_id,
            },
        )
