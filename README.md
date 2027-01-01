# tempest-integrations

Typed async clients for third-party providers, without a web framework:
payments (OpenPix, Mercado Pago, Stripe), messaging (WhatsApp via Evolution API, the Cloud API or zap), identity
(Keycloak), subscriptions (RevenueCat), places (Google Places, gmaps-scraper),
scraping (Apify), social (Instagram, LinkedIn) and storage (Google Drive).

The package never imports FastAPI, Starlette, SQLAlchemy or
`tempest-fastapi-sdk`; `tests/test_no_framework_import_guard.py` imports every
module with those blocked. The FastAPI dependencies and routers over these
providers live in `tempest-fastapi-sdk`.

Documentation:
<https://mauriciobenjamin700.github.io/tempest-integrations/>

```bash
uv add tempest-integrations
```

Python 3.12 or newer. Some providers need an extra, as in
`uv add "tempest-integrations[openpix,places]"`:

| Extra | What it adds |
| --- | --- |
| `openpix` | `cryptography`, to verify the RSA webhook signature |
| `google-drive` | `cryptography` and `pyjwt`, for the service account token |
| `places` | `tempest-geo`, for the two places clients |
| `zap-ws` | `websockets`, for the event stream |
| `all` | every extra above |

WhatsApp has one contract, `messaging.whatsapp.WhatsAppProvider`, over Evolution
API, Meta's Cloud API and zap-api: see
[WhatsApp with several providers](https://mauriciobenjamin700.github.io/tempest-integrations/en/recipes/whatsapp-providers/).

A Pix charge against the in-memory fake, with no account and no network:

```python
import asyncio

from tempest_integrations.payment import (
    PaymentStatusEnum,
    PixCharge,
    PixChargeRequest,
    PixProvider,
)
from tempest_integrations.testing import FakePixProvider


async def charge_order(provider: PixProvider, order_id: str) -> PixCharge:
    """Issue the Pix charge of one order."""
    return await provider.create_pix_charge(
        PixChargeRequest(amount_cents=4990, reference=order_id)
    )


async def main() -> None:
    """Charge an order against the in-memory provider."""
    provider: FakePixProvider = FakePixProvider()
    charge: PixCharge = await charge_order(provider, "order-7")
    print(charge.status)  # pending

    provider.advance(charge.provider_charge_id, PaymentStatusEnum.PAID)
    paid: PixCharge = await provider.get_pix_charge(charge.provider_charge_id)
    print(paid.status)  # paid


asyncio.run(main())
```
