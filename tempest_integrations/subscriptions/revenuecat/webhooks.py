"""Authenticate a RevenueCat webhook and read its body.

RevenueCat offers two ways for your server to know a delivery is theirs,
both described on https://www.revenuecat.com/docs/integrations/webhooks:

* **An ``Authorization`` header value** you type in the dashboard. RevenueCat
  "will send this header in every request", and your server "should verify
  the validity of the authorization header for every notification". It is a
  shared secret, not a signature: it proves who sent the request, not that
  the body is intact. :func:`verify_authorization` checks it.
* **HMAC signing**, opt-in per integration: an
  ``X-RevenueCat-Webhook-Signature: t=<unix_timestamp>,v1=<hmac_sha256_hex>``
  header, the HMAC computed over ``"<timestamp>.<raw_json_body>"``. ``t`` is
  recomputed on every attempt, retries included, so the documentation's
  5-minute tolerance "only needs to cover clock skew and the latency of that
  POST". :func:`verify_signature` checks it.

With both configured in the dashboard, check both. Each function answers
``False`` when the secret it receives is empty, so an unset environment
variable refuses every delivery instead of accepting all of them. The
comparison is constant time.

The same page says RevenueCat retries a non-``200`` answer "up to 5 times"
(after 5, 10, 20, 40 and 80 minutes), disconnects after 60 seconds, and
recommends deferring processing until after the response. It also says the
same event can arrive more than once and to "keep track of the event ``id``".

None of the RevenueCat behaviour above was measured against a live account:
it is what the documentation states, at the URL cited.
"""

from __future__ import annotations

import json
import time

from pydantic import ValidationError
from tempest_common.errors import InvalidInputError, make_error
from tempest_common.security import WebhookSignatureVerifier, constant_time_equal

from tempest_integrations.subscriptions.revenuecat.schemas import RevenueCatWebhook

REVENUECAT_AUTHORIZATION_HEADER: str = "Authorization"
"""Header carrying the value configured in the RevenueCat dashboard."""

REVENUECAT_SIGNATURE_HEADER: str = "X-RevenueCat-Webhook-Signature"
"""Header carrying ``t=<timestamp>,v1=<hex>`` when HMAC signing is on."""

DEFAULT_SIGNATURE_TOLERANCE_SECONDS: int = 300
"""Accepted distance between ``t`` and now: the documentation's 5 minutes."""


def verify_authorization(header: str | None, secret: str) -> bool:
    """Check the ``Authorization`` header against the configured value.

    Accepts the value with or without a ``Bearer `` prefix, on either side:
    the dashboard field is free text, and services store both spellings.

    Args:
        header (str | None): The received header value; ``None`` when the
            request carried none, which is a refusal.
        secret (str): The value configured in the dashboard.

    Returns:
        bool: ``True`` only when ``secret`` is non-empty and the header
        matches it, compared in constant time.
    """
    expected = _without_bearer(secret)
    if header is None or not expected:
        return False
    return constant_time_equal(_without_bearer(header), expected)


def _without_bearer(value: str) -> str:
    """Strip whitespace and one leading ``Bearer `` (any case).

    Applied to both sides, so a secret stored with or without the prefix
    matches a header sent with or without it.

    Args:
        value (str): A header value or a configured secret.

    Returns:
        str: The bare credential.
    """
    parts = value.split(maxsplit=1)
    if parts and parts[0].lower() == "bearer":
        return parts[1].strip() if len(parts) == 2 else ""
    return value.strip()


def parse_signature_header(
    header: str | None,
) -> tuple[int | None, tuple[str, ...]]:
    """Split ``X-RevenueCat-Webhook-Signature`` into timestamp and signatures.

    Args:
        header (str | None): The raw header value; ``None`` when the request
            carried none.

    Returns:
        tuple[int | None, tuple[str, ...]]: ``t`` as an integer (``None``
        when absent or not a number) and every ``v1`` value.
    """
    timestamp: int | None = None
    signatures: list[str] = []
    for part in (header or "").split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            try:
                timestamp = int(value)
            except ValueError:
                timestamp = None
        elif key == "v1" and value:
            signatures.append(value)
    return timestamp, tuple(signatures)


def sign_payload(body: bytes, secret: str, *, timestamp: int) -> str:
    """Build the signature header RevenueCat would send for ``body``.

    For tests: a suite that signs by hand re-derives the
    ``"<timestamp>.<body>"`` detail, and a test that signs the wrong thing
    passes against a verifier that checks the wrong thing.

    Args:
        body (bytes): The raw body.
        secret (str): The integration's signing secret.
        timestamp (int): Epoch seconds.

    Returns:
        str: A ``t=...,v1=...`` header value.
    """
    verifier = WebhookSignatureVerifier(secret, algorithm="sha256")
    return f"t={timestamp},v1={verifier.expected(f'{timestamp}.'.encode() + body)}"


def verify_signature(
    body: bytes,
    header: str | None,
    secret: str,
    *,
    tolerance_seconds: int = DEFAULT_SIGNATURE_TOLERANCE_SECONDS,
    now: float | None = None,
) -> bool:
    """Check an HMAC-signed RevenueCat delivery.

    Args:
        body (bytes): The raw body, exactly as received. Re-serialized JSON
            changes the bytes and fails, as the documentation warns.
        header (str | None): The ``X-RevenueCat-Webhook-Signature`` value;
            ``None`` when the request carried none, which is a refusal.
        secret (str): The integration's signing secret.
        tolerance_seconds (int): Maximum ``abs(now - t)``. ``0`` disables the
            window, and with it the replay protection.
        now (float | None): Current epoch seconds; injectable for tests.

    Returns:
        bool: ``True`` when ``secret`` is non-empty, ``t`` is inside the
        window and a ``v1`` matches in constant time.

    The window is compared as bounds around ``t`` rather than as a
    difference: an integer of 309 digits does not fit in a float, so
    subtracting it raises where a refusal is due.
    """
    if not secret.strip():
        return False
    timestamp, signatures = parse_signature_header(header)
    if timestamp is None or not signatures:
        return False
    if tolerance_seconds > 0:
        current = time.time() if now is None else now
        if not (
            current - tolerance_seconds <= timestamp <= current + tolerance_seconds
        ):
            return False
    verifier = WebhookSignatureVerifier(secret, algorithm="sha256")
    expected = verifier.expected(f"{timestamp}.".encode() + body)
    return any(constant_time_equal(expected, candidate) for candidate in signatures)


def parse_webhook(body: bytes) -> RevenueCatWebhook:
    """Decode an authenticated body into :class:`RevenueCatWebhook`.

    Call it after the check, never instead of it: this function trusts the
    bytes it is given.

    Args:
        body (bytes): The raw body.

    Returns:
        RevenueCatWebhook: The parsed body.

    Raises:
        InvalidInputError: (category ``422``) When the body is not JSON, is
            nested deeper than ``json`` reads, or has no ``event.id`` /
            ``event.type``. Without an id there is nothing to deduplicate on,
            and RevenueCat retries the delivery.
    """
    try:
        return RevenueCatWebhook.model_validate(json.loads(body))
    except (ValueError, RecursionError, ValidationError) as exc:
        raise make_error(
            InvalidInputError, "RevenueCat webhook body is not a valid event"
        ) from exc


__all__: list[str] = [
    "DEFAULT_SIGNATURE_TOLERANCE_SECONDS",
    "REVENUECAT_AUTHORIZATION_HEADER",
    "REVENUECAT_SIGNATURE_HEADER",
    "parse_signature_header",
    "parse_webhook",
    "sign_payload",
    "verify_authorization",
    "verify_signature",
]
