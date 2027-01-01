---
description: "Use the fakes in tempest_integrations.testing to run and test flows with no credential or network, failures included."
---

# Testing with fakes

`tempest_integrations.testing` ships fakes of zap, RevenueCat, Apify, Instagram,
LinkedIn and gmaps-scraper, of the payment contracts, of Mercado Pago's Orders API and of
Keycloak. They keep state in memory and call nobody. Unlike a mock, you **steer** the fake: pay a
charge, break the next call.

Stripe, `OpenPixClient`, Google Places, Google Drive and the zap WebSocket have no
fake. In the first four, answer in the provider's place with
`httpx.MockTransport`, as the examples of the [Stripe](stripe.md),
[OpenPix](openpix.md), [places](places.md) and [Google Drive](google-drive.md)
recipes do.

Each fake has every method of what it replaces, with one exception:
`FakeZapClient` has only `send_text`, `send_status`, `send_location` and `get_message_media`. Calling another
`ZapClient` method on it raises `AttributeError`.

Almost all have `calls` (the methods that ran) and `fail_next(error)`, which
makes the next call raise `error`. Several `fail_next` queue up. Use the
exception the real client raises.

## Payment

`FakePixProvider`, `FakeCardProvider` and `FakePayoutProvider` cover the
contracts of `tempest_integrations.payment`. They simulate charge, payment,
idempotent refund, decline and payout:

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

`fail_next` fails **before** any effect; `fail_after_next_refund` applies the
refund and loses the answer, and `fail_after_next_create` does the same with the
create of a charge. For payouts, use
`fail_next(PayoutRejectedError.build())` for "the money did not leave" and any
other exception for "I do not know whether it did".

## zap and RevenueCat

`FakeZapClient` is a `ZapClient` that records sends, deduplicates by
`idempotency_key` and serves seeded media. `sign_zap_webhook`,
`make_zap_inbound` and `make_zap_status` build signed webhooks.
`FakeRevenueCatClient` answers the subscriber you seed.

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

On the real client, an unknown id is created (`201`). The fake answers `404`
on purpose, so a test with a wrong id shows up. Media that was not seeded also
gives `404` (`zap.set_media(id, bytes)` seeds it).

## Places, Apify, Instagram and LinkedIn

`FakeGmapsScraperClient` filters seeded places by radius and validates the job
like the real one. `FakeApifyClient` returns items per actor (`[]` when nothing
is seeded) and fails per actor with `set_actor_error`. `FakeLinkedInClient`
keeps posts, images and deletions, and validates URNs. `FakeInstagramClient`
runs the real publishing flow without waiting: `polls_until_ready=` simulates a
slow video and `fail_processing_next()`, a refused file
([example](instagram.md#slow-video)).

The places one needs the `places` extra
(`uv add "tempest-integrations[places]"`), as its client does. The others
do not.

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

`FakeMercadoPagoOrdersAPI` simulates `/v1/orders` underneath the **real**
adapter. `pay`, `expire` and `fail` move the order and return the signed
notification. To fail: `decline_next_card()` (declined card), `fail(order_id)` and
`lose_next_answer()` (the order is created and the answer is lost). Under the
default policy the `HTTPClient` retries and gets the same order; to see the
`httpx.ReadTimeout`, use
`api.http_client(retry_policy=RetryPolicy(max_attempts=1))`. `build_mercado_pago_delivery` builds a notification without
the simulator.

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

`delivery.send(client, url)` posts the notification to your route, with query,
headers and body. The simulator copies what was observed from the provider:
answers that were not observed are assumptions, marked in the code.

## Keycloak

`FakeKeycloakServer` answers under the **real** `KeycloakAdminClient`, which
`server.client()` hands over ready. `users`, `roles_of(id)`, `emails` and
`requests` show what arrived. Here `fail_next` takes the method, the end of the
path and the failure: an `httpx` exception or a status.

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

With `lose_answer=True`, the request counts and only the answer is lost.
`revoke_tokens()` makes the next request get a `401`. The recipe is
[Keycloak](keycloak.md).

## Recap

- The fakes have the clients' methods, with no network or credential; the zap
  one has two.
- `fail_next` breaks the next call; each one also has its own failure mode.
- You steer the state: `advance`, `pay`, `set_subscriber`.
