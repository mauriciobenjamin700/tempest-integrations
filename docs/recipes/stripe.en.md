---
description: "Stripe without a framework: async client with idempotency, form-encoded body, zero-decimal currencies, webhook verification and event reading."
---

# Stripe

An async client for payments, subscriptions and Checkout, with webhook verification. No extra is needed.

## First payment

`stripe_http_client` builds the `HTTPClient` with the key. The example uses `httpx.MockTransport` to show what goes on the wire; in production, remove `transport`.

```python
import asyncio
from decimal import Decimal
from urllib.parse import parse_qsl

import httpx
from tempest_integrations.payment.stripe import (
    StripeClient,
    stripe_http_client,
    to_minor_units,
)


def answer(request: httpx.Request) -> httpx.Response:
    """Play the provider for one request."""
    print(request.method, request.url.path)  # POST /v1/payment_intents
    for key, value in parse_qsl(request.content.decode()):
        print(key, value)
    print("Idempotency-Key" in request.headers)  # True
    print(request.headers["Stripe-Version"])  # 2026-07-29.dahlia
    return httpx.Response(
        200,
        json={
            "id": "pi_1",
            "object": "payment_intent",
            "status": "requires_payment_method",
        },
    )


async def main() -> None:
    """Run the example."""
    transport = httpx.MockTransport(answer)
    async with stripe_http_client("sk_test_example", transport=transport) as http:
        client = StripeClient(http)
        intent = await client.payment_intents.create(
            {
                "amount": to_minor_units(Decimal("199.90"), "brl"),
                "currency": "brl",
                "metadata": {"order_id": "1042"},
            }
        )
    print(intent.id, intent.status)  # pi_1 requires_payment_method


asyncio.run(main())
```

The loop prints the body that was sent:

```text
amount 19990
currency brl
metadata[order_id] 1042
```

The body went out **form-encoded**, the request carried an `Idempotency-Key` and the `Stripe-Version` header pinned the API version.

The client has `customers`, `payment_intents`, `refunds`, `products`, `prices`, `subscriptions`, `invoices`, `checkout_sessions` and `events`. Each has `create`, `retrieve`, `update`, `delete`, `list` and `auto_paginate`. Not every Stripe resource accepts every verb.

Every write carries an `Idempotency-Key`. On a `500`, the `HTTPClient` repeats the request with **the same** key. To repeat the call later, pass `idempotency_key=` yourself.

!!! warning "`client_secret` is a credential"
    It allows confirming that payment. Give it only to the owner of the order, never to a log.

## Form encoding

Stripe takes form data, not JSON. Nesting becomes brackets:

```python
from tempest_common.http import form_encode

encoded = form_encode(
    {
        "mode": "payment",
        "line_items": [{"price": "price_123", "quantity": 2}],
        "automatic_tax": {"enabled": True},
        "description": None,
    }
)
for key, value in encoded.items():
    print(key, value)
```

```text
mode payment
line_items[0][price] price_123
line_items[0][quantity] 2
automatic_tax[enabled] true
```

A boolean becomes `true`/`false`, and `None` is not sent.

## Currencies

Stripe charges in the currency's smallest unit, and not every currency has cents:

```python
from tempest_integrations.payment.stripe import from_minor_units, to_minor_units

print(to_minor_units("10.50", "brl"))  # 1050
print(to_minor_units("1050", "jpy"))  # 1050
print(to_minor_units("10.505", "bhd"))  # 10505
print(from_minor_units(1050, "jpy"))  # 1050
```

## Errors

```python
import asyncio

import httpx
from tempest_integrations.payment.stripe import (
    StripeClient,
    StripeError,
    stripe_http_client,
)


def decline(request: httpx.Request) -> httpx.Response:
    """Answer a declined card."""
    return httpx.Response(
        402,
        json={
            "error": {
                "type": "card_error",
                "code": "card_declined",
                "decline_code": "insufficient_funds",
                "message": "Your card has insufficient funds.",
            }
        },
    )


async def main() -> None:
    """Run the example."""
    transport = httpx.MockTransport(decline)
    async with stripe_http_client("sk_test_example", transport=transport) as http:
        try:
            await StripeClient(http).payment_intents.create({"amount": 1050})
        except StripeError as error:
            print(error.status_code, error.code)  # 402 card_declined
            print(error.decline_code)  # insufficient_funds


asyncio.run(main())
```

`StripeError` carries `error_type`, `code`, `param`, `decline_code` and `request_id`. A `200` with the wrong object (a `refund` where a `customer` was expected) raises the `StripeObjectMismatchError` subclass.

## Webhook

Stripe signs `"{timestamp}.{body}"`, not the body alone. `sign_payload` builds the header the way Stripe does, for tests:

```python
import time

from tempest_integrations.payment.stripe import (
    StripeEvent,
    parse_event,
    sign_payload,
    verify_signature,
)

body: bytes = (
    b'{"id": "evt_1", "type": "payment_intent.succeeded",'
    b' "data": {"object": {"id": "pi_1"}}}'
)
now = int(time.time())
header: str = sign_payload(body, "whsec_test", timestamp=now)

print(verify_signature(body, header, "whsec_test"))  # True
print(verify_signature(body, header, ""))  # False
print(verify_signature(body, None, "whsec_test"))  # False
print(verify_signature(body, header, "whsec_test", now=now + 301))  # False

delivery = parse_event(body)
print(delivery.event is StripeEvent.PAYMENT_INTENT_SUCCEEDED)  # True
print(delivery.event_id, delivery.data_object["id"])  # evt_1 pi_1
```

The header is `Stripe-Signature`. Deliveries more than 300 seconds off are refused. An empty or blank secret and an absent header (`None`, which is what `headers.get` returns) always give `False`.

Verify **before** `parse_event`. An unknown type leaves `event` as `None` and keeps the string in `event_type`. Use `event_id` to drop repeats, and re-read the object through the API before shipping goods.

The HTTP route and the FastAPI dependency are in the [`tempest-fastapi-sdk` recipe](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/stripe/).

## Where the client comes from

The client is **hand-written**; `scripts/regen_stripe.py` records why it is not generated. Only the `StripeEvent` enum is generated: 265 events at API version `2026-07-29.dahlia`.

The origin is the `SPEC_URL` constant of the same script: `https://raw.githubusercontent.com/stripe/openapi/master/openapi/spec3.yaml`. What the package uses from it lives in `vendor/stripe-api-facts.yaml`.

```bash
make stripe-fetch
make stripe-regen
```

## Recap

- `stripe_http_client` + `StripeClient`; the body goes out form-encoded.
- Amounts in the smallest unit: use `to_minor_units`.
- Verify the raw body, then `parse_event`.
- The signature does not tell the current state: re-read before releasing.
