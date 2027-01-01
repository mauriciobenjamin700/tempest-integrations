---
description: "Clientes tipados e async de provedores de terceiros, sem framework web: pagamento, mensagem, assinatura, lugares, scraping, social e storage."
---

# tempest-integrations

**Clientes tipados e async de provedores de terceiros, sem framework web.**

Este pacote fala com a API dos outros: cobra um Pix, manda uma mensagem, lê uma
assinatura. Ele não importa FastAPI, Starlette nem SQLAlchemy, então serve no
FastAPI, no Django ou num script.

## O menor exemplo

Ele cobra um pedido por Pix, usando o dublê em memória. Sem conta, sem
credencial, sem rede:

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

Três coisas aconteceram:

1. `charge_order` recebe um `PixProvider`, o contrato comum. Ela não sabe qual
   provedor está do outro lado.
2. O `FakePixProvider` cumpre o contrato e guarda a cobrança em memória.
3. `advance` faz o papel do pagador: a cobrança passa de `pending` para `paid`.

Em produção, você passa um adaptador de
[`tempest_integrations.payment.adapters`](reference/payment.md) no lugar do
dublê. `charge_order` não muda.

## Os provedores

| Domínio | Provedor | Módulo em `tempest_integrations` | Extra |
| --- | --- | --- | --- |
| Pagamento | [Mercado Pago](recipes/mercado-pago.md) | `payment.mercado_pago` | nenhum |
| Pagamento | [OpenPix / Woovi](recipes/openpix.md) | `payment.openpix` | `openpix`, para verificar o webhook |
| Pagamento | [Stripe](recipes/stripe.md) | `payment.stripe` | nenhum |
| Mensagem | [zap (gateway de WhatsApp)](recipes/zap.md) | `messaging.zap`, `messaging.zap_ws` | `zap-ws`, só para o `zap_ws` |
| Mensagem | [WhatsApp: Evolution API, Cloud API e zap-api](recipes/whatsapp-providers.md) | `messaging.whatsapp` | nenhum |
| Identidade | [Keycloak](recipes/keycloak.md) | `identity.keycloak` | nenhum |
| Assinatura | [RevenueCat](recipes/revenuecat.md) | `subscriptions.revenuecat` | nenhum |
| Lugares | [Google Places](recipes/places.md) | `places.google_places` | `places` |
| Lugares | [gmaps-scraper](recipes/places.md) | `places.gmaps_scraper` | `places` |
| Scraping | [Apify](recipes/apify.md) | `scraping.apify` | nenhum |
| Social | [Instagram](recipes/instagram.md) | `social.instagram` | nenhum |
| Social | [LinkedIn](recipes/linkedin.md) | `social.linkedin` | nenhum |
| Storage | [Google Drive](recipes/google-drive.md) | `storage.google_drive` | `google-drive`, para autenticar com service account |

Cada nome leva à receita. Os dublês ficam em `tempest_integrations.testing`
([receita](recipes/testing.md)), e trocar de provedor de Pix sem mudar o
serviço está em [Pix com vários provedores](recipes/pix-providers.md). O mesmo
vale para o WhatsApp em
[WhatsApp com vários provedores](recipes/whatsapp-providers.md).

## O que não está aqui

Routers, dependências `Depends` e tabelas sobre esses clientes ficam no
[`tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/).
Se você já usa o SDK, veja [o que muda de lugar](from-sdk.md).

## Recapitulando

- Um subpacote por domínio, um módulo por provedor.
- Nenhum framework web vem junto.
- Comece pela [instalação](installation.md).
