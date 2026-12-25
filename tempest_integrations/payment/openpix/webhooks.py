"""Verify an OpenPix webhook and read its typed event.

Every service that receives an OpenPix webhook needs the same three facts:
which header carries the signature, which public key verifies it, and what the
``event`` string means. This module supplies all three.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from tempest_common.security import RSAWebhookSignatureVerifier

from tempest_integrations.payment.openpix._webhook_event import (
    OpenPixWebhookEvent as OpenPixWebhookEvent,
)
from tempest_integrations.payment.openpix.events import OpenPixEventEnum

OPENPIX_WEBHOOK_SIGNATURE_HEADER: str = "x-webhook-signature"
"""Header carrying the base64 RSA signature over the raw request body."""

_MISSING_EXTRA_MESSAGE: str = (
    "Verifying an OpenPix webhook requires cryptography. "
    "Install with `pip install tempest-integrations[openpix]`."
)
"""Message of the ``ImportError`` raised without ``cryptography``."""

OPENPIX_WEBHOOK_PUBLIC_KEY: str = """\
-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQC/+NtIkjzevvqD+I3MMv3bLXDt
pvxBjY4BsRrSdca3rtAwMcRYYvxSnd7jagVLpctMiOxQO8ieUCKLSWHpsMAjO/zZ
WMKbqoG8MNpi/u3fp6zz0mcHCOSqYsPUUG19buW8bis5ZZ2IZgBObWSpTvJ0cnj6
HKBAA82Jln+lGwS1MwIDAQAB
-----END PUBLIC KEY-----
"""
"""OpenPix's published webhook public key, PEM-decoded.

The provider publishes it base64-encoded on the webhook-signature page; it
is stored decoded here so the PEM is readable and reviewable in the diff.
It is global to OpenPix, not per-account.

!!! warning "This key is RSA-1024"
    Verified on import into ``cryptography``: 1024 bits, exponent 65537.
    That is below the 2048-bit floor NIST has recommended since 2013, and
    it caps how much the signature can prove. **Treat a valid signature as
    evidence the delivery came from OpenPix, not as authorization to move
    money.** Before acting on a charge-completed event, re-read the charge
    from the API — the signature is a filter on inbound noise, the API read
    is the fact. Nothing here can raise the key's strength; the mitigation
    is not trusting it beyond what it is.
"""


class OpenPixSignatureVerifier(RSAWebhookSignatureVerifier):
    """The RSA verifier :func:`webhook_verifier` hands out.

    It takes a header the request may not have carried, and names this
    package's extra when it cannot run.
    """

    def verify(self, body: bytes, signature: str | None) -> bool:
        """Verify a base64 RSA signature over ``body``.

        Args:
            body (bytes): The raw request body, exactly as received.
            signature (str | None): The base64-encoded signature header
                value; ``None`` when the request carried none, which is a
                refusal.

        Returns:
            bool: ``True`` when the signature verifies against the key.

        Raises:
            ImportError: If ``cryptography`` is not installed.
        """
        try:
            return super().verify(body, signature or "")
        except ImportError as exc:
            raise ImportError(_MISSING_EXTRA_MESSAGE) from exc


def webhook_verifier(
    *,
    public_key_pem: str | bytes = OPENPIX_WEBHOOK_PUBLIC_KEY,
    header_name: str = OPENPIX_WEBHOOK_SIGNATURE_HEADER,
) -> OpenPixSignatureVerifier:
    """Build a verifier configured for OpenPix.

    Args:
        public_key_pem (str | bytes): PEM-encoded public key. Overridable
            so a caller can pin a rotated key without waiting for a
            release — the provider can change it at any time and a hard
            constant would strand every consumer.
        header_name (str): Header carrying the signature.

    Returns:
        OpenPixSignatureVerifier: A verifier over ``sha256`` — the
        algorithm OpenPix documents (``sha256WithRSAEncryption``). Its first
        ``verify`` needs the ``[openpix]`` extra.

    This supplies constants rather than forwarding arguments: the key and
    the header name are the whole point, and they are what every consumer
    would otherwise copy out of a docs page by hand.
    """
    return OpenPixSignatureVerifier(
        public_key_pem,
        algorithm="sha256",
        header_name=header_name,
    )


def parse_event(body: bytes) -> OpenPixWebhookEvent:
    """Decode the body of a delivery whose signature already verified.

    Args:
        body (bytes): The raw request body, byte-for-byte as received.

    Returns:
        OpenPixWebhookEvent: The decoded event.

    Verify first, with ``webhook_verifier().verify(body, signature)``: this
    function trusts the bytes it is given. Two behaviours are deliberate. An
    **unrecognized event name** does not fail: OpenPix adds events, and the
    name is kept as ``event_name`` with ``event`` left ``None``. A body that
    is **not JSON**, or is nested deeper than ``json`` reads, is also not an
    error: it verified, so it came from OpenPix. ``payload`` stays empty and
    ``body`` carries the bytes.
    """
    payload: dict[str, Any] = {}
    try:
        decoded = json.loads(body)
    except (ValueError, RecursionError):
        decoded = None
    if isinstance(decoded, dict):
        payload = decoded

    event_name = str(payload.get("event", ""))
    known = OpenPixEventEnum.has_value(event_name)
    return OpenPixWebhookEvent(
        event_name=event_name,
        event=OpenPixEventEnum.from_value(event_name) if known else None,
        payload=payload,
        body=body,
    )


def decode_public_key(encoded: str) -> str:
    """Decode the base64 public key exactly as OpenPix publishes it.

    Args:
        encoded (str): The base64 blob copied from the provider's docs.

    Returns:
        str: The PEM text, ready for :func:`webhook_verifier`.

    Raises:
        ValueError: If the blob is not valid base64, or does not decode to
            a PEM public key with both its ``BEGIN`` and its ``END`` line — a
            truncated copy-paste otherwise fails much later, as a signature
            mismatch on a real delivery.

    The provider prints the key base64-encoded rather than as PEM, so
    rotating it means decoding a blob. Doing that at the call site is one
    line of ``base64`` that everyone writes slightly differently.
    """
    try:
        pem = base64.b64decode(encoded, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError(f"not a base64-encoded PEM key: {error}") from error
    if "-----BEGIN PUBLIC KEY-----" not in pem:
        raise ValueError("decoded value is not a PEM public key")
    if "-----END PUBLIC KEY-----" not in pem:
        raise ValueError(
            "decoded value is a truncated PEM public key: the END line is missing"
        )
    return pem


__all__: list[str] = [
    "OPENPIX_WEBHOOK_PUBLIC_KEY",
    "OPENPIX_WEBHOOK_SIGNATURE_HEADER",
    "OpenPixSignatureVerifier",
    "OpenPixWebhookEvent",
    "decode_public_key",
    "parse_event",
    "webhook_verifier",
]
