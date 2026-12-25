---
description: "Autentique e leia o webhook do RevenueCat, reduza cada evento a um estado e consulte o assinante pela API v1, sem framework."
---

# RevenueCat

O RevenueCat cuida da cobrança na App Store e no Google Play e avisa o seu
backend por webhook. Este pacote autentica e lê esse webhook, reduz o evento a
um estado e consulta o assinante.

A rota HTTP e a gravação do evento uma vez só não estão aqui: o router fica no
`tempest-fastapi-sdk`
([receita](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/revenuecat/)).

## Autenticar o webhook

O RevenueCat prova que a entrega é dele de duas formas, e você liga uma ou as
duas no painel:

- um **valor fixo** no header `Authorization`, que você mesmo digita;
- uma **assinatura HMAC** do corpo, no header `X-RevenueCat-Webhook-Signature`.

Este exemplo confere as duas e só depois lê o corpo:

```python
import time

from tempest_integrations.subscriptions.revenuecat import (
    REVENUECAT_AUTHORIZATION_HEADER,
    REVENUECAT_SIGNATURE_HEADER,
    RevenueCatWebhook,
    parse_webhook,
    sign_payload,
    verify_authorization,
    verify_signature,
)

SECRET: str = "valor-digitado-no-painel"
SIGNING_SECRET: str = "segredo-de-assinatura"


def receive(body: bytes, headers: dict[str, str]) -> RevenueCatWebhook | None:
    """Return the delivery, or ``None`` when it is not RevenueCat's."""
    authorization: str | None = headers.get(REVENUECAT_AUTHORIZATION_HEADER)
    signature: str | None = headers.get(REVENUECAT_SIGNATURE_HEADER)
    if not verify_authorization(authorization, SECRET):
        return None
    if not verify_signature(body, signature, SIGNING_SECRET):
        return None
    return parse_webhook(body)


body: bytes = b'{"api_version": "1.0", "event": {"id": "evt-1", "type": "TEST"}}'
headers: dict[str, str] = {
    REVENUECAT_AUTHORIZATION_HEADER: f"Bearer {SECRET}",
    REVENUECAT_SIGNATURE_HEADER: sign_payload(
        body, SIGNING_SECRET, timestamp=int(time.time())
    ),
}

webhook: RevenueCatWebhook | None = receive(body, headers)
assert webhook is not None
print(webhook.event.id, webhook.event.type)  # evt-1 TEST

print(receive(body, {}))  # None
print(verify_authorization("", ""))  # False
```

O `sign_payload` faz o papel do RevenueCat. Em produção, o corpo e os headers
vêm da requisição, e a resposta para `None` é `401`.

Confira tudo o que você ligou no painel. Se ligou só uma forma, fique com a
função dela.

- `verify_authorization` aceita o valor com ou sem `Bearer`.
- `verify_signature` cobre os bytes **como chegaram**, e recusa uma entrega com
  mais de 5 minutos (`tolerance_seconds`).
- Com o segredo vazio ou em branco, as duas respondem `False`. Uma variável de
  ambiente esquecida fecha o webhook, não abre.
- Header ausente (`None`, o que `headers.get` devolve) também é `False`.

`parse_webhook` não confere nada: chame-o por último. Um corpo sem `event.id`
levanta `InvalidInputError`, do `tempest-common`, com `status_code` 422.

A mesma entrega pode chegar mais de uma vez. Guarde o `event.id` e ignore a
repetição.

## Ler um evento

```python
from tempest_integrations.subscriptions.revenuecat import (
    RevenueCatWebhook,
    SubscriptionSnapshot,
    normalize,
)

body: bytes = (
    b'{"api_version": "1.0", "event": {"id": "evt-1", '
    b'"type": "INITIAL_PURCHASE", "app_user_id": "user-1", '
    b'"period_type": "TRIAL", "product_id": "pro_monthly", '
    b'"entitlement_ids": ["pro"], "expiration_at_ms": 1798761600000}}'
)

webhook: RevenueCatWebhook = RevenueCatWebhook.model_validate_json(body)
snapshot: SubscriptionSnapshot = normalize(webhook.event)

print(snapshot.status)  # trial
print(snapshot.entitlement_ids)  # ('pro',)
print(snapshot.period_end)  # 2027-01-01 00:00:00+00:00
```

`normalize` devolve um `SubscriptionSnapshot`: estado, ids do usuário,
produto, direitos (`entitlement_ids`) e datas em UTC. O que cada estado libera
no seu produto é regra sua.

Compare o estado com `SubscriptionStatusEnum`:

| Evento | Estado |
| --- | --- |
| `INITIAL_PURCHASE`, `RENEWAL`, `UNCANCELLATION`, `NON_RENEWING_PURCHASE`, `PRODUCT_CHANGE`, `SUBSCRIPTION_EXTENDED`, `REFUND_REVERSED` | `ACTIVE`, ou `TRIAL` se `period_type` for `TRIAL` |
| `CANCELLATION` | `CANCELLED`; `REFUNDED` com motivo `CUSTOMER_SUPPORT`; `BILLING_ISSUE` com `BILLING_ERROR` |
| `BILLING_ISSUE` | `BILLING_ISSUE` |
| `SUBSCRIPTION_PAUSED` | `PAUSE_SCHEDULED` (o acesso continua) |
| `EXPIRATION` | `EXPIRED`; `PAUSED` com motivo `SUBSCRIPTION_PAUSED` |
| `TEMPORARY_ENTITLEMENT_GRANT` | `TEMPORARY_GRANT` |
| `TEST`, `TRANSFER` e os demais documentados | `NO_CHANGE` |

`CANCELLED` quer dizer que a renovação foi desligada, não que o acesso acabou.
Num `TRANSFER` não há `app_user_id`: quem perdeu o acesso está em
`snapshot.transferred_from`.

## Campos novos e dados pessoais

O RevenueCat pode acrescentar campos e tipos de evento sem mudar a versão da
API. Um tipo desconhecido vira `UNKNOWN`, e um campo desconhecido fica em
`model_extra`. `subscriber_attributes` (onde costuma ir o e-mail) não entra no
`model_dump()`:

```python
from tempest_integrations.subscriptions.revenuecat import RevenueCatEvent, normalize

event: RevenueCatEvent = RevenueCatEvent.model_validate(
    {
        "id": "evt-2",
        "type": "BRAND_NEW_EVENT",
        "entitlement_ids": None,
        "price": 9.9,
        "subscriber_attributes": {"$email": {"value": "a@example.com"}},
    }
)

print(normalize(event).status)  # unknown
print(event.entitlement_ids)  # []
print(event.model_extra)  # {'price': 9.9}
print("subscriber_attributes" in event.model_dump())  # False
```

## Consultar o assinante

`RevenueCatClient.get_subscriber` chama `GET /v1/subscribers/{app_user_id}`
com uma chave **secreta** (`sk_...`), para conferir o estado atual. O exemplo
troca a rede por um `httpx.MockTransport`:

```python
import asyncio

import httpx

from tempest_integrations.subscriptions.revenuecat import (
    RevenueCatClient,
    RevenueCatCustomerInfo,
    revenuecat_http_client,
)


def answer(request: httpx.Request) -> httpx.Response:
    """Answer like RevenueCat."""
    print(request.url.raw_path.decode())  # /v1/subscribers/%24RCAnonymousID%3Aab12
    return httpx.Response(
        200,
        json={
            "subscriber": {
                "entitlements": {"pro": {"expires_date": "2027-01-01T00:00:00Z"}}
            }
        },
    )


async def main() -> None:
    """Look one subscriber up."""
    http = revenuecat_http_client("sk_test", transport=httpx.MockTransport(answer))
    client: RevenueCatClient = RevenueCatClient(http)
    info: RevenueCatCustomerInfo = await client.get_subscriber("$RCAnonymousID:ab12")
    print(sorted(info.subscriber.entitlements))  # ['pro']
    await http.aclose()


asyncio.run(main())
```

Repare que `$` e `:` vão codificados no caminho.
`entitlements` inclui os direitos já vencidos, então olhe `expires_date`
(`None` é vitalício).

Uma resposta fora de 2xx levanta `httpx.HTTPStatusError`. Um id vazio, `.` ou
`..` levanta `ValueError` antes de qualquer requisição.

!!! warning "O endpoint é Get or Create"
    A documentação do RevenueCat diz que um `app_user_id` nunca visto é
    criado e respondido com `201`. Só consulte ids vindos de um webhook ou da
    sua tabela de usuários.

## Recapitulando

- Confira o webhook com `verify_authorization`, `verify_signature` ou as duas, e
  só então chame `parse_webhook`.
- `normalize` devolve um estado.
- Tipo de evento novo vira `UNKNOWN`, sem exceção.
- `RevenueCatClient.get_subscriber` confere o estado atual com a chave secreta.
- A rota e a gravação sem repetição são do router do `tempest-fastapi-sdk`.
