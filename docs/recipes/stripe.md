---
description: "Stripe sem framework: cliente async com idempotência, corpo form-encoded, moedas sem centavos, verificação do webhook e leitura do evento."
---

# Stripe

Cliente async para pagamentos, assinaturas e Checkout, com verificação de webhook. Nenhum extra é necessário.

## Primeiro pagamento

`stripe_http_client` monta o `HTTPClient` com a chave. O exemplo usa `httpx.MockTransport` para mostrar o que sai na rede; em produção, remova o `transport`.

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

O laço imprime o corpo que saiu:

```text
amount 19990
currency brl
metadata[order_id] 1042
```

O corpo saiu **form-encoded**, o request levou um `Idempotency-Key` e o header `Stripe-Version` fixou a versão da API.

O cliente tem `customers`, `payment_intents`, `refunds`, `products`, `prices`, `subscriptions`, `invoices`, `checkout_sessions` e `events`. Cada um tem `create`, `retrieve`, `update`, `delete`, `list` e `auto_paginate`. Nem todo recurso da Stripe aceita todos os verbos.

Toda escrita leva um `Idempotency-Key`. Num `500`, o `HTTPClient` repete o request com **a mesma** chave. Para repetir a chamada depois, passe `idempotency_key=` você mesmo.

!!! warning "`client_secret` é credencial"
    Ele permite confirmar aquele pagamento. Entregue só ao dono do pedido, nunca em log.

## Form encoding

A Stripe recebe form, não JSON. Aninhamento vira colchete:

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

Booleano vira `true`/`false`, e `None` não é enviado.

## Moedas

A Stripe cobra na menor unidade da moeda, e nem toda moeda tem centavos:

```python
from tempest_integrations.payment.stripe import from_minor_units, to_minor_units

print(to_minor_units("10.50", "brl"))  # 1050
print(to_minor_units("1050", "jpy"))  # 1050
print(to_minor_units("10.505", "bhd"))  # 10505
print(from_minor_units(1050, "jpy"))  # 1050
```

## Erros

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

`StripeError` traz `error_type`, `code`, `param`, `decline_code` e `request_id`. Um `200` com o objeto errado (um `refund` onde se esperava `customer`) levanta a subclasse `StripeObjectMismatchError`.

## Webhook

A Stripe assina `"{timestamp}.{corpo}"`, não só o corpo. `sign_payload` monta o header como ela monta, para testes:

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

O header é `Stripe-Signature`. Entregas com mais de 300 segundos de diferença são recusadas. Segredo vazio ou em branco e header ausente (`None`, o que `headers.get` devolve) sempre dão `False`.

Verifique **antes** de `parse_event`. Um tipo desconhecido deixa `event` em `None` e guarda a string em `event_type`. Use `event_id` para descartar repetições, e releia o objeto pela API antes de liberar mercadoria.

A rota HTTP e a `Depends` de FastAPI estão na [receita do `tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/stripe/).

## De onde vem o cliente

O cliente é **escrito à mão**; `scripts/regen_stripe.py` registra por que não é gerado. Só o enum `StripeEvent` é gerado: 265 eventos na versão de API `2026-07-29.dahlia`.

A origem é a constante `SPEC_URL` do mesmo script: `https://raw.githubusercontent.com/stripe/openapi/master/openapi/spec3.yaml`. O que o pacote usa dela fica em `vendor/stripe-api-facts.yaml`.

```bash
make stripe-fetch
make stripe-regen
```

## Recapitulando

- `stripe_http_client` + `StripeClient`; o corpo sai form-encoded.
- Valores na menor unidade: use `to_minor_units`.
- Verifique o corpo cru, depois `parse_event`.
- A assinatura não diz o estado atual: releia antes de liberar.
