"""confirm_pix_payment: re-read the charge, then decide whether to release."""

from __future__ import annotations

import pytest

from tempest_integrations.payment import (
    PaymentStatusEnum,
    PixChargeRequest,
    PixConfirmationOutcomeEnum,
    PixProvider,
    confirm_pix_payment,
)
from tempest_integrations.testing import FakePixProvider


async def _open(provider: FakePixProvider, reference: str, amount_cents: int) -> str:
    """Open a pending charge on the fake and return its provider-side id.

    Args:
        provider (FakePixProvider): The fake provider.
        reference (str): The order reference.
        amount_cents (int): The charged amount.

    Returns:
        str: The provider charge id.
    """
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=amount_cents, reference=reference),
    )
    return charge.provider_charge_id


class TestConfirmPixPayment:
    async def test_a_paid_charge_for_the_order_and_amount_is_paid(self) -> None:
        """Only the full match authorizes release."""
        provider = FakePixProvider()
        charge_id = await _open(provider, "order-1", 1990)
        provider.advance(charge_id, PaymentStatusEnum.PAID)

        result = await confirm_pix_payment(
            provider, charge_id, reference="order-1", amount_cents=1990
        )

        assert result.outcome is PixConfirmationOutcomeEnum.PAID
        assert result.paid is True
        assert result.charge.status is PaymentStatusEnum.PAID
        assert result.expected_amount_cents == 1990
        assert result.expected_reference == "order-1"

    async def test_it_reads_the_provider_not_the_event(self) -> None:
        """A webhook that says paid is not trusted: the API still says pending."""
        provider = FakePixProvider()
        charge_id = await _open(provider, "order-1", 1990)

        result = await confirm_pix_payment(
            provider, charge_id, reference="order-1", amount_cents=1990
        )

        assert provider.calls == ["create_pix_charge", "get_pix_charge"]
        assert result.outcome is PixConfirmationOutcomeEnum.NOT_PAID
        assert result.paid is False

    @pytest.mark.parametrize(
        "status",
        [s for s in PaymentStatusEnum if s is not PaymentStatusEnum.PAID],
    )
    async def test_every_other_status_is_not_paid(
        self, status: PaymentStatusEnum
    ) -> None:
        """Refunded, charged back, unknown: none of them release."""
        provider = FakePixProvider()
        charge_id = await _open(provider, "order-1", 1990)
        provider.advance(charge_id, status)

        result = await confirm_pix_payment(
            provider, charge_id, reference="order-1", amount_cents=1990
        )

        assert result.outcome is PixConfirmationOutcomeEnum.NOT_PAID

    async def test_a_different_amount_is_refused(self) -> None:
        """A paid charge for less than the order costs does not release it."""
        provider = FakePixProvider()
        charge_id = await _open(provider, "order-1", 100)
        provider.advance(charge_id, PaymentStatusEnum.PAID)

        result = await confirm_pix_payment(
            provider, charge_id, reference="order-1", amount_cents=1990
        )

        assert result.outcome is PixConfirmationOutcomeEnum.AMOUNT_MISMATCH
        assert result.paid is False

    async def test_a_charge_of_another_order_is_refused_first(self) -> None:
        """Reference is checked before status: someone else's paid charge."""
        provider = FakePixProvider()
        charge_id = await _open(provider, "order-2", 1990)
        provider.advance(charge_id, PaymentStatusEnum.PAID)

        result = await confirm_pix_payment(
            provider, charge_id, reference="order-1", amount_cents=1990
        )

        assert result.outcome is PixConfirmationOutcomeEnum.REFERENCE_MISMATCH

    async def test_a_provider_failure_propagates(self) -> None:
        """An unanswered read is not a "no": the caller sees the error."""
        provider = FakePixProvider()
        charge_id = await _open(provider, "order-1", 1990)
        provider.fail_next(TimeoutError("provider down"))

        with pytest.raises(TimeoutError):
            await confirm_pix_payment(
                provider, charge_id, reference="order-1", amount_cents=1990
            )

    def test_the_fake_satisfies_the_contract_it_is_called_with(self) -> None:
        """The helper is typed against PixProvider, which the fake implements."""
        provider: PixProvider = FakePixProvider()
        assert provider.provider_name == "fake"
