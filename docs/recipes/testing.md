---
description: "Use os dublês de tempest_integrations.testing para rodar e testar fluxos sem credencial nem rede, incluindo as falhas."
---

# Testes com dublês

`tempest_integrations.testing` traz dublês de zap, RevenueCat, Apify, Instagram,
LinkedIn e gmaps-scraper, dos contratos de pagamento, da Orders API do Mercado Pago e do
Keycloak. Eles guardam estado em memória e não chamam ninguém. Diferente de um mock, você
**conduz** o dublê: paga uma cobrança, derruba a próxima chamada.

Stripe, `OpenPixClient`, Google Places, Google Drive e o WebSocket do zap não têm
dublê. Nos quatro primeiros, responda no lugar do provedor com
`httpx.MockTransport`, como fazem os exemplos das receitas de [Stripe](stripe.md),
[OpenPix](openpix.md), [lugares](places.md) e [Google Drive](google-drive.md).

Cada dublê tem todos os métodos do que substitui, com uma exceção: o
`FakeZapClient` só tem `send_text`, `send_status`, `send_location` e
`get_message_media`.
Chamar outro método do `ZapClient` nele levanta `AttributeError`.

Quase todos têm `calls` (os métodos que rodaram) e `fail_next(erro)`, que faz
a próxima chamada levantar `erro`. Vários `fail_next` entram em fila. Use a
exceção que o cliente real levanta.

## Pagamento

`FakePixProvider`, `FakeCardProvider` e `FakePayoutProvider` cobrem os
contratos de `tempest_integrations.payment`. Simulam cobrança, pagamento,
estorno idempotente, recusa e saque:

```python
import asyncio

from tempest_integrations.payment import (
    CardChargeRequest,
    PaymentStatusEnum,
    PixChargeRequest,
)
from tempest_integrations.testing import FakeCardProvider, FakePixProvider


async def main() -> None:
    """Pay, lose a refund answer, retry, and decline a card."""
    pix: FakePixProvider = FakePixProvider()
    charge = await pix.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1")
    )
    event = pix.advance(charge.provider_charge_id, PaymentStatusEnum.PAID)
    print(event.type)  # charge_paid
    pix.fail_after_next_refund(TimeoutError("lost"))
    try:
        await pix.refund_pix_charge(charge.provider_charge_id, refund_reference="r1")
    except TimeoutError:
        print(await pix.get_refunded_cents(charge.provider_charge_id))  # 1990
    card: FakeCardProvider = FakeCardProvider()
    card.decline_next("insufficient_amount")
    declined = await card.create_card_charge(
        CardChargeRequest(
            amount_cents=100, reference="o2", card_token="t", payment_method_id="visa"
        )
    )
    print(declined.status, declined.status_detail)  # failed insufficient_amount


asyncio.run(main())
```

`fail_next` falha **antes** de qualquer efeito; `fail_after_next_refund`
aplica o estorno e perde a resposta, e `fail_after_next_create` faz o mesmo com
a criação da cobrança. No saque, use
`fail_next(PayoutRejectedError.build())` para "o dinheiro não saiu" e outra
exceção para "não sei se saiu".

## zap e RevenueCat

`FakeZapClient` é um `ZapClient` que registra envios, deduplica por
`idempotency_key` e serve mídia cadastrada. `sign_zap_webhook`,
`make_zap_inbound` e `make_zap_status` montam webhooks assinados.
`FakeRevenueCatClient` responde o assinante que você cadastrar.

```python
import asyncio

import httpx

from tempest_integrations.messaging.zap.schemas import SendTextRequest
from tempest_integrations.testing import (
    FakeRevenueCatClient,
    FakeZapClient,
    make_zap_inbound,
    sign_zap_webhook,
)


async def main() -> None:
    """Send twice with one key, sign a webhook, miss a subscriber."""
    zap: FakeZapClient = FakeZapClient()
    body: SendTextRequest = SendTextRequest(to="5511999999999", text="Oi")
    await zap.send_text(body=body, idempotency_key="k1")
    again = await zap.send_text(body=body, idempotency_key="k1")
    print(again.deduped, len(zap.sent))  # True 1
    raw: bytes = make_zap_inbound(text="Oi").model_dump_json(by_alias=True).encode()
    print(sign_zap_webhook(raw, "secret").startswith("sha256="))  # True
    revenuecat: FakeRevenueCatClient = FakeRevenueCatClient()
    revenuecat.set_subscriber("user-1", {"entitlements": {"pro": {}}})
    info = await revenuecat.get_subscriber("user-1")
    print(sorted(info.subscriber.entitlements))  # ['pro']
    try:
        await revenuecat.get_subscriber("nobody")
    except httpx.HTTPStatusError as exc:
        print(exc.response.status_code)  # 404


asyncio.run(main())
```

No cliente real, um id desconhecido é criado (`201`). O dublê responde `404`
de propósito, para o teste com id errado aparecer. Mídia não cadastrada também
dá `404` (`zap.set_media(id, bytes)` cadastra).

## Lugares, Apify, Instagram e LinkedIn

`FakeGmapsScraperClient` filtra os lugares cadastrados pelo raio e valida o
job como o real. `FakeApifyClient` devolve itens por actor (`[]` sem
cadastro) e falha por actor com `set_actor_error`. `FakeLinkedInClient`
guarda posts, imagens e exclusões, e valida os URNs. `FakeInstagramClient` roda
o fluxo de publicação real sem esperar: `polls_until_ready=` simula vídeo
demorado e `fail_processing_next()`, arquivo recusado
([exemplo](instagram.md#video-demorado)).

O dos lugares precisa do extra `places`
(`uv add "tempest-integrations[places]"`), como o cliente dele. Os outros
não.

```python
import asyncio

from tempest_geo import Coordinate, PlaceSchema

from tempest_integrations.errors import (
    ApifyRequestError,
    GmapsScraperJobError,
    LinkedInRateLimitError,
)
from tempest_integrations.testing import (
    FakeApifyClient,
    FakeGmapsScraperClient,
    FakeLinkedInClient,
)


async def main() -> None:
    """Succeed once with each fake, then break it."""
    center: Coordinate = Coordinate(latitude=-5.0892, longitude=-42.8019)
    maps: FakeGmapsScraperClient = FakeGmapsScraperClient(default_keywords=("pao",))
    maps.add_place(
        PlaceSchema(source="fake", external_id="1", name="Padaria", coordinate=center)
    )
    print(len(await maps.search_nearby(center)))  # 1
    maps.fail_next(GmapsScraperJobError.build(reason="timeout"))
    try:
        await maps.search_nearby(center)
    except GmapsScraperJobError as exc:
        print(exc.reason)  # timeout
    apify: FakeApifyClient = FakeApifyClient()
    apify.set_actor_error("a/b", ApifyRequestError.build(upstream_status=429))
    try:
        await apify.run_actor_sync_items("a/b", {})
    except ApifyRequestError as exc:
        print(exc.upstream_status, apify.recorded_calls[0].actor_id)  # 429 a~b
    linkedin: FakeLinkedInClient = FakeLinkedInClient()
    post = await linkedin.publish_post("urn:li:person:abc", "Hi")
    print(post.post_urn)  # urn:li:share:fake-1
    linkedin.fail_next(LinkedInRateLimitError.build(retry_after=60.0))
    try:
        await linkedin.publish_post("urn:li:person:abc", "Again")
    except LinkedInRateLimitError as exc:
        print(exc.retry_after)  # 60.0


asyncio.run(main())
```

## Mercado Pago

`FakeMercadoPagoOrdersAPI` simula `/v1/orders` por baixo do adaptador **real**.
`pay`, `expire` e `fail` movem a ordem e devolvem a notificação assinada.
Para falhar: `decline_next_card()` (cartão recusado), `fail(order_id)` e
`lose_next_answer()` (a ordem é criada e a resposta se perde). Na política
padrão o `HTTPClient` repete e recebe a mesma ordem; para ver o
`httpx.ReadTimeout`, use
`api.http_client(retry_policy=RetryPolicy(max_attempts=1))`.
`build_mercado_pago_delivery` monta uma notificação sem o simulador.

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest, PixPayer
from tempest_integrations.payment.adapters.mercado_pago import MercadoPagoPixProvider
from tempest_integrations.testing import FakeMercadoPagoOrdersAPI


async def main() -> None:
    """Create a Pix order, pay it and read the notification."""
    api: FakeMercadoPagoOrdersAPI = FakeMercadoPagoOrdersAPI()
    pix: MercadoPagoPixProvider = MercadoPagoPixProvider(api.http_client())
    charge = await pix.create_pix_charge(
        PixChargeRequest(
            amount_cents=1990,
            reference="order-1",
            payer=PixPayer(email="a@example.com"),
        )
    )
    delivery = api.pay(charge.provider_charge_id)
    print(delivery.payload["action"])  # order.processed
    paid = await pix.get_pix_charge(charge.provider_charge_id)
    print(paid.status)  # paid


asyncio.run(main())
```

`delivery.send(client, url)` publica a notificação na sua rota, com query,
headers e corpo. O simulador é uma cópia do que foi observado no provedor:
respostas não observadas são suposições, marcadas no código.

## Keycloak

`FakeKeycloakServer` responde por baixo do `KeycloakAdminClient` **real**, que
`server.client()` entrega pronto. `users`, `roles_of(id)`, `emails` e `requests`
mostram o que chegou. `fail_next` aqui recebe o método, o fim do caminho e a
falha: uma exceção do `httpx` ou um status.

```python
import asyncio
import logging

from tempest_integrations.identity.keycloak import KeycloakNewUser
from tempest_integrations.testing import FakeKeycloakServer

logging.disable(logging.CRITICAL)


async def main() -> None:
    """Fail the insert, and then fail the deletion too."""
    server: FakeKeycloakServer = FakeKeycloakServer()
    async with server.client() as admin:
        server.fail_next("DELETE", "", 500)
        try:
            async with admin.provisioned_user(KeycloakNewUser(username="ana")):
                raise RuntimeError("insert failed")
        except RuntimeError as error:
            print(error, len(server.users))  # insert failed 1


asyncio.run(main())
```

Com `lose_answer=True`, a requisição vale e só a resposta se perde.
`revoke_tokens()` faz o próximo pedido receber `401`. A receita está em
[Keycloak](keycloak.md).

## Recapitulando

- Os dublês têm os métodos dos clientes, sem rede nem credencial; o do zap tem
  dois.
- `fail_next` derruba a próxima chamada; cada um tem também sua falha própria.
- O estado é conduzido por você: `advance`, `pay`, `set_subscriber`.
