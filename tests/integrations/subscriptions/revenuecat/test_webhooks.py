"""Security rules of the RevenueCat webhook, one class each.

* the ``Authorization`` value: missing, wrong, ``Bearer`` prefix, empty secret;
* HMAC: wrong secret, another body, stale timestamp, missing or malformed header;
* the body: an event without an id is refused, an unknown type is not.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import pytest
from tempest_common.errors import InvalidInputError, TempestError

from tempest_integrations.subscriptions.revenuecat import (
    DEFAULT_SIGNATURE_TOLERANCE_SECONDS,
    RevenueCatEventTypeEnum,
    parse_signature_header,
    parse_webhook,
    sign_payload,
    verify_authorization,
    verify_signature,
)

SECRET: str = "whk-secret-value"
SIGNING: str = "hmac-signing-secret"
NOW: int = 1_000


def _body(event_id: str = "evt-1", **event: Any) -> bytes:
    """Build a minimal webhook body in the documented shape."""
    payload: dict[str, Any] = {"id": event_id, "type": "RENEWAL", **event}
    return json.dumps({"api_version": "1.0", "event": payload}).encode()


class TestAuthorizationHeader:
    """The dashboard value is required."""

    @pytest.mark.parametrize(
        "header", ["", "nope", "Bearer", "Bearer nope", SECRET[:-1]]
    )
    def test_a_missing_or_wrong_header_is_refused(self, header: str) -> None:
        """Nothing but the configured value passes."""
        assert verify_authorization(header, SECRET) is False

    @pytest.mark.parametrize(
        "header", [SECRET, f"Bearer {SECRET}", f"bearer  {SECRET} "]
    )
    @pytest.mark.parametrize("secret", [SECRET, f"Bearer {SECRET}"])
    def test_the_prefix_is_optional_on_both_sides(
        self, header: str, secret: str
    ) -> None:
        """The dashboard field is free text, so both spellings match."""
        assert verify_authorization(header, secret) is True

    @pytest.mark.parametrize("secret", ["", " ", "Bearer", "Bearer "])
    @pytest.mark.parametrize("header", ["", " ", "Bearer", "Bearer ", "anything"])
    def test_an_empty_secret_refuses_everything(self, header: str, secret: str) -> None:
        """An unset variable closes the endpoint instead of opening it."""
        assert verify_authorization(header, secret) is False

    def test_a_non_ascii_header_is_refused_and_does_not_raise(self) -> None:
        """The comparison runs over bytes, which ``str`` arguments forbid."""
        assert verify_authorization("sécret", SECRET) is False


class TestSignature:
    """``X-RevenueCat-Webhook-Signature``, as the webhooks page describes it."""

    def test_the_documented_formula_passes(self) -> None:
        """An HMAC computed here, over ``"<timestamp>.<body>"``, is accepted."""
        body: bytes = _body()
        digest: str = hmac.new(
            SIGNING.encode(), f"{NOW}.".encode() + body, hashlib.sha256
        ).hexdigest()

        assert verify_signature(body, f"t={NOW},v1={digest}", SIGNING, now=NOW) is True
        assert sign_payload(body, SIGNING, timestamp=NOW) == f"t={NOW},v1={digest}"

    def test_an_hmac_of_the_body_alone_is_refused(self) -> None:
        """Signing without the timestamp is the mistake the module exists for."""
        body: bytes = _body()
        digest: str = hmac.new(SIGNING.encode(), body, hashlib.sha256).hexdigest()

        assert verify_signature(body, f"t={NOW},v1={digest}", SIGNING, now=NOW) is False

    def test_another_secret_is_refused(self) -> None:
        """A signature made with another secret does not pass."""
        header: str = sign_payload(_body(), "other", timestamp=NOW)

        assert verify_signature(_body(), header, SIGNING, now=NOW) is False

    def test_another_body_is_refused(self) -> None:
        """A signature is worth only for the bytes it covers."""
        header: str = sign_payload(_body("evt-a"), SIGNING, timestamp=NOW)

        assert verify_signature(_body("evt-b"), header, SIGNING, now=NOW) is False

    def test_the_window_closes_on_both_sides(self) -> None:
        """A delivery too old, or stamped too far ahead, is refused."""
        body: bytes = _body()
        header: str = sign_payload(body, SIGNING, timestamp=NOW)
        edge: int = DEFAULT_SIGNATURE_TOLERANCE_SECONDS

        assert verify_signature(body, header, SIGNING, now=NOW + edge) is True
        assert verify_signature(body, header, SIGNING, now=NOW + edge + 1) is False
        assert verify_signature(body, header, SIGNING, now=NOW - edge - 1) is False

    def test_zero_tolerance_disables_the_window(self) -> None:
        """``0`` accepts any age, as the docstring says."""
        body: bytes = _body()
        header: str = sign_payload(body, SIGNING, timestamp=NOW)

        assert (
            verify_signature(body, header, SIGNING, tolerance_seconds=0, now=NOW * 9)
            is True
        )

    @pytest.mark.parametrize("secret", ["", " "])
    def test_an_empty_secret_refuses_everything(self, secret: str) -> None:
        """An HMAC under an empty key is a digest anyone can compute."""
        body: bytes = _body()
        digest: str = hmac.new(
            secret.encode(), f"{NOW}.".encode() + body, hashlib.sha256
        ).hexdigest()

        assert verify_signature(body, f"t={NOW},v1={digest}", secret, now=NOW) is False

    @pytest.mark.parametrize(
        "header", ["", "garbage", f"t={NOW}", "v1=abc", "t=soon,v1=abc", f"t={NOW},v1="]
    )
    def test_a_malformed_header_is_refused(self, header: str) -> None:
        """A header without both halves never reaches the comparison."""
        assert verify_signature(_body(), header, SIGNING, now=NOW) is False

    def test_any_v1_of_the_header_may_match(self) -> None:
        """A second ``v1`` is how a secret rotation looks on the wire."""
        body: bytes = _body()
        valid: str = sign_payload(body, SIGNING, timestamp=NOW).split("v1=")[1]
        header: str = f"t={NOW},v1=other,v1={valid}"

        assert parse_signature_header(header) == (NOW, ("other", valid))
        assert verify_signature(body, header, SIGNING, now=NOW) is True


class TestBody:
    """What an authenticated body has to carry."""

    def test_an_event_is_parsed(self) -> None:
        """The documented body becomes the typed webhook."""
        webhook = parse_webhook(_body())

        assert webhook.event.id == "evt-1"
        assert webhook.event.type == RevenueCatEventTypeEnum.RENEWAL

    def test_an_unknown_type_is_accepted(self) -> None:
        """RevenueCat may add event types without changing the API version."""
        assert parse_webhook(_body(type="SOMETHING_NEW")).event.type == "SOMETHING_NEW"

    @pytest.mark.parametrize(
        "body",
        [
            b"",
            b"not json",
            b"\xff\xfe",
            b"[]",
            b'{"api_version": "1.0"}',
            b'{"api_version": "1.0", "event": {"type": "X"}}',
            b'{"api_version": "1.0", "event": {"id": "evt-1"}}',
        ],
    )
    def test_a_body_that_is_not_an_event_is_a_422(self, body: bytes) -> None:
        """The error carries the status and the code, and no framework."""
        with pytest.raises(InvalidInputError) as caught:
            parse_webhook(body)

        assert isinstance(caught.value, TempestError)
        assert caught.value.status_code == 422
        assert caught.value.code == "VALIDATION_ERROR"
        assert caught.value.message == "RevenueCat webhook body is not a valid event"
