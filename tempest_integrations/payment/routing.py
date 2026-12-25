"""Run two Pix providers side by side while moving from one to the other.

Switching a payment provider in one deploy is a bet on everything the
sandbox did not show. The safer move is a rollout: new charges go to the
new provider for a slice of orders, every charge already open keeps being
read and cancelled where it was created, and the slice grows — or drops to
zero — without a deploy.

Two things make that harder than picking a provider per request:

* **A charge belongs to the provider that created it.** Reading it from the
  other one is a 404 at best. So reads and cancellations are routed by the
  provider name the service stored next to the charge id
  (:attr:`PixCharge.provider`), never by the rollout percentage, which may
  have changed since the charge was created.
* **The same order must land on the same provider every time.** A service
  that retries opening a charge for one order — after a timeout, say —
  should not open it once at each provider. The slice is therefore a
  deterministic function of :attr:`PixChargeRequest.reference`, not a coin
  flip.

With ``fallbacks``, a create that fails at the chosen provider goes to the next
one, but only when the failure proves that no charge was created. Two open
charges for one order can both be paid. What each failure proves:

===============================================  ===========================
Failure of the create                            What the router does
===============================================  ===========================
``ConnectError``, ``ConnectTimeout``,            Tries the next: the request
``PoolTimeout``, ``ProxyError``,                 never left
``UnsupportedProtocol``, ``CircuitOpenError``    (``PixCreateUnavailable``)
401, 402, 403, 404, 405, 406, 410, 411, 414,     Tries the next: refused
415, 431                                         (``PixCreateRejected``)
400, 413, 422, a value refused before sending,   Stops: the data is wrong
Mercado Pago ``idempotency_key_already_used``    (``PixCreateInvalid``)
``ReadTimeout``, ``WriteTimeout``,               Stops: the charge may exist
``ReadError``, ``WriteError``,                   (``PixCreateUncertain``)
``RemoteProtocolError``, 3xx, 408, 409, 423,
425, 429, 5xx, a 2xx that cannot be read, any
other exception
===============================================  ===========================

One uncertain attempt makes the whole create uncertain, even when a later
attempt of the same call was refused.

The classification is each adapter's ``create_pix_charge_classified``. A
provider without that method is asked through ``create_pix_charge``, and only
the :class:`~tempest_integrations.errors.PixCreateError` it raises itself is
believed: the router cannot know how many requests are behind another
exception.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import cast

from tempest_integrations.errors import (
    PixCreateError,
    PixCreateExhaustedError,
    PixCreateRejectedError,
    PixCreateUnavailableError,
    PixCreateUncertainError,
)
from tempest_integrations.payment.base import (
    PixCharge,
    PixChargeRequest,
    PixProvider,
    PixRefund,
    PixRefundProvider,
)

_logger: logging.Logger = logging.getLogger(__name__)

BUCKETS: int = 100
"""How many slices :meth:`PixProviderRouter.bucket` divides references into."""


class PixProviderRouter:
    """Send a percentage of new charges to a candidate provider.

    Not itself a :class:`PixProvider`: the contract's ``get_pix_charge``
    takes only a charge id, and an id alone does not say which provider to
    ask. The router takes the stored provider name alongside it instead.

    Attributes:
        primary (str): The provider that takes every charge outside the
            candidate's slice.
        candidate (str | None): The provider being rolled out, or ``None``.
        candidate_percent (int): Share of new charges, 0 to 100, that go to
            :attr:`candidate`.
        fallbacks (tuple[str, ...]): Providers tried, in order, when the
            chosen one provably created nothing. Empty: none is.
        fallback_on_uncertain (bool): Whether to go on after a failure that
            may have created the charge.
    """

    def __init__(
        self,
        providers: Mapping[str, PixProvider] | Sequence[PixProvider],
        *,
        primary: str,
        candidate: str | None = None,
        candidate_percent: int = 0,
        fallbacks: Sequence[str] = (),
        fallback_on_uncertain: bool = False,
    ) -> None:
        """Register the providers and the rollout.

        Args:
            providers (Mapping[str, PixProvider] | Sequence[PixProvider]): Every
                provider a stored charge may belong to — including one that
                no longer takes new charges, so its open charges can still
                be read and cancelled. A sequence is keyed by each provider's
                ``provider_name``; a mapping must use the same keys.
            primary (str): Name of the provider that takes new charges
                outside the candidate's slice.
            candidate (str | None): Name of the provider being rolled out.
            candidate_percent (int): Share of new charges, 0 to 100, sent
                to ``candidate``. ``0`` is the kill switch: nothing new goes
                there, and what is already there is still served.
            fallbacks (Sequence[str]): Names of the providers to try, in
                order, when the chosen one fails without creating the charge.
                The chosen one is skipped, so the same list serves the
                primary and the candidate.
            fallback_on_uncertain (bool): Try the next provider even when the
                charge may exist at the previous one. The customer may then
                hold two payable charges; the one returned names the others
                in :attr:`PixCharge.maybe_open_at`.

        Raises:
            ValueError: If a mapping key differs from its provider's
                ``provider_name``, ``primary`` or ``candidate`` is not
                registered, or ``candidate_percent`` is outside 0..100 or
                non-zero without a candidate. If a fallback is not
                registered, is repeated, or can never be used; or if
                ``fallback_on_uncertain`` is set without ``fallbacks``.
        """
        registry: dict[str, PixProvider] = {}
        if isinstance(providers, Mapping):
            for name, provider in providers.items():
                if name != provider.provider_name:
                    raise ValueError(
                        f"provider registered as {name!r} reports provider_name "
                        f"{provider.provider_name!r}; stored charges carry the "
                        "latter, so the two must match"
                    )
                registry[name] = provider
        else:
            registry = {provider.provider_name: provider for provider in providers}
        if primary not in registry:
            raise ValueError(f"primary provider {primary!r} is not registered")
        if candidate is not None and candidate not in registry:
            raise ValueError(f"candidate provider {candidate!r} is not registered")
        if not 0 <= candidate_percent <= BUCKETS:
            raise ValueError(
                f"candidate_percent must be between 0 and 100: {candidate_percent!r}"
            )
        if candidate is None and candidate_percent:
            raise ValueError("candidate_percent is set but no candidate is named")
        for name in fallbacks:
            if name not in registry:
                raise ValueError(f"fallback provider {name!r} is not registered")
        if len(set(fallbacks)) != len(fallbacks):
            raise ValueError(f"a fallback provider is listed twice: {fallbacks!r}")
        if candidate is None and set(fallbacks) == {primary}:
            raise ValueError("fallbacks names only the primary provider")
        if fallback_on_uncertain and not fallbacks:
            raise ValueError("fallback_on_uncertain is set but fallbacks is empty")
        self._providers: dict[str, PixProvider] = registry
        self.primary: str = primary
        self.candidate: str | None = candidate
        self.candidate_percent: int = candidate_percent
        self.fallbacks: tuple[str, ...] = tuple(fallbacks)
        self.fallback_on_uncertain: bool = fallback_on_uncertain

    @staticmethod
    def bucket(reference: str) -> int:
        """Place a reference in one of :data:`BUCKETS` stable slices.

        Args:
            reference (str): The service's identifier for the charge.

        Returns:
            int: A slice in ``0..99``, the same for the same reference on
            every process and every run. SHA-256 rather than ``hash()``,
            which Python salts per process.
        """
        digest = hashlib.sha256(reference.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big") % BUCKETS

    def select(self, request: PixChargeRequest) -> PixProvider:
        """Pick the provider that should create this charge.

        Args:
            request (PixChargeRequest): The charge about to be created.

        Returns:
            PixProvider: The candidate when the reference falls in its
            slice, the primary otherwise. Raising the percentage only adds
            references to the candidate's slice; a reference already there
            stays there.
        """
        if (
            self.candidate is not None
            and self.bucket(request.reference) < self.candidate_percent
        ):
            return self._providers[self.candidate]
        return self._providers[self.primary]

    def provider_for(self, provider_name: str) -> PixProvider:
        """Return the provider a stored charge belongs to.

        Args:
            provider_name (str): The :attr:`PixCharge.provider` the service
                stored when the charge was created.

        Returns:
            PixProvider: That provider.

        Raises:
            KeyError: If no provider with that name is registered. A stored
                charge from a provider the router no longer knows cannot be
                read or cancelled, and saying so beats asking another
                provider about an id it never issued.
        """
        try:
            return self._providers[provider_name]
        except KeyError:
            raise KeyError(
                f"no provider registered as {provider_name!r}; keep a provider "
                "registered while it still has open charges"
            ) from None

    async def create_pix_charge(self, request: PixChargeRequest) -> PixCharge:
        """Create the charge at the provider :meth:`select` picks.

        Without ``fallbacks``, whatever that provider raises surfaces as it
        is. With them, the module docstring says when the next one is tried.

        Store the charge before anything else. Calling again for the same
        reference starts over at the chosen provider, which may open a second
        charge there. After a ``PixCreateUncertainError``, repeat at the same
        provider: ``provider_for(error.provider).create_pix_charge(request)``.

        Args:
            request (PixChargeRequest): What to charge.

        Returns:
            PixCharge: The created charge. Store its ``provider`` next to
            its ``provider_charge_id``: reads and cancellations are routed
            by it.

        Raises:
            PixCreateUncertainError: If the charge may exist at
                ``error.provider``.
            PixCreateInvalidError: If a provider refused the data.
            PixCreateExhaustedError: If every provider failed and none
                created the charge.
        """
        chosen = self.select(request)
        if not self.fallbacks:
            return await chosen.create_pix_charge(request)
        names = list(dict.fromkeys((chosen.provider_name, *self.fallbacks)))
        failures: list[PixCreateError] = []
        uncertain: list[PixCreateUncertainError] = []
        for name in names:
            try:
                charge = await self._create_at(self.provider_for(name), request)
            except PixCreateError as error:
                failure = error
            else:
                if not uncertain:
                    return charge
                return charge.model_copy(
                    update={"maybe_open_at": [error.provider for error in uncertain]}
                )
            failures.append(failure)
            if isinstance(failure, PixCreateUncertainError):
                uncertain.append(failure)
                goes_on = self.fallback_on_uncertain
            else:
                goes_on = isinstance(
                    failure, (PixCreateRejectedError, PixCreateUnavailableError)
                )
            _logger.warning(
                "Pix create for %r failed at %s: %s (upstream status %s)",
                request.reference,
                name,
                failure.code,
                failure.upstream_status,
            )
            if not goes_on:
                break
        else:
            if not uncertain:
                raise PixCreateExhaustedError.from_failures(
                    tuple(failures)
                ) from ExceptionGroup("every Pix provider failed", failures)
        final = uncertain[0] if uncertain else failures[-1]
        final.failures = tuple(failures)
        raise final

    @staticmethod
    async def _create_at(provider: PixProvider, request: PixChargeRequest) -> PixCharge:
        """Create at one provider, with every failure a ``PixCreateError``.

        Args:
            provider (PixProvider): The provider.
            request (PixChargeRequest): What to charge.

        Returns:
            PixCharge: The created charge.

        Raises:
            PixCreateError: What the provider says the failure proves;
                ``PixCreateUncertainError`` for any other exception.
        """
        create = cast(
            Callable[[PixChargeRequest], Awaitable[PixCharge]],
            getattr(
                provider, "create_pix_charge_classified", provider.create_pix_charge
            ),
        )
        try:
            return await create(request)
        except PixCreateError:
            raise
        except Exception as error:
            raise PixCreateUncertainError.build(
                provider.provider_name, request.reference
            ) from error

    async def get_pix_charge(self, provider_name: str, charge_id: str) -> PixCharge:
        """Read a stored charge from the provider that created it.

        Args:
            provider_name (str): The stored :attr:`PixCharge.provider`.
            charge_id (str): The stored :attr:`PixCharge.provider_charge_id`.

        Returns:
            PixCharge: The charge as that provider reports it.
        """
        return await self.provider_for(provider_name).get_pix_charge(charge_id)

    async def cancel_pix_charge(self, provider_name: str, charge_id: str) -> PixCharge:
        """Cancel a stored charge at the provider that created it.

        Args:
            provider_name (str): The stored :attr:`PixCharge.provider`.
            charge_id (str): The stored :attr:`PixCharge.provider_charge_id`.

        Returns:
            PixCharge: The charge after cancellation.
        """
        return await self.provider_for(provider_name).cancel_pix_charge(charge_id)

    def refund_provider_for(self, provider_name: str) -> PixRefundProvider:
        """Return the provider a stored charge belongs to, as a refunder.

        Args:
            provider_name (str): The stored :attr:`PixCharge.provider`.

        Returns:
            PixRefundProvider: That provider.

        Raises:
            KeyError: If no provider with that name is registered.
            TypeError: If the provider has no ``refund_pix_charge`` or no
                ``get_refunded_cents``. ``PixRefundProvider`` is not
                ``runtime_checkable`` (see :class:`PixProvider`), so the
                check is on the two names, at the call that needs them,
                instead of an ``AttributeError`` halfway through a refund.
        """
        provider = self.provider_for(provider_name)
        missing = [
            name
            for name in ("refund_pix_charge", "get_refunded_cents")
            if not callable(getattr(provider, name, None))
        ]
        if missing:
            raise TypeError(
                f"provider {provider_name!r} cannot refund: it has no "
                f"{', '.join(missing)} (PixRefundProvider)"
            )
        return cast(PixRefundProvider, provider)

    async def refund_pix_charge(
        self,
        provider_name: str,
        charge_id: str,
        amount_cents: int | None = None,
        *,
        refund_reference: str,
    ) -> PixRefund:
        """Refund a stored charge at the provider that created it.

        Args:
            provider_name (str): The stored :attr:`PixCharge.provider`.
            charge_id (str): The stored :attr:`PixCharge.provider_charge_id`.
            amount_cents (int | None): How much to refund; ``None`` refunds
                what is left.
            refund_reference (str): The refund's idempotency key.

        Returns:
            PixRefund: The refund, or the existing one for that reference.

        Raises:
            KeyError: If no provider with that name is registered.
            TypeError: If that provider cannot refund.
        """
        return await self.refund_provider_for(provider_name).refund_pix_charge(
            charge_id, amount_cents, refund_reference=refund_reference
        )

    async def get_refunded_cents(self, provider_name: str, charge_id: str) -> int:
        """Answer how much of a stored charge has been refunded.

        Args:
            provider_name (str): The stored :attr:`PixCharge.provider`.
            charge_id (str): The stored :attr:`PixCharge.provider_charge_id`.

        Returns:
            int: The total, as :meth:`PixRefundProvider.get_refunded_cents`
            counts it.

        Raises:
            KeyError: If no provider with that name is registered.
            TypeError: If that provider cannot refund.
        """
        return await self.refund_provider_for(provider_name).get_refunded_cents(
            charge_id
        )


__all__: list[str] = ["BUCKETS", "PixProviderRouter"]
