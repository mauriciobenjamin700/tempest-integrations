---
description: "Typed async clients for third-party providers, without a web framework: payments, messaging, subscriptions, places, scraping, social and storage."
---

# tempest-integrations

**Typed async clients for third-party providers, without a web framework.**

This package talks to other people's APIs: it charges a Pix, sends a message,
reads a subscription. It imports neither FastAPI, Starlette nor SQLAlchemy, so
it works in FastAPI, in Django or in a script.

## The smallest example

It charges an order over Pix, using the in-memory fake. No account, no
credential, no network:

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

Three things happened:

1. `charge_order` receives a `PixProvider`, the shared contract. It does not
   know which provider is on the other side.
2. `FakePixProvider` fulfils the contract and keeps the charge in memory.
3. `advance` plays the payer: the charge goes from `pending` to `paid`.

In production you pass an adapter from
[`tempest_integrations.payment.adapters`](reference/payment.md) instead of the
fake. `charge_order` does not change.

## The providers

| Domain | Provider | Module in `tempest_integrations` | Extra |
| --- | --- | --- | --- |
| Payment | [Mercado Pago](recipes/mercado-pago.md) | `payment.mercado_pago` | none |
| Payment | [OpenPix / Woovi](recipes/openpix.md) | `payment.openpix` | `openpix`, to verify the webhook |
| Payment | [Stripe](recipes/stripe.md) | `payment.stripe` | none |
| Messaging | [zap (WhatsApp gateway)](recipes/zap.md) | `messaging.zap`, `messaging.zap_ws` | `zap-ws`, only for `zap_ws` |
| Messaging | [WhatsApp: Evolution API, Cloud API and zap-api](recipes/whatsapp-providers.md) | `messaging.whatsapp` | none |
| Identity | [Keycloak](recipes/keycloak.md) | `identity.keycloak` | none |
| Subscriptions | [RevenueCat](recipes/revenuecat.md) | `subscriptions.revenuecat` | none |
| Places | [Google Places](recipes/places.md) | `places.google_places` | `places` |
| Places | [gmaps-scraper](recipes/places.md) | `places.gmaps_scraper` | `places` |
| Scraping | [Apify](recipes/apify.md) | `scraping.apify` | none |
| Social | [Instagram](recipes/instagram.md) | `social.instagram` | none |
| Social | [LinkedIn](recipes/linkedin.md) | `social.linkedin` | none |
| Storage | [Google Drive](recipes/google-drive.md) | `storage.google_drive` | `google-drive`, to authenticate with a service account |

Each name leads to its recipe. The fakes live in `tempest_integrations.testing`
([recipe](recipes/testing.md)), and switching Pix providers without changing
the service is in [Pix with several providers](recipes/pix-providers.md). The same
goes for WhatsApp in
[WhatsApp with several providers](recipes/whatsapp-providers.md).

## What is not here

Routers, `Depends` factories and tables over these clients live in
[`tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/).
If you already use the SDK, see [what moves](from-sdk.md).

## Recap

- One subpackage per domain, one module per provider.
- No web framework comes along.
- Start with [installation](installation.md).
