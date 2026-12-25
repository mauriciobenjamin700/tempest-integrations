---
description: "Authenticate and read RevenueCat's webhook, reduce each event to one state and look up the subscriber through the v1 API, with no framework."
---

# RevenueCat

RevenueCat handles billing on the App Store and Google Play and tells your
backend through a webhook. This package authenticates and reads that webhook,
reduces the event to a state and looks the subscriber up.

The HTTP route and recording each event once are not here: the router lives in
`tempest-fastapi-sdk`
([recipe](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/revenuecat/)).

## Authenticate the webhook

RevenueCat proves a delivery is theirs in two ways, and you turn on one or both
in the dashboard:

- a **fixed value** in the `Authorization` header, which you type yourself;
- an **HMAC signature** of the body, in the `X-RevenueCat-Webhook-Signature`
  header.

This example checks both and only then reads the body:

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

SECRET: str = "value-typed-in-the-dashboard"
SIGNING_SECRET: str = "signing-secret"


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

`sign_payload` plays RevenueCat. In production the body and the headers come
from the request, and the answer to `None` is `401`.

Check everything you turned on in the dashboard. If you turned on one way only,
keep its function.

- `verify_authorization` accepts the value with or without `Bearer`.
- `verify_signature` covers the bytes **as they arrived**, and refuses a
  delivery older than 5 minutes (`tolerance_seconds`).
- With an empty or blank secret, both answer `False`. A forgotten environment
  variable closes the webhook instead of opening it.
- An absent header (`None`, which is what `headers.get` returns) is `False` too.

`parse_webhook` checks nothing: call it last. A body without `event.id` raises
`InvalidInputError`, from `tempest-common`, with `status_code` 422.

The same delivery can arrive more than once. Store `event.id` and ignore the
repeat.

## Read an event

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

`normalize` returns a `SubscriptionSnapshot`: state, user ids, product,
entitlements (`entitlement_ids`) and UTC dates. What each state unlocks in
your product is your rule.

Compare the state with `SubscriptionStatusEnum`:

| Event | State |
| --- | --- |
| `INITIAL_PURCHASE`, `RENEWAL`, `UNCANCELLATION`, `NON_RENEWING_PURCHASE`, `PRODUCT_CHANGE`, `SUBSCRIPTION_EXTENDED`, `REFUND_REVERSED` | `ACTIVE`, or `TRIAL` when `period_type` is `TRIAL` |
| `CANCELLATION` | `CANCELLED`; `REFUNDED` with reason `CUSTOMER_SUPPORT`; `BILLING_ISSUE` with `BILLING_ERROR` |
| `BILLING_ISSUE` | `BILLING_ISSUE` |
| `SUBSCRIPTION_PAUSED` | `PAUSE_SCHEDULED` (access continues) |
| `EXPIRATION` | `EXPIRED`; `PAUSED` with reason `SUBSCRIPTION_PAUSED` |
| `TEMPORARY_ENTITLEMENT_GRANT` | `TEMPORARY_GRANT` |
| `TEST`, `TRANSFER` and the other documented ones | `NO_CHANGE` |

`CANCELLED` means renewal was turned off, not that access is over. A
`TRANSFER` carries no `app_user_id`: who lost access is in
`snapshot.transferred_from`.

## New fields and personal data

RevenueCat may add fields and event types without changing the API version. An
unknown type becomes `UNKNOWN`, and an unknown field stays in `model_extra`.
`subscriber_attributes` (where the e-mail usually goes) is left out of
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

## Look up the subscriber

`RevenueCatClient.get_subscriber` calls `GET /v1/subscribers/{app_user_id}`
with a **secret** key (`sk_...`), to check the current state. The example
replaces the network with an `httpx.MockTransport`:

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

Note that `$` and `:` go percent-encoded in the path.
`entitlements` includes expired ones too, so check `expires_date` (`None` is
lifetime).

A non-2xx answer raises `httpx.HTTPStatusError`. An empty id, `.` or `..`
raises `ValueError` before any request.

!!! warning "The endpoint is Get or Create"
    RevenueCat's documentation says an `app_user_id` it has never seen is
    created and answered with `201`. Only look up ids that came from a webhook
    or from your users table.

## Reconcile the current state

A lost webhook leaves your database behind. To fix it, look the subscriber up
and pass the answer to `subscription_state`, with the reference instant. It
makes no network call:

```python
from datetime import UTC, datetime

from tempest_integrations.subscriptions.revenuecat import (
    RevenueCatCustomerInfo,
    SubscriptionState,
    subscription_state,
)

info: RevenueCatCustomerInfo = RevenueCatCustomerInfo.model_validate(
    {
        "subscriber": {
            "entitlements": {
                "pro": {
                    "expires_date": "2027-01-01T00:00:00Z",
                    "product_identifier": "pro_monthly",
                }
            },
            "subscriptions": {
                "pro_monthly": {
                    "expires_date": "2027-01-01T00:00:00Z",
                    "period_type": "normal",
                    "store": "play_store",
                    "is_sandbox": False,
                    "unsubscribe_detected_at": "2026-12-10T00:00:00Z",
                }
            },
        }
    }
)

state: SubscriptionState = subscription_state(
    info, datetime(2026, 12, 20, tzinfo=UTC), entitlement_ids="pro"
)
print(state.is_active, state.will_renew)  # True False
print(state.product_id, state.expires_at)  # pro_monthly 2027-01-01 00:00:00+00:00

state = subscription_state(info, datetime(2027, 1, 1, tzinfo=UTC))
print(state.is_active, state.entitlement_id)  # False pro
```

Here the renewal was turned off, and access runs to the end of the period.

Without `entitlement_ids`, every entitlement counts. Among the active ones, the
function picks a lifetime one, then the one that ends last. With none active, it
describes the one that ended last, with `is_active=False`.

| Situation | What `SubscriptionState` carries |
| --- | --- |
| No entitlement | `is_active=False` and `entitlement_id=None` |
| Lifetime | `is_lifetime=True` and `expires_at=None` |
| Cancelled, within the period | `is_active=True`, `will_renew=False`, `unsubscribed_at` |
| A charge failed | `will_renew=False` and `billing_issue_at`; access runs to `expires_at` |
| In the grace period | `in_grace_period=True`; `expires_at` already includes the grace |
| Refund | `refunded_at`; `is_active` says whether access ended |
| Free trial | `is_trial=True` |
| Sandbox purchase | `is_sandbox=True` |
| Entitlement without its purchase in the answer | `will_renew=None` and `is_sandbox=None` |

In a reconciliation job:

- Look up who is active in your database and ends soon or ended recently, not
  the whole table.
- In production, grant access only when `is_sandbox` is `False`. `None` means
  the answer did not carry the purchase.
- If the lookup fails, change nothing and try again later.
- Do not revoke at once when `is_active` is `False` with `will_renew=True`: the
  store may not have confirmed the renewal yet.

## Recap

- Check the webhook with `verify_authorization`, `verify_signature` or both, and
  only then call `parse_webhook`.
- `normalize` returns one state.
- A new event type becomes `UNKNOWN`, with no exception.
- `RevenueCatClient.get_subscriber` checks the current state with the secret key.
- `subscription_state` reduces that answer to the state at one instant.
- The route and recording without repeats belong to the `tempest-fastapi-sdk`
  router.
