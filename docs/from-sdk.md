---
description: "O de-para do tempest-fastapi-sdk para o tempest-integrations: caminhos de import, o que continua no SDK e o que muda nos erros."
---

# Vindo do tempest-fastapi-sdk

Os clientes de `tempest_fastapi_sdk.integrations` existem aqui sem o framework.
O SDK continua com o próprio código e não depende deste pacote. Você escolhe de
onde importar.

## Os caminhos

Os nomes são os mesmos; muda o começo do caminho:

| Antes (`tempest_fastapi_sdk`) | Agora (`tempest_integrations`) |
| --- | --- |
| `integrations.payment` | `payment` |
| `integrations.payment.adapters` | `payment.adapters` |
| `integrations.payment.mercado_pago` | `payment.mercado_pago` |
| `integrations.payment.openpix` | `payment.openpix` |
| `integrations.payment.stripe` | `payment.stripe` |
| `integrations.messaging.zap` | `messaging.zap` |
| `integrations.messaging.zap_ws` | `messaging.zap_ws` |
| `integrations.subscriptions.revenuecat` | `subscriptions.revenuecat` |
| `integrations.places.google_places` | `places.google_places` |
| `integrations.places.gmaps_scraper` | `places.gmaps_scraper` |
| `integrations.scraping.apify` | `scraping.apify` |
| `integrations.social.linkedin` | `social.linkedin` |
| `integrations.storage.google_drive` | `storage.google_drive` |
| `testing.fakes` (os dublês destes provedores) | `testing` |

## O que fica no SDK

Tudo que precisa de FastAPI, de banco ou do upload do SDK:

- As dependências de webhook (`make_*_webhook_dependency` e
  `make_mercado_pago_webhook_delivery_dependency`).
- `make_mercado_pago_router`, o simulador do Mercado Pago,
  `mercado_pago_provider_for` e `make_fake_orders_app`.
- `make_zap_webhook_router`, `make_zap_inbox_router`, `ZapInbox` e os mixins de
  tabela do zap.
- `make_revenuecat_webhook_router`, que grava o evento no `WebhookInbox`, e o
  `RevenueCatWebhookDelivery` que a dependência dele devolve. A verificação
  (`verify_authorization`, `verify_signature`, `parse_webhook`) está aqui.
- `GoogleDriveUploadStorage` e o fluxo de conexão OAuth do Google Drive
  (`make_google_drive_connect_router`, PKCE, troca do código).
- Os mixins de settings.

## Webhook sem `Depends`

No SDK, a dependência lê o corpo, verifica e entrega o evento. Aqui são dois
passos, e a ordem é sua: verifique os bytes crus, depois leia.

```python
from tempest_common.errors import UnauthorizedError

from tempest_integrations.messaging.zap import (
    ZAP_WEBHOOK_SIGNATURE_HEADER,
    ZapWebhookDelivery,
    parse_delivery,
    verify_signature,
)
from tempest_integrations.testing import sign_zap_webhook


def receive(body: bytes, headers: dict[str, str], secret: str) -> ZapWebhookDelivery:
    """Verify a zap webhook, then read it."""
    signature: str | None = headers.get(ZAP_WEBHOOK_SIGNATURE_HEADER)
    if not verify_signature(body, signature, secret):
        raise UnauthorizedError("Invalid webhook signature")
    return parse_delivery(body)


body: bytes = b'{"event": "message.received"}'
headers: dict[str, str] = {
    ZAP_WEBHOOK_SIGNATURE_HEADER: sign_zap_webhook(body, "secret")
}
delivery: ZapWebhookDelivery = receive(body, headers, "secret")
print(delivery.event_name)  # message.received

try:
    receive(body, {}, "secret")
except UnauthorizedError as error:
    print(error.status_code, error.code)  # 401 UNAUTHORIZED
```

`receive` cabe numa view de qualquer framework: ela só recebe `bytes` e um
dicionário.

!!! warning "Os `parse_*` não verificam nada"
    `parse_delivery`, `parse_webhook` e os `parse_event` só leem o corpo. Chame depois da
    verificação, nunca no lugar dela.

## Os erros

No SDK, o cliente levanta uma exceção que o FastAPI transforma em resposta.
Os erros daqui são subclasses de `TempestError`, do `tempest-common`. Elas têm
`message`, `code`, `details` e `status_code`, e não conhecem framework nenhum.

| No SDK | Aqui | Status |
| --- | --- | --- |
| `IntegrationDisabledException` | `IntegrationDisabledError` | 503 |
| `PixRefundExceedsBalanceException` | `PixRefundExceedsBalanceError` | 409 |
| `PixRefundReferenceConflictException` | `PixRefundReferenceConflictError` | 409 |
| `PayoutRejectedException` | `PayoutRejectedError` | 502 |
| `GoogleDriveException` | `GoogleDriveError` | 502 |
| `GoogleDriveAuthRevokedException` | `GoogleDriveAuthRevokedError` | 502 |
| `ApifyRequestException` | `ApifyRequestError` | 502 |
| `LinkedInApiException` | `LinkedInApiError` | 502 |
| `LinkedInUnauthorizedException` | `LinkedInUnauthorizedError` | 502 |
| `LinkedInForbiddenException` | `LinkedInForbiddenError` | 502 |
| `LinkedInRateLimitException` | `LinkedInRateLimitError` | 503 |
| `GooglePlacesException` | `GooglePlacesError` | 502 |
| `GmapsScraperJobError` | `GmapsScraperJobError` | 502 |

Os erros ficam em `tempest_integrations.errors`;
`IntegrationDisabledError` vem do `tempest-common` e é reexportado de lá. O
`status_code` é informativo: quem monta a resposta é você.

```python
import asyncio

import httpx

from tempest_integrations.errors import ApifyRequestError
from tempest_integrations.scraping.apify import ApifyClient, apify_http_client


def refuse(request: httpx.Request) -> httpx.Response:
    """Answer every call with a 401, without touching the network."""
    return httpx.Response(401, json={})


async def main() -> None:
    """Run an actor with a token Apify refuses."""
    http = apify_http_client("token", transport=httpx.MockTransport(refuse))
    async with ApifyClient(http) as client:
        try:
            await client.run_actor_sync_items("apify/web-scraper", {})
        except ApifyRequestError as error:
            print(error.status_code, error.code)  # 502 APIFY_REQUEST_FAILED
            print(error.upstream_status)  # 401


asyncio.run(main())
```

### Num app que usa os handlers do SDK

O `register_exception_handlers` do SDK 1.9.0 conhece `AppException`, e os erros
daqui não são uma. Quem só troca o import passa a responder `500
INTERNAL_SERVER_ERROR` onde respondia `409` ou `502`. Registre **um** handler
para `TempestError`:

```python
import asyncio

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from tempest_common.errors import TempestError
from tempest_fastapi_sdk import register_exception_handlers

from tempest_integrations.errors import PixRefundExceedsBalanceError

app: FastAPI = FastAPI()
register_exception_handlers(app)


@app.exception_handler(TempestError)
async def answer_tempest_error(request: Request, exc: TempestError) -> JSONResponse:
    """Answer with the body the SDK gives an ``AppException``."""
    return JSONResponse(
        {"detail": exc.message, "code": exc.code, "details": exc.details},
        status_code=exc.status_code,
    )


@app.post("/refunds")
async def refund() -> None:
    """Refuse a refund the way the Pix adapters do."""
    raise PixRefundExceedsBalanceError.build(
        "charge-1", requested_cents=5000, refundable_cents=1990
    )


async def main() -> None:
    """Call the route in memory."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.post("/refunds")
    print(response.status_code)  # 409
    print(response.json()["code"])  # PIX_REFUND_EXCEEDS_BALANCE


asyncio.run(main())
```

O corpo sai igual ao do SDK, com o `status_code` do erro. O handler só
responde: o SDK grava um `5xx` no log, e este não. Chame o seu logger ali.

### Usar a sua própria classe

Se a sua camada web precisa da própria classe,
`tempest_common.errors.register_error_class` troca a classe que o cliente
constrói. O `except` pela classe daqui continua pegando.

Duas coisas não mudam. Os clientes de OpenPix, Mercado Pago, zap, RevenueCat e
gmaps-scraper levantam `httpx.HTTPStatusError` numa resposta não-2xx. E o
`StripeError` segue sendo um `RuntimeError`.

## O que muda de comportamento

- O Pix e o cartão do Mercado Pago mandam o CNPJ com letras inteiro, como
  `CNPJ`. No SDK iam só os dígitos, e um CNPJ com três letras saía como CPF.
- `linkedin_http_client` manda cada requisição uma vez só. No SDK, o padrão
  repetia até 3 vezes, e um `publish_post` cuja resposta se perdia publicava de
  novo. Para repetir, passe `retry_policy=`. Veja
  [LinkedIn](recipes/linkedin.md#quando-a-resposta-se-perde).
- `ZapStream` levanta `ZapStreamFrameError` também para uma mensagem que não é
  JSON. No SDK saía `json.JSONDecodeError`, e capturar essa classe continua
  funcionando a partir da 0.1.1: o erro é as duas. Veja
  [zap](recipes/zap.md#quando-a-conexao-fecha).

## Recapitulando

- Troque `tempest_fastapi_sdk.integrations.` por `tempest_integrations.`.
- Router, dependência e tabela continuam no
  [SDK](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/).
- `except ...Exception` vira `except ...Error`.
- Num app FastAPI, um handler para `TempestError` mantém os status de antes.
