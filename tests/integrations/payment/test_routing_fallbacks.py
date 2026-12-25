"""``PixProviderRouter(fallbacks=...)``: who is tried next, and when nobody is.

The rule under test: the next provider is tried only when the previous one
provably created nothing. Two charges open for one order can both be paid.
"""

from __future__ import annotations

import asyncio
import logging

import pytest

from tempest_integrations.errors import (
    PixCreateError,
    PixCreateExhaustedError,
    PixCreateInvalidError,
    PixCreateRejectedError,
    PixCreateUnavailableError,
    PixCreateUncertainError,
)
from tempest_integrations.payment import PixChargeRequest, PixProviderRouter
from tempest_integrations.testing import FakePixProvider

REQUEST: PixChargeRequest = PixChargeRequest(amount_cents=100, reference="order-1")
DEFINITIVE: list[type[PixCreateError]] = [
    PixCreateRejectedError,
    PixCreateUnavailableError,
]


def _fakes(*names: str) -> list[FakePixProvider]:
    return [FakePixProvider(provider_name=name) for name in names]


def _error(kind: type[PixCreateError], provider: str) -> PixCreateError:
    return kind.build(provider, "order-1")


@pytest.mark.parametrize("kind", DEFINITIVE)
async def test_the_next_provider_takes_the_charge(kind: type[PixCreateError]) -> None:
    a, b = _fakes("a", "b")
    a.fail_next(_error(kind, "a"))
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    charge = await router.create_pix_charge(REQUEST)
    assert charge.provider == "b"
    assert charge.maybe_open_at == []
    read = await router.get_pix_charge(charge.provider, charge.provider_charge_id)
    assert read == charge


async def test_a_healthy_primary_never_reaches_the_fallback() -> None:
    a, b = _fakes("a", "b")
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    assert (await router.create_pix_charge(REQUEST)).provider == "a"
    assert b.calls == []


async def test_without_fallbacks_the_original_error_surfaces() -> None:
    a, b = _fakes("a", "b")
    boom = TimeoutError()
    a.fail_next(boom)
    router = PixProviderRouter([a, b], primary="a")
    with pytest.raises(TimeoutError) as caught:
        await router.create_pix_charge(REQUEST)
    assert caught.value is boom
    assert b.calls == []


async def test_an_uncertain_failure_stops() -> None:
    a, b = _fakes("a", "b")
    a.fail_after_next_create(_error(PixCreateUncertainError, "a"))
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    with pytest.raises(PixCreateUncertainError) as caught:
        await router.create_pix_charge(REQUEST)
    assert (caught.value.provider, caught.value.reference) == ("a", "order-1")
    assert b.calls == []

    repeated = await router.provider_for("a").create_pix_charge(REQUEST)
    assert repeated.provider_charge_id == "a-1"
    assert len(a.charges) == 1


async def test_an_unknown_exception_is_uncertain_and_keeps_its_cause() -> None:
    a, b = _fakes("a", "b")
    boom = TimeoutError()
    a.fail_after_next_create(boom)
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    with pytest.raises(PixCreateUncertainError) as caught:
        await router.create_pix_charge(REQUEST)
    assert caught.value.__cause__ is boom
    assert caught.value.failures == (caught.value,)
    assert b.calls == []


async def test_invalid_data_is_not_tried_elsewhere() -> None:
    a, b = _fakes("a", "b")
    a.fail_next(_error(PixCreateInvalidError, "a"))
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    with pytest.raises(PixCreateInvalidError):
        await router.create_pix_charge(REQUEST)
    assert b.calls == []


async def test_cancellation_is_not_a_failure_of_the_provider() -> None:
    a, b = _fakes("a", "b")
    a.fail_next(asyncio.CancelledError())
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    with pytest.raises(asyncio.CancelledError):
        await router.create_pix_charge(REQUEST)
    assert b.calls == []


async def test_all_failing_keeps_every_cause() -> None:
    providers = _fakes("a", "b", "c")
    errors = [
        _error(PixCreateUnavailableError, "a"),
        _error(PixCreateRejectedError, "b"),
        _error(PixCreateUnavailableError, "c"),
    ]
    for provider, error in zip(providers, errors, strict=True):
        provider.fail_next(error)
    router = PixProviderRouter(providers, primary="a", fallbacks=["b", "c"])
    with pytest.raises(PixCreateExhaustedError) as caught:
        await router.create_pix_charge(REQUEST)
    assert caught.value.failures == tuple(errors)
    assert caught.value.details["providers"] == ["a", "b", "c"]
    assert isinstance(caught.value.__cause__, ExceptionGroup)
    assert caught.value.__cause__.exceptions == tuple(errors)


async def test_the_error_that_stops_carries_the_ones_before_it() -> None:
    a, b, c = _fakes("a", "b", "c")
    first, second = (
        _error(PixCreateUnavailableError, "a"),
        _error(PixCreateUncertainError, "b"),
    )
    a.fail_next(first)
    b.fail_next(second)
    router = PixProviderRouter([a, b, c], primary="a", fallbacks=["b", "c"])
    with pytest.raises(PixCreateUncertainError) as caught:
        await router.create_pix_charge(REQUEST)
    assert caught.value is second
    assert caught.value.failures == (first, second)
    assert c.calls == []


class TestFallbackOnUncertain:
    """The opt-in: keep trying, and say where a charge may be open."""

    async def test_the_charge_names_the_uncertain_provider(self) -> None:
        a, b = _fakes("a", "b")
        a.fail_after_next_create(TimeoutError())
        router = PixProviderRouter(
            [a, b], primary="a", fallbacks=["b"], fallback_on_uncertain=True
        )
        charge = await router.create_pix_charge(REQUEST)
        assert (charge.provider, charge.maybe_open_at) == ("b", ["a"])

    @pytest.mark.parametrize("last", [PixCreateUnavailableError, PixCreateInvalidError])
    async def test_a_total_failure_is_still_uncertain(
        self, last: type[PixCreateError]
    ) -> None:
        a, b = _fakes("a", "b")
        first, second = _error(PixCreateUncertainError, "a"), _error(last, "b")
        a.fail_next(first)
        b.fail_next(second)
        router = PixProviderRouter(
            [a, b], primary="a", fallbacks=["b"], fallback_on_uncertain=True
        )
        with pytest.raises(PixCreateUncertainError) as caught:
            await router.create_pix_charge(REQUEST)
        assert caught.value is first
        assert caught.value.failures == (first, second)


class TestWithACandidate:
    """The fallback comes after the percentage picked a provider."""

    async def test_the_candidate_falls_back_to_the_primary(self) -> None:
        a, b = _fakes("a", "b")
        b.fail_next(_error(PixCreateUnavailableError, "b"))
        router = PixProviderRouter(
            [a, b],
            primary="a",
            candidate="b",
            candidate_percent=100,
            fallbacks=["b", "a"],
        )
        assert (await router.create_pix_charge(REQUEST)).provider == "a"
        assert b.calls == ["create_pix_charge"]

    async def test_the_chosen_provider_is_not_tried_twice(self) -> None:
        a, b = _fakes("a", "b")
        for fake in (a, b):
            fake.fail_next(_error(PixCreateUnavailableError, fake.provider_name))
        router = PixProviderRouter(
            [a, b], primary="a", candidate="b", fallbacks=["a", "b"]
        )
        with pytest.raises(PixCreateExhaustedError):
            await router.create_pix_charge(REQUEST)
        assert (len(a.calls), len(b.calls)) == (1, 1)


@pytest.mark.parametrize(
    ("fallbacks", "uncertain", "match"),
    [
        (["x"], False, "not registered"),
        (["b", "b"], False, "twice"),
        (["a"], False, "only the primary"),
        ([], True, "fallback_on_uncertain"),
    ],
)
def test_a_wrong_configuration_is_refused(
    fallbacks: list[str], uncertain: bool, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        PixProviderRouter(
            _fakes("a", "b"),
            primary="a",
            fallbacks=fallbacks,
            fallback_on_uncertain=uncertain,
        )


async def test_a_fallback_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    a, b = _fakes("a", "b")
    a.fail_next(_error(PixCreateUnavailableError, "a"))
    router = PixProviderRouter([a, b], primary="a", fallbacks=["b"])
    with caplog.at_level(logging.WARNING, logger="tempest_integrations"):
        await router.create_pix_charge(REQUEST)
    assert "order-1" in caplog.text
    assert "PIX_CREATE_UNAVAILABLE" in caplog.text
