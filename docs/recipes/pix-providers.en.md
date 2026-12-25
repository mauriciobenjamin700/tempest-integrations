---
description: "One Pix contract for OpenPix and Mercado Pago: PixProvider, adapters, provider rollout, checked settlement, refunds and FakePixProvider."
---

# Pix with several providers

OpenPix and Mercado Pago name states, amounts and identifiers differently. If the service reads those names, switching providers rewrites the service. The `PixProvider` contract prevents that.

## The contract

`FakePixProvider` implements the contract in memory. It is the shortest way to see it:

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest, PixProvider
from tempest_integrations.testing import FakePixProvider


async def open_charge(provider: PixProvider) -> None:
    """Open one charge at whichever provider is given."""
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1042")
    )
    print(charge.provider, charge.status)  # fake pending
    print(charge.provider_charge_id)  # fake-1


asyncio.run(open_charge(FakePixProvider()))
```

`open_charge` takes a `PixProvider`, not a concrete class. That is what makes it portable.

`PixProvider` is a `Protocol`: one attribute (`provider_name`) and four methods (`create_pix_charge`, `get_pix_charge`, `cancel_pix_charge`, `parse_webhook`). Nothing is inherited.

- In goes `PixChargeRequest`: `amount_cents` (`int`), `reference` (your identifier), `description`, `expires_in`, `payer`.
- Out comes `PixCharge`: `provider_charge_id` (store it), `status` (`PaymentStatusEnum`), `provider_status` (raw), `br_code`, `raw`.

The QR comes in `qr_code_image_url` (OpenPix) or `qr_code_base64` (Mercado Pago). Read whichever exists.

## The adapters

The choice of provider lives in one place:

```python
from tempest_common.http import HTTPClient
from tempest_integrations.payment import PixProvider
from tempest_integrations.payment.adapters import (
    MercadoPagoPixProvider,
    OpenPixPixProvider,
)
from tempest_integrations.payment.mercado_pago import DEFAULT_BASE_URL
from tempest_integrations.payment.openpix import OpenPixClient, OpenPixEnvironmentEnum


def build(name: str, credential: str) -> PixProvider:
    """Build the configured provider."""
    if name == "openpix":
        http = HTTPClient(
            base_url=OpenPixEnvironmentEnum.SANDBOX.base_url,
            default_headers={"Authorization": credential},
        )
        return OpenPixPixProvider(OpenPixClient(http))
    http = HTTPClient(
        base_url=DEFAULT_BASE_URL,
        default_headers={"Authorization": f"Bearer {credential}"},
    )
    return MercadoPagoPixProvider(http)


print(build("openpix", "<AppID>").provider_name)  # openpix
print(build("mercado_pago", "<access token>").provider_name)  # mercado_pago
```

Both adapters send `reference` as the idempotency key of the create. Each one's details are in [OpenPix](openpix.md) and [Mercado Pago](mercado-pago.md).

!!! note "Cancelling at OpenPix returns little"
    OpenPix answers a cancellation with only id and status. The `PixCharge` comes back
    with an empty `reference` and `amount_cents` zero. Keep that data on your side.

## Switch providers gradually

`PixProviderRouter` sends a percentage of **new** charges to the candidate:

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest
from tempest_integrations.payment.routing import PixProviderRouter
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    old = FakePixProvider(provider_name="old")
    new = FakePixProvider(provider_name="new")
    router = PixProviderRouter(
        [old, new], primary="old", candidate="new", candidate_percent=30
    )
    for reference in ("order-1", "order-11"):
        charge = await router.create_pix_charge(
            PixChargeRequest(amount_cents=1990, reference=reference)
        )
        print(reference, router.bucket(reference), charge.provider)

    router.candidate_percent = 0
    stored = new.charges["new-1"]
    read = await router.get_pix_charge(stored.provider, stored.provider_charge_id)
    print(read.provider, read.reference)


asyncio.run(main())
```

```text
order-1 96 old
order-11 19 new
new order-11
```

The choice comes from a SHA-256 hash of `reference`: the same order always lands on the same side. The number is the slice, 0 to 99; below `candidate_percent` it goes to the candidate.

Reads, cancellations and refunds follow the **provider stored** with the charge, not the percentage. So `candidate_percent=0` stops new charges and still reads the old ones. Store `provider` next to `provider_charge_id`, and keep a provider registered while it has open charges.

## Try another provider when one fails

With `fallbacks`, a charge that fails at the chosen provider goes to the next one in the list. That happens only when the failure proves nothing was created, because two open charges for one order can both be paid:

```python
import asyncio

from tempest_integrations.errors import (
    PixCreateUnavailableError,
    PixCreateUncertainError,
)
from tempest_integrations.payment import PixChargeRequest, PixProviderRouter
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    first = FakePixProvider(provider_name="mercado_pago")
    second = FakePixProvider(provider_name="openpix")
    router = PixProviderRouter(
        [first, second], primary="mercado_pago", fallbacks=["openpix"]
    )

    first.fail_next(PixCreateUnavailableError.build("mercado_pago", "order-1"))
    charge = await router.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1")
    )
    print(charge.provider)  # openpix

    request = PixChargeRequest(amount_cents=1990, reference="order-2")
    first.fail_after_next_create(TimeoutError())
    try:
        await router.create_pix_charge(request)
    except PixCreateUncertainError as error:
        print(error.provider, error.reference)  # mercado_pago order-2
        same = router.provider_for(error.provider)
        found = await same.create_pix_charge(request)
        print(found.provider_charge_id)  # mercado_pago-1


asyncio.run(main())
```

In `order-2` the charge was created and the answer was lost. The router does not try the next one. Repeat the create **at the same provider**, with the same request: the `reference` makes it return the charge that exists.

| Failure | Error | The router |
| --- | --- | --- |
| No connection: `ConnectError`, `ConnectTimeout`, `PoolTimeout`, `ProxyError`, open circuit | `PixCreateUnavailableError` | tries the next |
| 401, 402, 403, 404, 405, 406, 410, 411, 414, 415, 431 | `PixCreateRejectedError` | tries the next |
| 400, 413, 422; a `reference` already used with other data at Mercado Pago | `PixCreateInvalidError` | stops: the data is wrong |
| `ReadTimeout`, connection cut after sending, 3xx, 408, 409, 423, 425, 429, 5xx, unreadable answer, any other exception | `PixCreateUncertainError` | stops: the charge may exist |

- If all fail without creating anything, `PixCreateExhaustedError` is raised. `failures` holds each provider's error, and the `__cause__` of each is the original exception.
- The retries of `HTTPClient` still apply at each provider. One uncertain attempt makes the whole create uncertain.
- The fallback comes after the percentage choice. The provider already tried is skipped.
- Without `fallbacks`, the provider's original exception surfaces, as before.
- A provider of your own takes part if its `create_pix_charge` raises these errors. Any other exception counts as uncertain.

`fallback_on_uncertain=True` tries the next one on an uncertain failure too. The customer may end up with two payable charges. The one returned lists in `maybe_open_at` the providers where another may be open. To close it, repeat the create at that provider and cancel the charge it returns.

!!! warning "Store the charge before anything else"
    Calling the router again for the same `reference` starts over at the chosen provider. If the first call created it at the fallback, the second may open another charge.

## Settlement: check before releasing

A webhook is a notice. What authorizes releasing the order is the provider answering now:

```python
import asyncio

from tempest_integrations.payment import PaymentStatusEnum, PixChargeRequest
from tempest_integrations.payment.settlement import confirm_pix_payment
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    provider = FakePixProvider()
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1042")
    )
    charge_id = charge.provider_charge_id

    before = await confirm_pix_payment(
        provider, charge_id, reference="order-1042", amount_cents=1990
    )
    print(before.outcome, before.paid)  # not_paid False

    provider.advance(charge_id, PaymentStatusEnum.PAID)
    after = await confirm_pix_payment(
        provider, charge_id, reference="order-1042", amount_cents=1990
    )
    print(after.outcome, after.paid)  # paid True

    other = await confirm_pix_payment(
        provider, charge_id, reference="order-1042", amount_cents=2990
    )
    print(other.outcome)  # amount_mismatch


asyncio.run(main())
```

`confirm_pix_payment` re-reads the charge and checks, in this order, reference, status and amount. Pass the `charge_id` **you** stored, not the one in the delivery.

If `get_pix_charge` raises, the exception propagates. No answer is not "not paid".

The function writes nothing. Marking the order released exactly once is your database's job.

## Refunds

Both adapters and the fake are also `PixRefundProvider`:

```python
import asyncio

from tempest_integrations.errors import PixRefundExceedsBalanceError
from tempest_integrations.payment import PaymentStatusEnum, PixChargeRequest
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    provider = FakePixProvider()
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1042")
    )
    charge_id = charge.provider_charge_id
    provider.advance(charge_id, PaymentStatusEnum.PAID)

    provider.fail_after_next_refund(TimeoutError())
    try:
        await provider.refund_pix_charge(charge_id, 500, refund_reference="ticket-7")
    except TimeoutError:
        print("lost answer")  # lost answer

    retried = await provider.refund_pix_charge(
        charge_id, 500, refund_reference="ticket-7"
    )
    print(retried.status, retried.refunded_cents)  # completed 500

    try:
        await provider.refund_pix_charge(charge_id, 5000, refund_reference="ticket-8")
    except PixRefundExceedsBalanceError as error:
        print(error.code)  # PIX_REFUND_EXCEEDS_BALANCE


asyncio.run(main())
```

- `refund_reference` is the idempotency key: repeating it returns the refund that already exists.
- `amount_cents=None` refunds what is left.
- More than what is left raises `PixRefundExceedsBalanceError`. The same reference with another amount raises `PixRefundReferenceConflictError`.

The FastAPI router, the order models and the table belong to the service: see the [SDK](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/pix-protocol/).

## Recap

- The service depends on `PixProvider`; the adapter is chosen in one place.
- `PixProviderRouter` migrates by percentage and reads where the charge was born.
- `fallbacks` tries another provider only when nothing was created at the previous one.
- `confirm_pix_payment` before releasing any order.
- `FakePixProvider` tests the flow with no network.
