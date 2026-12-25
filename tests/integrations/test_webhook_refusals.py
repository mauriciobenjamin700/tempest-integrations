"""Every webhook verifier answers ``False`` to what is not a valid delivery.

A webhook URL is public, so each header it reads is anybody's input, and each
secret comes from a setting that may be unset. The same defect showed up in
one provider while the others were already right, which is why the providers
share one table here instead of one test each.

:data:`VERIFIERS` drives every verifier of the package through the same three
steps: sign a delivery, change one thing, verify. :data:`READERS` lists the
functions that decode a body afterwards. ``TestCoverage`` fails when a
provider ships one that its table does not name.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import importlib
import pkgutil
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, get_type_hints

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from tempest_common.errors import InvalidInputError

import tempest_integrations
from tempest_integrations.messaging import zap
from tempest_integrations.payment import mercado_pago, openpix, stripe
from tempest_integrations.subscriptions import revenuecat

BODY: bytes = b'{"id":"evt_1","type":"ping"}'
"""What every delivery of this file carries."""

SECRET: str = "whsec_for_tests"
"""The shared secret of a correctly configured receiver."""

REQUEST_ID: str = "8d1f6f0e-request"
"""``x-request-id`` of the signed Mercado Pago delivery."""

DATA_ID: str = "ORD01M7B5HWREYRJCAPJ61QTF1SRW"
"""``data.id`` of the signed Mercado Pago delivery."""

RSA_KEY: rsa.RSAPrivateKey = rsa.generate_private_key(
    public_exponent=65537, key_size=2048
)
"""Stands in for the private key only OpenPix holds."""

RSA_PUBLIC_PEM: str = (
    RSA_KEY.public_key()
    .public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    .decode("ascii")
)
"""The public half, handed to the verifier."""


def hmac_hex(key: str, message: bytes) -> str:
    """Compute an HMAC-SHA256 by hand, whatever the key.

    The signers of the package refuse a blank secret, so they cannot build
    the delivery a blank secret would accept.

    Args:
        key (str): The secret, blank included.
        message (bytes): What the provider signs.

    Returns:
        str: The lowercase hex digest.
    """
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def sign_timestamped(secret: str, timestamp: str) -> str:
    """Sign :data:`BODY` the way Stripe and RevenueCat do.

    Args:
        secret (str): The shared secret.
        timestamp (str): The ``t`` component, as it travels.

    Returns:
        str: A ``t=<timestamp>,v1=<hex>`` header value.
    """
    digest: str = hmac_hex(secret, f"{timestamp}.".encode() + BODY)
    return f"t={timestamp},v1={digest}"


def sign_mercado_pago(secret: str, timestamp: str) -> dict[str, str | None]:
    """Sign a Mercado Pago manifest.

    Args:
        secret (str): The shared secret.
        timestamp (str): The ``ts`` component, as it travels.

    Returns:
        dict[str, str | None]: The three values the manifest is built from.
    """
    manifest: str = mercado_pago.build_manifest(
        data_id=DATA_ID, request_id=REQUEST_ID, timestamp=timestamp
    )
    return {
        "x-signature": f"ts={timestamp},v1={hmac_hex(secret, manifest.encode())}",
        "x-request-id": REQUEST_ID,
        "data.id": DATA_ID,
    }


def sign_openpix(secret: str, timestamp: str) -> dict[str, str | None]:
    """Sign :data:`BODY` with the RSA key.

    Args:
        secret (str): Ignored; the scheme is asymmetric.
        timestamp (str): Ignored; the scheme signs the body alone.

    Returns:
        dict[str, str | None]: The signature header.
    """
    signature: bytes = RSA_KEY.sign(BODY, padding.PKCS1v15(), hashes.SHA256())
    return {"x-webhook-signature": base64.b64encode(signature).decode("ascii")}


@dataclass(frozen=True, slots=True)
class Verifier:
    """One verifier of the package behind a common signature.

    Attributes:
        name (str): ``<module>.<function>``, as ``TestCoverage`` spells it.
        sign (Callable[[str, str], dict[str, str | None]]): Builds the values
            a genuine delivery carries, for a given secret and timestamp.
        verify (Callable[[Mapping[str, str | None], str], bool]): Runs the
            real function over those values and the configured secret.
        shared_secret (bool): Whether the scheme has a secret to leave blank.
        timestamped (bool): Whether the scheme signs a timestamp.
    """

    name: str
    sign: Callable[[str, str], dict[str, str | None]]
    verify: Callable[[Mapping[str, str | None], str], bool]
    shared_secret: bool = True
    timestamped: bool = False

    def deliver(self, secret: str = SECRET) -> dict[str, str | None]:
        """Sign a delivery that left the provider now.

        Args:
            secret (str): The secret the provider signs with.

        Returns:
            dict[str, str | None]: What the delivery carries.
        """
        return self.sign(secret, str(int(time.time())))


VERIFIERS: tuple[Verifier, ...] = (
    Verifier(
        name="messaging.zap.webhooks.verify_signature",
        sign=lambda secret, timestamp: {
            "x-zap-signature": f"sha256={hmac_hex(secret, BODY)}"
        },
        verify=lambda values, secret: zap.verify_signature(
            BODY, values["x-zap-signature"], secret
        ),
    ),
    Verifier(
        name="payment.mercado_pago.webhooks.verify_signature",
        sign=sign_mercado_pago,
        verify=lambda values, secret: mercado_pago.verify_signature(
            secret=secret,
            signature_header=values["x-signature"],
            data_id=values["data.id"],
            request_id=values["x-request-id"],
        ),
        timestamped=True,
    ),
    Verifier(
        name="payment.openpix.webhooks.webhook_verifier",
        sign=sign_openpix,
        verify=lambda values, secret: openpix.webhook_verifier(
            public_key_pem=RSA_PUBLIC_PEM
        ).verify(BODY, values["x-webhook-signature"]),
        shared_secret=False,
    ),
    Verifier(
        name="payment.stripe.webhooks.verify_signature",
        sign=lambda secret, timestamp: {
            "Stripe-Signature": sign_timestamped(secret, timestamp)
        },
        verify=lambda values, secret: stripe.verify_signature(
            BODY, values["Stripe-Signature"], secret
        ),
        timestamped=True,
    ),
    Verifier(
        name="subscriptions.revenuecat.webhooks.verify_authorization",
        sign=lambda secret, timestamp: {"Authorization": f"Bearer {secret}"},
        verify=lambda values, secret: revenuecat.verify_authorization(
            values["Authorization"], secret
        ),
    ),
    Verifier(
        name="subscriptions.revenuecat.webhooks.verify_signature",
        sign=lambda secret, timestamp: {
            "X-RevenueCat-Webhook-Signature": sign_timestamped(secret, timestamp)
        },
        verify=lambda values, secret: revenuecat.verify_signature(
            BODY, values["X-RevenueCat-Webhook-Signature"], secret
        ),
        timestamped=True,
    ),
)
"""Every verifier of the package. A new provider adds its line."""

READERS: dict[str, Callable[[bytes], Any]] = {
    "messaging.zap.webhooks.parse_delivery": zap.parse_delivery,
    "payment.mercado_pago.webhooks.parse_event": lambda body: mercado_pago.parse_event(
        body, data_id=DATA_ID
    ),
    "payment.openpix.webhooks.parse_event": openpix.parse_event,
    "payment.stripe.webhooks.parse_event": stripe.parse_event,
    "subscriptions.revenuecat.webhooks.parse_webhook": revenuecat.parse_webhook,
}
"""Every function that decodes a body, by its ``<module>.<function>`` name."""

EACH_INPUT: pytest.MarkDecorator = pytest.mark.parametrize(
    ("verifier", "name"),
    [
        pytest.param(verifier, name, id=f"{verifier.name}-{name}")
        for verifier in VERIFIERS
        for name in verifier.deliver()
    ],
)
"""Runs a test once per value read, for every verifier."""


def each(verifiers: Iterable[Verifier]) -> pytest.MarkDecorator:
    """Run a test once per verifier, named after it.

    Args:
        verifiers (Iterable[Verifier]): The ones the test applies to.

    Returns:
        pytest.MarkDecorator: The ``verifier`` parametrization.
    """
    chosen: list[Verifier] = list(verifiers)
    return pytest.mark.parametrize(
        "verifier", chosen, ids=[verifier.name for verifier in chosen]
    )


def is_verifier(name: str) -> bool:
    """Tell a function that authenticates a delivery by its name.

    Args:
        name (str): A name some ``webhooks`` module exports.

    Returns:
        bool: ``True`` for ``verify_*`` and ``webhook_verifier``.
    """
    return name.startswith("verify_") or name == "webhook_verifier"


def shipped(chosen: Callable[[str], bool]) -> set[str]:
    """List the functions of every ``webhooks`` module, by exported name.

    Args:
        chosen (Callable[[str], bool]): Which exported names to keep.

    Returns:
        set[str]: ``<module>.<function>``, without the package prefix.
    """
    prefix: str = f"{tempest_integrations.__name__}."
    return {
        f"{module.name.removeprefix(prefix)}.{name}"
        for module in pkgutil.walk_packages(tempest_integrations.__path__, prefix)
        if module.name.endswith(".webhooks")
        for name in importlib.import_module(module.name).__all__
        if chosen(name)
    }


class TestCoverage:
    """The tables above name every verifier and every reader of the package."""

    def test_no_verifier_is_left_out(self) -> None:
        """A function called ``verify_*`` or ``webhook_verifier`` is covered.

        ``zap.webhook_verifier`` builds what ``zap.verify_signature`` calls,
        so it has no line of its own.
        """
        found: set[str] = shipped(is_verifier)
        assert found - {"messaging.zap.webhooks.webhook_verifier"} == {
            verifier.name for verifier in VERIFIERS
        }

    def test_no_reader_is_left_out(self) -> None:
        """A ``parse_*`` that is not the header parser decodes a body."""
        found: set[str] = shipped(
            lambda name: name.startswith("parse_") and name != "parse_signature_header"
        )
        assert found == set(READERS)

    @each(VERIFIERS)
    def test_a_genuine_delivery_passes(self, verifier: Verifier) -> None:
        """The control: without it, every refusal below could be vacuous."""
        assert verifier.verify(verifier.deliver(), SECRET) is True


class TestBlankSecret:
    """A secret that was never configured refuses, it does not become a key."""

    @pytest.mark.parametrize("secret", ["", " ", "\n", "\t \r\n"])
    @each(verifier for verifier in VERIFIERS if verifier.shared_secret)
    def test_it_refuses_a_delivery_signed_with_it(
        self, verifier: Verifier, secret: str
    ) -> None:
        """A secret file holding only a line break reads as ``"\\n"``."""
        assert verifier.verify(verifier.deliver(secret), secret) is False


class TestTimestampOutOfRange:
    """A timestamp no clock reaches is outside the window, not an exception."""

    @pytest.mark.parametrize(
        "timestamp",
        [
            pytest.param("9" * 308, id="308-digits"),
            pytest.param("9" * 309, id="309-digits"),
            pytest.param("9" * 4300, id="4300-digits"),
            pytest.param("9" * 4301, id="4301-digits"),
            pytest.param("-" + "9" * 309, id="negative"),
        ],
    )
    @each(verifier for verifier in VERIFIERS if verifier.timestamped)
    def test_it_is_refused(self, verifier: Verifier, timestamp: str) -> None:
        """308 digits fit in a float, 309 do not, and ``int`` stops at 4300.

        The delivery is signed with the real secret: Mercado Pago's verifier
        reads the timestamp only after the digest matched.
        """
        assert verifier.verify(verifier.sign(SECRET, timestamp), SECRET) is False


class TestNonAsciiByte:
    """A byte above ``0x7f`` in a header is a mismatch, not an exception."""

    @pytest.mark.parametrize(
        "stray",
        [
            pytest.param("\udcff", id="surrogateescape"),
            pytest.param("\xff", id="latin-1"),
        ],
    )
    @EACH_INPUT
    def test_it_is_refused_wherever_it_lands(
        self, verifier: Verifier, name: str, stray: str
    ) -> None:
        """The same byte ``0xFF``, as aiohttp and as Starlette decode it.

        aiohttp hands out a lone surrogate, which strict UTF-8 refuses to
        encode; latin-1 always encodes.
        """
        values: dict[str, str | None] = verifier.deliver()
        value: str = values[name] or ""
        accepted: list[int] = [
            position
            for position in range(len(value) + 1)
            if verifier.verify(
                {**values, name: value[:position] + stray + value[position:]}, SECRET
            )
        ]
        assert accepted == []


class TestMissingHeader:
    """A header the request did not carry is a refusal, not an exception."""

    @EACH_INPUT
    def test_none_is_refused(self, verifier: Verifier, name: str) -> None:
        """``headers.get(name)`` answers ``None`` for a header that is absent."""
        assert verifier.verify({**verifier.deliver(), name: None}, SECRET) is False

    def test_the_zap_verifier_object_refuses_it_too(self) -> None:
        """``webhook_verifier`` is the other way in, and shares the answer."""
        assert zap.webhook_verifier(SECRET).verify(BODY, None) is False

    def test_the_annotations_take_it(self) -> None:
        """``headers.get(name)`` type-checks with no default of its own.

        A ``webhook_verifier`` is read through what it declares to return,
        which is all a type-checker knows of the object. The secret is the one
        ``str`` that does not travel in the request.
        """
        required: list[str] = []
        for path in sorted(shipped(is_verifier)):
            module, _, function = path.rpartition(".")
            hints = get_type_hints(
                getattr(
                    importlib.import_module(
                        f"{tempest_integrations.__name__}.{module}"
                    ),
                    function,
                )
            )
            if function == "webhook_verifier":
                hints = get_type_hints(hints["return"].verify)
            required += [
                f"{path}: {name}"
                for name, annotation in hints.items()
                if annotation is str and name != "secret"
            ]
        assert required == []

    @pytest.mark.parametrize("header", [None, ""])
    def test_the_header_parsers_read_it_as_empty(self, header: str | None) -> None:
        """No timestamp and no signature, as for a header with nothing in it."""
        assert stripe.parse_signature_header(header) == (None, ())
        assert revenuecat.parse_signature_header(header) == (None, ())
        assert mercado_pago.parse_signature_header(header) == (
            mercado_pago.SignatureHeader()
        )

    def test_mercado_pago_leaves_an_absent_pair_out_of_the_manifest(self) -> None:
        """``None`` signs what ``""`` signs: a topic without ``data.id``."""
        now: str = str(int(time.time()))
        digest: str = mercado_pago.sign_manifest(
            secret=SECRET, data_id="", request_id=REQUEST_ID, timestamp=now
        )
        assert mercado_pago.verify_signature(
            secret=SECRET,
            signature_header=f"ts={now},v1={digest}",
            data_id=None,
            request_id=REQUEST_ID,
        )


class TestNestedBody:
    """A body nested past the JSON parser reads like one that is not JSON."""

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b"[" * 1_000_000, id="unclosed"),
            pytest.param(b"[" * 1_000_000 + b"]" * 1_000_000, id="array"),
            pytest.param(
                b'{"id":"evt_1","type":' + b"[" * 1_000_000 + b"]" * 1_000_000 + b"}",
                id="inside-a-field",
            ),
        ],
    )
    @pytest.mark.parametrize("reader", READERS.values(), ids=READERS)
    def test_it_does_not_raise_recursion_error(
        self, reader: Callable[[bytes], Any], body: bytes
    ) -> None:
        """The outcome is compared with the one for ``b"not json"``.

        RevenueCat's reader raises ``InvalidInputError`` for both; the other
        four return an event with an empty payload and the bytes received.
        """
        if reader is revenuecat.parse_webhook:
            with pytest.raises(InvalidInputError, match="not a valid event"):
                reader(b"not json")
            with pytest.raises(InvalidInputError, match="not a valid event"):
                reader(body)
            return
        assert reader(body) == replace(reader(b"not json"), body=body)

    @pytest.mark.parametrize("reader", READERS.values(), ids=READERS)
    def test_no_depth_around_the_limit_raises_it(
        self, reader: Callable[[bytes], Any]
    ) -> None:
        """Between the depth ``json`` accepts and the first one it refuses.

        CPython 3.12 stops near 10 000 levels. A field that decoded just
        below that still goes through ``str()`` and Pydantic.
        """
        for depth in range(9_980, 10_020):
            for field in (b"event", b"type", b"id"):
                body: bytes = b'{"%s":%s}' % (field, b"[" * depth + b"]" * depth)
                with contextlib.suppress(InvalidInputError):
                    reader(body)
