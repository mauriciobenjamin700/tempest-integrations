---
description: "Charge over Pix through OpenPix (Woovi) without a framework: generated client, charge creation, webhook signature verification and event reading."
---

# OpenPix

OpenPix (Woovi) is a Pix provider. The package carries the full client of its API, generated from the OpenAPI document, plus webhook verification.

Signature verification uses `cryptography`, installed by the `openpix` extra:

```bash
uv add "tempest-integrations[openpix]"
```

## Create a charge

`OpenPixClient` takes an already configured `HTTPClient`: the environment URL and the AppID in the `Authorization` header.

The example uses `httpx.MockTransport` instead of the network. To call OpenPix for real, remove `transport`.

```python
import asyncio

import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.payment.openpix import (
    ChargePayload,
    OpenPixClient,
    OpenPixEnvironmentEnum,
)


def answer(request: httpx.Request) -> httpx.Response:
    """Play the provider for one request."""
    print(request.method, request.url.path)  # POST /api/v1/charge
    print(request.url.params["return_existing"])  # true
    return httpx.Response(
        200,
        json={
            "charge": {
                "correlationID": "order-1042",
                "value": 1990,
                "status": "ACTIVE",
                "brCode": "000201-example",
            }
        },
    )


async def main() -> None:
    """Run the example."""
    async with HTTPClient(
        base_url=OpenPixEnvironmentEnum.SANDBOX.base_url,
        default_headers={"Authorization": "<AppID>"},
        transport=httpx.MockTransport(answer),
    ) as http:
        client = OpenPixClient(http)
        created = await client.create_charge(
            body=ChargePayload(correlation_id="order-1042", value=1990),
            return_existing=True,
        )
    assert created.charge is not None
    print(created.charge.status, created.charge.value)  # ACTIVE 1990
    print(created.charge.br_code)  # 000201-example


asyncio.run(main())
```

- `value` is in **cents**, as an `int`.
- `correlation_id` is your identifier for the charge.
- `return_existing=True` sends `?return_existing=true`. The specification describes the parameter as what makes creation idempotent by `correlationID`. The package tests the outgoing request; repeating it against the sandbox has not been measured.

`OpenPixEnvironmentEnum` has `SANDBOX` and `PRODUCTION`. They are different domains, so they live in an enum.

## Money

```python
from decimal import Decimal

from tempest_integrations.payment.openpix import (
    cents_to_reais,
    reais_to_cents,
    to_cents,
)

print(reais_to_cents("19.90"))  # 1990
print(cents_to_reais(1990) == Decimal("19.90"))  # True
print(to_cents(1990.0))  # 1990
```

`to_cents` narrows a value that is **already** in cents, and refuses a fraction. `reais_to_cents` converts reais.

## Verify the webhook

OpenPix signs the **raw body** with RSA and sends the base64 signature in the `x-webhook-signature` header (`OPENPIX_WEBHOOK_SIGNATURE_HEADER`). With no argument, `webhook_verifier()` uses the public key OpenPix publishes.

To run here without their private key, the example generates its own pair and passes `public_key_pem`:

```python
import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from tempest_integrations.payment.openpix import parse_event, webhook_verifier

private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public_pem: bytes = private_key.public_key().public_bytes(
    serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo,
)
body: bytes = (
    b'{"event": "OPENPIX:CHARGE_COMPLETED",'
    b' "charge": {"correlationID": "order-1042", "value": 1990,'
    b' "status": "COMPLETED"}}'
)
signature: str = base64.b64encode(
    private_key.sign(body, padding.PKCS1v15(), hashes.SHA256())
).decode()

verifier = webhook_verifier(public_key_pem=public_pem)
print(verifier.verify(body, signature))  # True
print(verifier.verify(body + b" ", signature))  # False
print(verifier.verify(body, None))  # False

delivery = parse_event(body)
print(delivery.event_name)  # OPENPIX:CHARGE_COMPLETED
print(delivery.payload["charge"]["correlationID"])  # order-1042
```

Always verify the bytes you received. Re-serializing the JSON changes the bytes and the signature stops matching. An absent header (`None`, which is what `headers.get` returns) is `False`.

`parse_event` only decodes: call it **after** `verify`. An unknown event name does not fail. It stays in `event_name`, and `event` is `None`.

!!! warning "The signature does not authorize releasing the order"
    The key OpenPix publishes is RSA-1024, and the signature carries no timestamp.
    Before releasing, re-read the charge with `confirm_pix_payment`, in [Pix with several providers](pix-providers.md).

## Read the event

To keep OpenPix names out of your service, translate the event into the common contract:

```python
import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.payment.adapters import OpenPixPixProvider
from tempest_integrations.payment.openpix import OpenPixClient, parse_event

body: bytes = (
    b'{"event": "OPENPIX:CHARGE_COMPLETED",'
    b' "charge": {"correlationID": "order-1042", "value": 1990,'
    b' "status": "COMPLETED"}}'
)
provider = OpenPixPixProvider(
    OpenPixClient(
        HTTPClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    )
)
event = provider.parse_webhook(parse_event(body))

print(event.type)  # charge_paid
assert event.charge is not None
print(event.charge.status, event.charge.amount_cents)  # paid 1990
print(event.charge.reference)  # order-1042
```

`parse_webhook` refuses a raw `dict`: it only accepts what `parse_event` returned.

A settlement whose `pix.value` is below the charge amount becomes `unknown`, both on the event and on the charge.

The webhook HTTP route is not part of this package. The FastAPI router and dependency are in the [`tempest-fastapi-sdk` recipe](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/openpix/).

## Where the client comes from

`client.py` and `schemas.py` are generated from `vendor/openpix-openapi.json`. The origin is the `SPEC_URL` constant in `scripts/regen_openpix.py`: `https://api.woovi.com/api/openapi.json`. Version 0.1.0 has 125 operations.

```bash
make openpix-fetch
make openpix-regen
```

`openpix-fetch` downloads the document and regenerates. `openpix-regen` regenerates offline. `make openpix-diff` compares the stored document with the published one.

## Recap

- `OpenPixClient` over an `HTTPClient` holding the AppID; amounts in cents.
- Verify the raw body before `parse_event`.
- `OpenPixPixProvider.parse_webhook` translates the event into the common contract.
- Re-read the charge before releasing the order.
