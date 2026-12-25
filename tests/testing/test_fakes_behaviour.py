"""What each fake does, and what it lets a test steer.

The signature guards live in ``test_fakes_contract.py``. Here the question is
the other half: does the fake hold state a flow can be asserted on, and can a
test reach the branch the real provider will not give it on demand.
"""

from __future__ import annotations

import pytest
from tempest_geo.schemas import Coordinate

from tempest_integrations.payment import (
    CardChargeRequest,
    CardProvider,
    PaymentStatusEnum,
    PixChargeRequest,
    PixEventTypeEnum,
    PixProvider,
)
from tempest_integrations.testing import (
    FakeCardProvider,
    FakePixProvider,
)


def _card_request(*, capture: bool = True) -> CardChargeRequest:
    """Build a R$ 100,00 card request.

    Args:
        capture (bool): ``False`` only authorizes.

    Returns:
        CardChargeRequest: The request.
    """
    return CardChargeRequest(
        amount_cents=10000,
        reference="order-card",
        card_token="tok",
        payment_method_id="visa",
        capture=capture,
    )


class TestFakeCardProvider:
    """Approve, decline, authorize, capture, release, refund."""

    async def test_a_charge_is_approved_by_default(self) -> None:
        """Typed as the contract, stored, readable."""
        provider: CardProvider = FakeCardProvider()

        charge = await provider.create_card_charge(_card_request())
        read = await provider.get_card_charge(charge.provider_charge_id)

        assert charge.status is PaymentStatusEnum.PAID
        assert read == charge
        assert charge.payment_method_id == "visa"
        assert charge.installments == 1

    async def test_a_queued_decline_is_returned_not_raised(self) -> None:
        """Like the real 402: a FAILED charge with the reason."""
        provider = FakeCardProvider()
        provider.decline_next("cc_rejected_insufficient_amount")

        declined = await provider.create_card_charge(_card_request())
        approved = await provider.create_card_charge(_card_request())

        assert declined.status is PaymentStatusEnum.FAILED
        assert declined.status_detail == "cc_rejected_insufficient_amount"
        assert approved.status is PaymentStatusEnum.PAID

    async def test_authorize_then_capture_or_release(self) -> None:
        """`capture=False` holds; capture pays, cancel releases."""
        provider = FakeCardProvider()
        held = await provider.create_card_charge(_card_request(capture=False))
        other = await provider.create_card_charge(_card_request(capture=False))

        captured = await provider.capture_card_charge(held.provider_charge_id)
        released = await provider.cancel_card_charge(other.provider_charge_id)

        assert held.status is PaymentStatusEnum.AUTHORIZED
        assert captured.status is PaymentStatusEnum.PAID
        assert released.status is PaymentStatusEnum.CANCELLED

    async def test_refund_in_two_steps(self) -> None:
        """Partial keeps it PAID; the rest makes it REFUNDED."""
        provider = FakeCardProvider()
        charge = await provider.create_card_charge(_card_request())

        partial = await provider.refund_card_charge(
            charge.provider_charge_id, amount_cents=3000
        )
        full = await provider.refund_card_charge(charge.provider_charge_id)

        assert partial.status is PaymentStatusEnum.PAID
        assert partial.status_detail == "partially_refunded"
        assert partial.refunded_cents == 3000
        assert full.status is PaymentStatusEnum.REFUNDED
        assert full.refunded_cents == 10000

    @pytest.mark.parametrize(
        "action",
        ["capture", "cancel", "refund_unpaid", "refund_too_much"],
    )
    async def test_a_transition_the_provider_refuses_is_refused(
        self, action: str
    ) -> None:
        """The refusal branch is reachable."""
        provider = FakeCardProvider()
        paid = await provider.create_card_charge(_card_request())
        held = await provider.create_card_charge(_card_request(capture=False))

        with pytest.raises(ValueError, match="Cannot"):
            if action == "capture":
                await provider.capture_card_charge(paid.provider_charge_id)
            elif action == "cancel":
                await provider.cancel_card_charge(paid.provider_charge_id)
            elif action == "refund_unpaid":
                await provider.refund_card_charge(held.provider_charge_id)
            else:
                await provider.refund_card_charge(
                    paid.provider_charge_id, amount_cents=10001
                )

    async def test_steering_and_failures(self) -> None:
        """`advance` reaches a chargeback; `fail_next` fails the next call."""
        provider = FakeCardProvider(provider_name="mercado_pago")
        charge = await provider.create_card_charge(_card_request())
        provider.fail_next(TimeoutError())

        disputed = provider.advance(
            charge.provider_charge_id, PaymentStatusEnum.CHARGED_BACK
        )
        with pytest.raises(TimeoutError):
            await provider.get_card_charge(charge.provider_charge_id)

        assert disputed.status is PaymentStatusEnum.CHARGED_BACK
        assert charge.provider == "mercado_pago"
        assert provider.calls == ["create_card_charge", "get_card_charge"]
        assert provider.charges[charge.provider_charge_id] == disputed


RECIFE = Coordinate(latitude=-8.05, longitude=-34.9)
OLINDA = Coordinate(latitude=-7.99, longitude=-34.85)


class TestFakePixProvider:
    async def test_the_whole_charge_cycle_runs_without_a_provider(self) -> None:
        """Create, read back, cancel — through the contract type."""
        provider: PixProvider = FakePixProvider()

        charge = await provider.create_pix_charge(
            PixChargeRequest(amount_cents=1990, reference="order-1"),
        )
        assert charge.status is PaymentStatusEnum.PENDING
        assert charge.br_code

        same = await provider.get_pix_charge(charge.provider_charge_id)
        assert same.reference == "order-1"

        cancelled = await provider.cancel_pix_charge(charge.provider_charge_id)
        assert cancelled.status is PaymentStatusEnum.CANCELLED

    async def test_advance_reaches_states_a_sandbox_cannot(self) -> None:
        """Paying and charging back are the point of the steering.

        Against a real provider, ``PAID`` needs somebody to scan a QR code
        and ``CHARGED_BACK`` needs somebody to open a dispute.
        """
        provider = FakePixProvider()
        charge = await provider.create_pix_charge(
            PixChargeRequest(amount_cents=500, reference="order-2"),
        )

        paid = provider.advance(charge.provider_charge_id, PaymentStatusEnum.PAID)
        assert paid.type is PixEventTypeEnum.CHARGE_PAID
        assert paid.charge is not None
        assert paid.charge.status is PaymentStatusEnum.PAID

        reversed_ = provider.advance(
            charge.provider_charge_id,
            PaymentStatusEnum.CHARGED_BACK,
        )
        assert reversed_.type is PixEventTypeEnum.UNKNOWN
        assert reversed_.provider_event_name == "fake.charged_back"

    async def test_the_charges_view_is_read_only(self) -> None:
        """A test reads state without corrupting it by accident."""
        provider = FakePixProvider()
        await provider.create_pix_charge(
            PixChargeRequest(amount_cents=100, reference="order-3"),
        )

        assert len(provider.charges) == 1
        with pytest.raises(TypeError):
            provider.charges["x"] = None  # type: ignore[index]

    async def test_fail_next_raises_once(self) -> None:
        """The queued error fires on the next call, then it is gone."""
        provider = FakePixProvider()
        provider.fail_next(RuntimeError("provider down"))

        with pytest.raises(RuntimeError, match="provider down"):
            await provider.create_pix_charge(
                PixChargeRequest(amount_cents=100, reference="order-4"),
            )

        charge = await provider.create_pix_charge(
            PixChargeRequest(amount_cents=100, reference="order-5"),
        )
        assert charge.status is PaymentStatusEnum.PENDING

    async def test_steering_does_not_consume_a_queued_failure(self) -> None:
        """``advance`` is the test acting, not the service calling."""
        provider = FakePixProvider()
        charge = await provider.create_pix_charge(
            PixChargeRequest(amount_cents=100, reference="order-6"),
        )
        provider.fail_next(RuntimeError("later"))

        provider.advance(charge.provider_charge_id, PaymentStatusEnum.PAID)

        with pytest.raises(RuntimeError, match="later"):
            await provider.get_pix_charge(charge.provider_charge_id)


class TestFakePixRefunds:
    """The refund half of ``FakePixProvider``: what the contract leaves to it."""

    @staticmethod
    async def _paid(provider: FakePixProvider) -> str:
        """Create a paid R$ 10,00 charge.

        Args:
            provider (FakePixProvider): The fake.

        Returns:
            str: The charge's provider-side id.
        """
        charge = await provider.create_pix_charge(
            PixChargeRequest(amount_cents=1000, reference="order-r"),
        )
        provider.advance(charge.provider_charge_id, PaymentStatusEnum.PAID)
        return charge.provider_charge_id

    async def test_fail_next_applies_nothing(self) -> None:
        """A failure queued with ``fail_next`` fires before the refund."""
        provider = FakePixProvider()
        charge_id = await self._paid(provider)
        provider.fail_next(RuntimeError("provider down"))

        with pytest.raises(RuntimeError, match="provider down"):
            await provider.refund_pix_charge(charge_id, 100, refund_reference="r-1")

        assert provider.refunds.get(charge_id, ()) == ()
        assert await provider.get_refunded_cents(charge_id) == 0

    async def test_fail_after_next_refund_applies_then_raises(self) -> None:
        """The lost answer: the money moved, the caller saw a timeout."""
        provider = FakePixProvider()
        charge_id = await self._paid(provider)
        provider.fail_after_next_refund(TimeoutError("lost"))

        with pytest.raises(TimeoutError):
            await provider.refund_pix_charge(charge_id, 100, refund_reference="r-1")

        assert len(provider.refunds[charge_id]) == 1
        replay = await provider.refund_pix_charge(
            charge_id, 100, refund_reference="r-1"
        )
        assert replay.refunded_cents == 100
        assert len(provider.refunds[charge_id]) == 1

    async def test_the_last_refund_marks_the_charge_refunded(self) -> None:
        """Partial keeps ``PAID``; emptying it moves to ``REFUNDED``."""
        provider = FakePixProvider()
        charge_id = await self._paid(provider)

        await provider.refund_pix_charge(charge_id, 400, refund_reference="r-1")
        assert provider.charges[charge_id].status is PaymentStatusEnum.PAID

        await provider.refund_pix_charge(charge_id, refund_reference="r-2")
        assert provider.charges[charge_id].status is PaymentStatusEnum.REFUNDED

    async def test_an_unpaid_charge_cannot_be_refunded(self) -> None:
        """A pending charge is cancelled, not refunded."""
        provider = FakePixProvider()
        charge = await provider.create_pix_charge(
            PixChargeRequest(amount_cents=1000, reference="order-u"),
        )

        with pytest.raises(ValueError, match="not paid"):
            await provider.refund_pix_charge(
                charge.provider_charge_id, refund_reference="r-1"
            )

    async def test_the_same_reference_on_two_charges_is_two_refunds(self) -> None:
        """The reference is scoped to the charge, as Mercado Pago's key is."""
        provider = FakePixProvider()
        first = await self._paid(provider)
        second = await self._paid(provider)

        await provider.refund_pix_charge(first, 100, refund_reference="r-1")
        await provider.refund_pix_charge(second, 100, refund_reference="r-1")

        assert await provider.get_refunded_cents(first) == 100
        assert await provider.get_refunded_cents(second) == 100

    async def test_an_unknown_charge_is_a_key_error(self) -> None:
        """Same as every other read of the fake."""
        with pytest.raises(KeyError):
            await FakePixProvider().get_refunded_cents("nope")
