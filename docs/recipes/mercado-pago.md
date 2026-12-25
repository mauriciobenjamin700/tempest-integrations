---
description: "Mercado Pago sem framework: cobrança Pix pela Orders API contra o dublê, cliente gerado, verificação do webhook e releitura da order."
---

# Mercado Pago

O pacote traz três coisas para o Mercado Pago: os adapters `MercadoPagoPixProvider` e `MercadoPagoCardProvider` (sobre a Orders API, `/v1/orders`), o cliente gerado `MercadoPagoClient` e a verificação do webhook.

Nenhum extra é necessário.

## Primeira cobrança

`FakeMercadoPagoOrdersAPI` responde `/v1/orders` em memória. O adapter que roda sobre ele é o de produção: só o transporte muda.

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

- `payer` é necessário aqui: sem ele, o dublê responde `400`.
- A criação é idempotente por `reference`: a segunda chamada devolve a mesma order. A mesma `reference` com outro valor responde `409`.
- `fake.pay()` é o que só o provedor faria: marca a order como paga.

Em produção, o `HTTPClient` leva a URL e o token:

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

Não há URL de sandbox. Quem separa teste de produção é o token.

## O cliente gerado

Para o que o contrato não cobre, use o `MercadoPagoClient`. Ele fala com os mesmos nomes da API:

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

Na versão 0.1.0 o cliente tem 132 operações. O dublê responde só as de `/v1/orders`.

## Webhook

A notificação não traz estado confiável: a assinatura cobre `data.id`, `x-request-id` e `ts`, **não o corpo**. Então verifique, leia o evento e **releia a order**:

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

- Verifique **antes** de `parse_event`.
- `verify_signature` recusa entregas com mais de 300 segundos de diferença do relógio. `tolerance_seconds=None` desliga a janela.
- Segredo vazio ou em branco e header ausente (`None`, o que `headers.get` devolve) dão `False`.
- O `data.id` entra na assinatura em minúsculas. A função faz isso; passe o valor como chegou.
- `read_delivery` faz o `GET` da order. `parse_webhook` só aceita esse resultado.

A rota HTTP e a `Depends` de FastAPI estão nas receitas do `tempest-fastapi-sdk`: [Mercado Pago](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/mercado-pago/) e [webhooks](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/mercado-pago-webhooks/).

## Cartão recusado

Recusa é resultado, não exceção:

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

O token do cartão é gerado no cliente, com a chave pública do provedor. O número do cartão não passa pelo seu servidor.

## De onde vem o cliente

O cliente é gerado de `vendor/mercadopago-openapi.yaml`, o documento que o provedor publica em `github.com/mercadopago/openapi`. A origem é a constante `SPEC_URL` de `scripts/regen_mercado_pago.py`: `https://raw.githubusercontent.com/mercadopago/openapi/main/spec3.yaml`.

```bash
make mercadopago-fetch
make mercadopago-regen
```

`mercadopago-fetch` baixa o documento e regenera. `mercadopago-regen` regenera sem rede.

## Recapitulando

- Cobre pelos adapters; o `MercadoPagoClient` cobre o resto da API, exceto a Payments API (`/v1/payments`) e o QR presencial que o provedor marcou como depreciado.
- Teste com `FakeMercadoPagoOrdersAPI`, sem credencial e sem rede.
- No webhook: verificar, `parse_event`, `read_delivery`, `parse_webhook`.
- Antes de liberar um pedido, veja [Pix com vários provedores](pix-providers.md).
