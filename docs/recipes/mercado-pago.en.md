---
description: "Mercado Pago without a framework: a Pix charge through the Orders API against the fake, the generated client, webhook verification and the order re-read."
---

# Mercado Pago

The package brings three things for Mercado Pago: the `MercadoPagoPixProvider` and `MercadoPagoCardProvider` adapters (over the Orders API, `/v1/orders`), the generated `MercadoPagoClient` and webhook verification.

No extra is needed.

## First charge

`FakeMercadoPagoOrdersAPI` answers `/v1/orders` in memory. The adapter running over it is the production one: only the transport changes.

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest, PixPayer
from tempest_integrations.payment.adapters import MercadoPagoPixProvider
from tempest_integrations.testing import FakeMercadoPagoOrdersAPI


async def main() -> None:
    """Run the example."""
    fake = FakeMercadoPagoOrdersAPI()
    async with fake.http_client() as http:
        provider = MercadoPagoPixProvider(http)
        request = PixChargeRequest(
            amount_cents=1990,
            reference="order-1042",
            payer=PixPayer(email="buyer@example.com"),
        )
        charge = await provider.create_pix_charge(request)
        print(charge.status, charge.amount_cents)  # pending 1990
        print(charge.br_code is not None)  # True
        print(charge.qr_code_base64 is not None)  # True

        again = await provider.create_pix_charge(request)
        print(again.provider_charge_id == charge.provider_charge_id)  # True

        fake.pay(charge.provider_charge_id)
        paid = await provider.get_pix_charge(charge.provider_charge_id)
        print(paid.status)  # paid


asyncio.run(main())
```

- `payer` is required here: without it, the fake answers `400`.
- Creation is idempotent on `reference`: the second call returns the same order. The same `reference` with another amount answers `409`.
- `fake.pay()` does what only the provider would: it marks the order paid.

In production, the `HTTPClient` carries the URL and the token:

```python
from tempest_common.http import HTTPClient
from tempest_integrations.payment.adapters import MercadoPagoPixProvider
from tempest_integrations.payment.mercado_pago import DEFAULT_BASE_URL

http = HTTPClient(
    base_url=DEFAULT_BASE_URL,
    default_headers={"Authorization": "Bearer <access token>"},
)
provider = MercadoPagoPixProvider(http)

print(DEFAULT_BASE_URL)  # https://api.mercadopago.com
```

There is no sandbox URL. The token is what separates test from production.

## The generated client

For what the contract does not cover, use `MercadoPagoClient`. It speaks the API's own names:

```python
import asyncio
from uuid import uuid4

from tempest_integrations.payment.mercado_pago import MercadoPagoClient, OrderRequest
from tempest_integrations.testing import FakeMercadoPagoOrdersAPI


async def main() -> None:
    """Run the example."""
    fake = FakeMercadoPagoOrdersAPI()
    body = OrderRequest.model_validate(
        {
            "type": "online",
            "processing_mode": "automatic",
            "total_amount": "19.90",
            "external_reference": "order-1042",
            "payer": {"email": "buyer@example.com"},
            "transactions": {
                "payments": [
                    {
                        "amount": "19.90",
                        "payment_method": {"id": "pix", "type": "bank_transfer"},
                    }
                ]
            },
        }
    )
    async with fake.http_client() as http:
        client = MercadoPagoClient(http)
        created = await client.create_order(body=body, x_idempotency_key=uuid4())
        assert created.id is not None
        order = await client.get_order(created.id)
    print(order.status, order.total_amount)  # action_required 19.90
    print(fake.calls[0])  # ('POST', '/v1/orders')


asyncio.run(main())
```

Version 0.1.0 of the client has 132 operations. The fake answers only the `/v1/orders` ones.

## Webhook

The notification carries no state you can trust: the signature covers `data.id`, `x-request-id` and `ts`, **not the body**. So verify, read the event and **re-read the order**:

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest, PixPayer
from tempest_integrations.payment.adapters import MercadoPagoPixProvider
from tempest_integrations.payment.mercado_pago import parse_event, verify_signature
from tempest_integrations.testing import FakeMercadoPagoOrdersAPI


async def main() -> None:
    """Run the example."""
    fake = FakeMercadoPagoOrdersAPI(webhook_secret="secret")
    async with fake.http_client() as http:
        provider = MercadoPagoPixProvider(http)
        charge = await provider.create_pix_charge(
            PixChargeRequest(
                amount_cents=1990,
                reference="order-1042",
                payer=PixPayer(email="buyer@example.com"),
            )
        )
        delivery = fake.pay(charge.provider_charge_id)

        data_id = delivery.query["data.id"]
        trusted = verify_signature(
            secret="secret",
            signature_header=delivery.headers.get("x-signature"),
            data_id=data_id,
            request_id=delivery.headers.get("x-request-id"),
        )
        print(trusted)  # True

        notification = parse_event(delivery.body, data_id=data_id)
        print(notification.topic)  # order

        reread = await provider.read_delivery(notification)
        event = provider.parse_webhook(reread)
    print(event.type, event.provider_event_name)  # charge_paid order.processed


asyncio.run(main())
```

- Verify **before** `parse_event`.
- `verify_signature` refuses deliveries more than 300 seconds away from the clock. `tolerance_seconds=None` turns the window off.
- An empty or blank secret and an absent header (`None`, which is what `headers.get` returns) give `False`.
- `data.id` enters the signature lowercased. The function does that; pass the value as it arrived.
- `read_delivery` issues the `GET` for the order. `parse_webhook` only accepts that result.

The HTTP route and the FastAPI dependency are in the `tempest-fastapi-sdk` recipes: [Mercado Pago](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/mercado-pago/) and [webhooks](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/mercado-pago-webhooks/).

## Declined card

A decline is a result, not an exception:

```python
import asyncio

from tempest_integrations.payment import CardChargeRequest, PixPayer
from tempest_integrations.payment.adapters import MercadoPagoCardProvider
from tempest_integrations.testing import FakeMercadoPagoOrdersAPI


async def main() -> None:
    """Run the example."""
    fake = FakeMercadoPagoOrdersAPI()
    fake.decline_next_card()
    async with fake.http_client() as http:
        cards = MercadoPagoCardProvider(http)
        charge = await cards.create_card_charge(
            CardChargeRequest(
                amount_cents=10000,
                reference="order-1043",
                card_token="token",
                payment_method_id="visa",
                payer=PixPayer(email="buyer@example.com"),
            )
        )
    print(charge.status, charge.status_detail)  # failed rejected_by_issuer


asyncio.run(main())
```

The card token is produced on the client, with the provider's public key. The card number never reaches your server.

## Where the client comes from

The client is generated from `vendor/mercadopago-openapi.yaml`, the document the provider publishes at `github.com/mercadopago/openapi`. The origin is the `SPEC_URL` constant in `scripts/regen_mercado_pago.py`: `https://raw.githubusercontent.com/mercadopago/openapi/main/spec3.yaml`.

```bash
make mercadopago-fetch
make mercadopago-regen
```

`mercadopago-fetch` downloads the document and regenerates. `mercadopago-regen` regenerates offline.

## Recap

- Charge through the adapters; `MercadoPagoClient` covers the rest of the API, except the Payments API (`/v1/payments`) and the in-store QR the provider marked deprecated.
- Test with `FakeMercadoPagoOrdersAPI`, with no credential and no network.
- On the webhook: verify, `parse_event`, `read_delivery`, `parse_webhook`.
- Before releasing an order, see [Pix with several providers](pix-providers.md).
