---
description: "Mapping from tempest-fastapi-sdk to tempest-integrations: import paths, what stays in the SDK and what changes in errors."
---

# Coming from tempest-fastapi-sdk

The clients of `tempest_fastapi_sdk.integrations` exist here without the
framework. The SDK keeps its own code and does not depend on this package. You
choose where to import from.

## The paths

The names are the same; the start of the path changes:

| Before (`tempest_fastapi_sdk`) | Now (`tempest_integrations`) |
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
| `testing.fakes` (the fakes of these providers) | `testing` |

## What stays in the SDK

Everything that needs FastAPI, a database or the SDK's uploads:

- The webhook dependencies (`make_*_webhook_dependency` and
  `make_mercado_pago_webhook_delivery_dependency`).
- `make_mercado_pago_router`, the Mercado Pago simulator,
  `mercado_pago_provider_for` and `make_fake_orders_app`.
- `make_zap_webhook_router`, `make_zap_inbox_router`, `ZapInbox` and the zap
  table mixins.
- `make_revenuecat_webhook_router`, which records the event in the
  `WebhookInbox`, and the `RevenueCatWebhookDelivery` its dependency returns.
  The verification (`verify_authorization`, `verify_signature`,
  `parse_webhook`) is here.
- `GoogleDriveUploadStorage` and the Google Drive OAuth connect flow
  (`make_google_drive_connect_router`, PKCE, code exchange).
- The settings mixins.

## Webhooks without `Depends`

In the SDK, the dependency reads the body, verifies it and hands you the event.
Here it is two steps, in your hands: verify the raw bytes, then read them.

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

`receive` fits in a view of any framework: it only takes `bytes` and a
dictionary.

!!! warning "The `parse_*` functions verify nothing"
    `parse_delivery`, `parse_webhook` and the `parse_event` functions only read
    the body. Call
    them after verification, never instead of it.

## The errors

In the SDK, the client raises an exception that FastAPI turns into a response.
The errors here are subclasses of `TempestError`, from `tempest-common`. They
have `message`, `code`, `details` and `status_code`, and know no framework.

| In the SDK | Here | Status |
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

The errors live in `tempest_integrations.errors`;
`IntegrationDisabledError` comes from `tempest-common` and is re-exported there.
`status_code` is informational: building the response is up to you.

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

### In an app that uses the SDK's handlers

`register_exception_handlers` of the SDK 1.9.0 knows `AppException`, and the
errors here are not one. Whoever only swaps the import starts to answer `500
INTERNAL_SERVER_ERROR` where it answered `409` or `502`. Register **one**
handler for `TempestError`:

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

The body comes out as the SDK's, with the error's `status_code`. The handler
only answers: the SDK logs a `5xx`, and this one does not. Call your logger
there.

### Using your own class

If your web layer needs its own class,
`tempest_common.errors.register_error_class` swaps the class the client builds.
An `except` on the class from here still catches it.

Two things do not change. The OpenPix, Mercado Pago, zap, RevenueCat and
gmaps-scraper clients raise `httpx.HTTPStatusError` on a non-2xx answer. And
`StripeError` is still a `RuntimeError`.

## What behaves differently

- Mercado Pago Pix and card charges send a CNPJ that has letters whole, as a
  `CNPJ`. In the SDK only its digits went out, and a CNPJ with three letters
  became a CPF.
- `linkedin_http_client` sends each request once. In the SDK the default
  repeated up to 3 times, and a `publish_post` whose answer got lost published
  again. To repeat, pass `retry_policy=`. See
  [LinkedIn](recipes/linkedin.md#when-the-answer-gets-lost).
- `ZapStream` raises `ZapStreamFrameError` for a message that is not JSON too.
  In the SDK it was `json.JSONDecodeError`, and catching that class works again
  since 0.1.1: the error is both. See
  [zap](recipes/zap.md#when-the-connection-closes).

## Recap

- Replace `tempest_fastapi_sdk.integrations.` with `tempest_integrations.`.
- Routers, dependencies and tables stay in the
  [SDK](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/).
- `except ...Exception` becomes `except ...Error`.
- In a FastAPI app, one handler for `TempestError` keeps the statuses as they
  were.
