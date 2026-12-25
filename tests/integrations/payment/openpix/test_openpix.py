"""The OpenPix layer over a generated integration.

Every fact pinned here was read from the provider's specification or its
webhook-signature page, never recalled: the event names, the two hosts,
the signature header, and the shape of the published public key. A typo in
any of them fails silently in production — an event stops matching, or a
real delivery is rejected as unsigned.
"""

from __future__ import annotations

import base64
import json
import sys
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from pydantic import ValidationError

from tempest_integrations.payment.openpix import (
    OPENPIX_WEBHOOK_PUBLIC_KEY,
    OPENPIX_WEBHOOK_SIGNATURE_HEADER,
    OpenPixEnvironmentEnum,
    OpenPixEventEnum,
    OpenPixWebhookEvent,
    cents_to_reais,
    decode_public_key,
    parse_event,
    reais_to_cents,
    to_cents,
    webhook_verifier,
)

SPECIFIED_EVENTS: frozenset[str] = frozenset(
    json.loads(
        (
            Path(__file__).resolve().parents[4] / "vendor" / "openpix-openapi.json"
        ).read_text(encoding="utf-8")
    )["components"]["schemas"]["WebhookEventEnum"]["enum"]
)
"""Every webhook event the vendored document lists."""


@pytest.fixture(scope="module")
def key_pair() -> tuple[rsa.RSAPrivateKey, str]:
    """Generate a signing key pair for the webhook tests.

    Returns:
        tuple[rsa.RSAPrivateKey, str]: The private key and its PEM public
        half. A generated pair is used rather than OpenPix's real key
        because signing needs the private half, which only they hold.
    """
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = (
        private.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return private, public_pem


def _sign(private: rsa.RSAPrivateKey, body: bytes) -> str:
    """Sign a body the way OpenPix documents.

    Args:
        private (rsa.RSAPrivateKey): The signing key.
        body (bytes): The exact bytes to sign.

    Returns:
        str: The base64 signature, as the header carries it.
    """
    return base64.b64encode(
        private.sign(body, padding.PKCS1v15(), hashes.SHA256())
    ).decode()


def _client(public_pem: str) -> httpx.AsyncClient:
    """Build a client over a route that verifies, then parses.

    Args:
        public_pem (str): The public key the route verifies against.

    Returns:
        httpx.AsyncClient: A client whose transport is the route itself.
    """
    verifier = webhook_verifier(public_key_pem=public_pem)

    def hook(request: httpx.Request) -> httpx.Response:
        """Verify the signature and echo what the parser read."""
        signature = request.headers.get(verifier.header_name, "")
        if not verifier.verify(request.content, signature):
            return httpx.Response(401)
        event = parse_event(request.content)
        return httpx.Response(
            200,
            json={
                "event_name": event.event_name,
                "event": event.event.value if event.event else None,
                "keys": sorted(event.payload),
            },
        )

    return httpx.AsyncClient(
        transport=httpx.MockTransport(hook), base_url="http://service"
    )


class TestPublishedKey:
    """The bundled key is the one the provider publishes."""

    def test_is_a_loadable_rsa_public_key(self) -> None:
        """A truncated paste would only fail on a real delivery."""
        key = serialization.load_pem_public_key(
            OPENPIX_WEBHOOK_PUBLIC_KEY.encode("utf-8")
        )
        assert isinstance(key, rsa.RSAPublicKey)

    def test_is_the_documented_1024_bit_key(self) -> None:
        """Pinned so a silent swap shows up as a failure.

        1024 bits is below the modern floor, which is why the docstring
        tells the reader to re-read the charge from the API rather than
        treat a valid signature as authorization.
        """
        key = serialization.load_pem_public_key(
            OPENPIX_WEBHOOK_PUBLIC_KEY.encode("utf-8")
        )
        assert isinstance(key, rsa.RSAPublicKey)
        assert key.key_size == 1024
        assert key.public_numbers().e == 65537

    def test_decode_public_key_round_trips(self) -> None:
        """The provider prints the key base64-encoded, not as PEM."""
        encoded = base64.b64encode(OPENPIX_WEBHOOK_PUBLIC_KEY.encode()).decode()
        assert decode_public_key(encoded) == OPENPIX_WEBHOOK_PUBLIC_KEY

    @pytest.mark.parametrize("bad", ["not base64!!", "aGVsbG8="])
    def test_decode_public_key_rejects_junk(self, bad: str) -> None:
        """A bad paste fails here, not as a mismatch months later."""
        with pytest.raises(ValueError):
            decode_public_key(bad)

    def test_decode_public_key_rejects_every_truncated_copy(self) -> None:
        """A copy cut short at any character is refused, or lost nothing.

        A key without its last lines loads nowhere, and the verifier would
        answer ``False`` to every genuine delivery with nothing to explain it.
        The only cut that passes is one that drops the final line break.
        """
        encoded: str = base64.b64encode(OPENPIX_WEBHOOK_PUBLIC_KEY.encode()).decode()
        mutilated: list[int] = []
        for length in range(len(encoded)):
            try:
                pem = decode_public_key(encoded[:length])
            except ValueError:
                continue
            if pem.strip() != OPENPIX_WEBHOOK_PUBLIC_KEY.strip():
                mutilated.append(length)
        assert mutilated == []


class TestEnvironment:
    """The two hosts are different domains, not variants of one."""

    def test_hosts_match_the_specification_servers(self) -> None:
        """Read from the spec's ``servers`` block."""
        assert OpenPixEnvironmentEnum.PRODUCTION.base_url == "https://api.woovi.com"
        assert (
            OpenPixEnvironmentEnum.SANDBOX.base_url == "https://api.woovi-sandbox.com"
        )

    def test_every_member_resolves(self) -> None:
        """A member added without a URL would raise only in production."""
        for member in OpenPixEnvironmentEnum:
            assert member.base_url.startswith("https://")


class TestEvents:
    """The event names are the provider's, verbatim."""

    def test_every_value_is_in_the_specification(self) -> None:
        """A typo would silently stop matching a real delivery."""
        assert set(OpenPixEventEnum.values()) <= SPECIFIED_EVENTS

    def test_the_families_the_enum_leaves_out(self) -> None:
        """A refresh that adds an event lands here, to be named or listed."""
        left_out = SPECIFIED_EVENTS - set(OpenPixEventEnum.values())
        assert left_out == {
            "BOLETO_SETTLED",
            "COMPANY_BANK_ACCOUNT_BLOCKED",
            "KYC_VALIDATION_COMPLETED",
            "KYC_VALIDATION_FAILED",
            "STABLECOIN_DEPOSIT_COMPLETED",
            "STABLECOIN_DEPOSIT_FAILED",
            "STABLECOIN_PAYOUT_COMPLETED",
            "STABLECOIN_PAYOUT_FAILED",
            "STABLECOIN_PAYOUT_REFUND_CONFIRMED",
            "STABLECOIN_PAYOUT_REFUND_FAILED",
            "STABLECOIN_SUBACCOUNT_CONFIRMED",
            "STABLECOIN_SUBACCOUNT_REJECTED",
        }

    @pytest.mark.parametrize("name", ["BOLETO_SETTLED", "KYC_VALIDATION_FAILED"])
    def test_an_event_left_out_keeps_its_name(self, name: str) -> None:
        """``parse_event`` has no member for it, and says which one it was."""
        delivery = parse_event(json.dumps({"event": name}).encode())
        assert (delivery.event, delivery.event_name) == (None, name)

    def test_namespacing_is_not_uniform(self) -> None:
        """Charge events are prefixed, Pix-automatic ones are not.

        Pinned because it reads like a transcription slip and would
        "helpfully" get normalized by the next person through here.
        """
        assert OpenPixEventEnum.CHARGE_COMPLETED.value == "OPENPIX:CHARGE_COMPLETED"
        assert OpenPixEventEnum.PIX_AUTOMATIC_APPROVED.value == "PIX_AUTOMATIC_APPROVED"

    def test_member_names_drop_the_namespace(self) -> None:
        """``OpenPixEventEnum.CHARGE_COMPLETED`` reads better than the wire name."""
        assert OpenPixEventEnum.CHARGE_COMPLETED.name == "CHARGE_COMPLETED"


class TestMoney:
    """``value`` is cents typed as a JSON number."""

    def test_narrows_the_float_a_generated_model_produces(self) -> None:
        """The spec says cents and types it ``number``, so it arrives 1990.0."""
        assert to_cents(1990.0) == 1990
        assert isinstance(to_cents(1990.0), int)

    def test_refuses_a_fractional_value(self) -> None:
        """A fraction means the caller passed reais, and rounding would hide it."""
        with pytest.raises(ValueError, match="whole number of cents"):
            to_cents(19.9)

    def test_refuses_a_negative_value(self) -> None:
        """Negative money in a charge is a bug upstream, not a discount."""
        with pytest.raises(ValueError, match="negative"):
            to_cents(-1)

    def test_reais_rounds_half_up_not_half_to_even(self) -> None:
        """``round(0.005 * 100)`` is 0 in Python; money expects 1."""
        assert reais_to_cents("0.005") == 1
        assert reais_to_cents(19.90) == 1990

    def test_cents_to_reais_stays_exact(self) -> None:
        """A Decimal so the value is still exact at the formatting call."""
        assert cents_to_reais(1990) == Decimal("19.90")
        assert str(cents_to_reais(5)) == "0.05"


class TestWebhook:
    """Verification, then parsing — and neither one 500s on surprises."""

    @pytest.mark.asyncio
    async def test_valid_signature_yields_a_parsed_event(
        self, key_pair: tuple[rsa.RSAPrivateKey, str]
    ) -> None:
        """The happy path: verified, decoded, event resolved."""
        private, public_pem = key_pair
        body = json.dumps(
            {"event": "OPENPIX:CHARGE_COMPLETED", "charge": {"value": 1990}}
        ).encode()
        client = _client(public_pem)
        async with client:
            response = await client.post(
                "/hook",
                content=body,
                headers={OPENPIX_WEBHOOK_SIGNATURE_HEADER: _sign(private, body)},
            )
        assert response.status_code == 200
        assert response.json() == {
            "event_name": "OPENPIX:CHARGE_COMPLETED",
            "event": "OPENPIX:CHARGE_COMPLETED",
            "keys": ["charge", "event"],
        }

    @pytest.mark.asyncio
    async def test_bad_signature_is_rejected(
        self, key_pair: tuple[rsa.RSAPrivateKey, str]
    ) -> None:
        """An unsigned or wrongly-signed delivery never reaches the route."""
        private, public_pem = key_pair
        body = b'{"event": "OPENPIX:CHARGE_COMPLETED"}'
        client = _client(public_pem)
        async with client:
            tampered = await client.post(
                "/hook",
                content=body,
                headers={OPENPIX_WEBHOOK_SIGNATURE_HEADER: _sign(private, b"other")},
            )
            missing = await client.post("/hook", content=body)
        assert tampered.status_code == 401
        assert missing.status_code == 401

    @pytest.mark.asyncio
    async def test_unknown_event_does_not_fail_the_request(
        self, key_pair: tuple[rsa.RSAPrivateKey, str]
    ) -> None:
        """OpenPix adds events; a 500 turns their release into our outage."""
        private, public_pem = key_pair
        body = json.dumps({"event": "OPENPIX:INVENTED_TOMORROW"}).encode()
        client = _client(public_pem)
        async with client:
            response = await client.post(
                "/hook",
                content=body,
                headers={OPENPIX_WEBHOOK_SIGNATURE_HEADER: _sign(private, body)},
            )
        assert response.status_code == 200
        assert response.json()["event_name"] == "OPENPIX:INVENTED_TOMORROW"
        assert response.json()["event"] is None

    @pytest.mark.asyncio
    async def test_non_json_body_that_verified_is_still_delivered(
        self, key_pair: tuple[rsa.RSAPrivateKey, str]
    ) -> None:
        """It verified, so it came from OpenPix — dropping it loses a delivery."""
        private, public_pem = key_pair
        body = b"not json at all"
        client = _client(public_pem)
        async with client:
            response = await client.post(
                "/hook",
                content=body,
                headers={OPENPIX_WEBHOOK_SIGNATURE_HEADER: _sign(private, body)},
            )
        assert response.status_code == 200
        assert response.json() == {"event_name": "", "event": None, "keys": []}

    def test_event_stays_an_enum_not_a_string(self) -> None:
        """``event is OpenPixEventEnum.X`` must work — the documented idiom.

        The first version made this a ``BaseSchema``, whose
        ``use_enum_values=True`` stores the bare value. The identity check
        in the module's own example then returned ``False`` on every
        delivery, with nothing raised anywhere.
        """
        parsed = OpenPixWebhookEvent(
            event_name="OPENPIX:CHARGE_COMPLETED",
            event=OpenPixEventEnum.CHARGE_COMPLETED,
        )
        assert parsed.event is OpenPixEventEnum.CHARGE_COMPLETED
        assert isinstance(parsed.event, OpenPixEventEnum)

    def test_default_verifier_is_configured_for_openpix(self) -> None:
        """Header and algorithm come from the provider's own page."""
        verifier = webhook_verifier()
        assert verifier.header_name == "x-webhook-signature"
        assert verifier.algorithm == "sha256"
        assert verifier.public_key_pem == OPENPIX_WEBHOOK_PUBLIC_KEY.encode("utf-8")

    def test_missing_cryptography_names_the_extra_of_this_package(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The hint is the command that fixes it, not another package's extra."""
        monkeypatch.setitem(sys.modules, "cryptography.exceptions", None)

        with pytest.raises(ImportError, match=r"tempest-integrations\[openpix\]"):
            webhook_verifier().verify(b"{}", "c2ln")


class TestChargePayloadCarriesTheCustomer:
    """The charge that leaves actually carries who is paying.

    Pinned on the real generated models, not on a synthetic spec: the
    defect shipped here. `CustomerPayload` is a top-level `oneOf` in the
    specification, the parser only flattened `allOf`, and the emitted class
    had no fields — so `BaseSchema`'s `extra="ignore"` dropped every
    customer field and the charge went out with `"customer": {}`. Static
    checks all passed; only the serialized body shows it.
    """

    def test_the_customer_fields_survive_serialization(self) -> None:
        """`model_dump` carries name, email and taxID."""
        from tempest_integrations.payment.openpix import (
            ChargePayload,
            CustomerPayload,
        )

        payload = ChargePayload(
            correlation_id="order-1",
            value=1990,
            customer=CustomerPayload(
                name="Ana",
                email="ana@example.com",
                tax_id="11111111111",
            ),
        )

        dumped = payload.model_dump(by_alias=True, exclude_none=True)

        assert dumped["customer"] == {
            "name": "Ana",
            "email": "ana@example.com",
            "taxID": "11111111111",
        }

    def test_only_the_shared_field_is_required(self) -> None:
        """Every variant demands `name`; the rest belong to one variant each.

        Requiring the union of them would leave no satisfiable payload:
        `taxID` comes from one variant and `email` from another.
        """
        from tempest_integrations.payment.openpix import CustomerPayload

        by_email = CustomerPayload(name="Ana", email="ana@example.com")

        assert by_email.model_dump(by_alias=True, exclude_none=True) == {
            "name": "Ana",
            "email": "ana@example.com",
        }
        with pytest.raises(ValidationError):
            CustomerPayload(email="ana@example.com")

    def test_the_payment_body_can_express_a_payment(self) -> None:
        """`allOf: [<oneOf>, {autoApprove}]` keeps the variant's own fields.

        Flattening asked the union for `properties`, found none, and left a
        body carrying only `autoApprove` — the endpoint could not describe
        any payment at all.
        """
        from tempest_integrations.payment.openpix import (
            CreatePaymentBodyPixKey,
        )

        body = CreatePaymentBodyPixKey(
            type="PIX_KEY",
            value=1990,
            destination_alias="ana@example.com",
            destination_alias_type="EMAIL",
            correlation_id="payment-1",
            auto_approve=True,
        )

        assert body.model_dump(by_alias=True, exclude_none=True) == {
            "type": "PIX_KEY",
            "value": 1990.0,
            "destinationAlias": "ana@example.com",
            "destinationAliasType": "EMAIL",
            "correlationID": "payment-1",
            "autoApprove": True,
        }


class TestMoneyRejectsWithOneExceptionType:
    """Every refusal is a `ValueError`, whatever `Decimal` would raise.

    `to_cents` is documented for a raw payload — a webhook body, a
    dictionary straight off the wire — where the value is whatever JSON
    allowed. Left to `Decimal`, four inputs would escape that contract:
    `"abc"` and `""` raise `decimal.InvalidOperation`, `None` raises
    `TypeError`, and `float("inf")` raises `OverflowError`. A consumer
    writing `except ValueError` around a money conversion would catch none
    of them.
    """

    @pytest.mark.parametrize(
        "value",
        ["abc", "", None, float("nan"), float("inf"), float("-inf")],
    )
    def test_a_value_that_is_not_a_number_is_a_value_error(self, value: object) -> None:
        """The four that escaped, plus the two neighbours of `nan`."""
        from tempest_integrations.payment.openpix import to_cents

        with pytest.raises(ValueError):
            to_cents(value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", ["abc", None, float("nan")])
    def test_reais_to_cents_refuses_the_same_way(self, value: object) -> None:
        """The sibling conversion shares the parsing, so it shares the type."""
        from tempest_integrations.payment.openpix import reais_to_cents

        with pytest.raises(ValueError):
            reais_to_cents(value)  # type: ignore[arg-type]

    def test_a_whole_value_still_converts(self) -> None:
        """The guard must not narrow what already worked."""
        from tempest_integrations.payment.openpix import (
            reais_to_cents,
            to_cents,
        )

        assert to_cents(1990.0) == 1990
        assert to_cents("1990") == 1990
        assert reais_to_cents("19.90") == 1990
