---
description: "One WhatsApp contract for Evolution API, the Cloud API and zap-api: WhatsAppProvider, webhook, media, location, the 24h window and FakeWhatsAppProvider."
---

# WhatsApp with several providers

Each WhatsApp gateway names fields, endpoints and webhooks its own way. If the bot reads those names, changing provider rewrites the bot. The `WhatsAppProvider` contract avoids that: the service talks to the contract, and the provider becomes configuration.

The contract covers a one-to-one conversation: sending text, image and location, downloading received media, reading the connection state and reading the webhook. No extra is needed.

## The contract

`FakeWhatsAppProvider` implements the contract in memory. It is the smallest way to see it:

```python
import asyncio

from tempest_integrations.messaging.whatsapp import (
    WhatsAppProvider,
    WhatsAppSendResult,
)
from tempest_integrations.testing.whatsapp import (
    FAKE_WEBHOOK_TOKEN_HEADER,
    FakeWhatsAppProvider,
    make_whatsapp_inbound,
)


async def answer(provider: WhatsAppProvider, to: str) -> WhatsAppSendResult:
    """Send a greeting through whichever provider is given."""
    return await provider.send_text(to, "Hello!")


async def main() -> None:
    """Run the example."""
    provider = FakeWhatsAppProvider()
    (message,) = provider.parse_webhook(
        make_whatsapp_inbound(text="hi"),
        {FAKE_WEBHOOK_TOKEN_HEADER: "fake-token"},
    )
    print(message.sender, message.type, message.text)  # 5586999990001 text hi

    result = await answer(provider, message.sender)
    print(result.provider, result.message_id)  # fake fake-1
    print(provider.sent[0].to, provider.sent[0].text)  # 5586999990001 Hello!


asyncio.run(main())
```

`answer` takes a `WhatsAppProvider`, not a concrete class. That is what makes it portable.

- **One object, one number.** `account` is the instance name (Evolution), the `phone_number_id` (Cloud API) or the session (zap-api).
- **In comes a `WhatsAppInboundMessage`**, with the fields in the table below.
- **Out goes a `WhatsAppSendResult`**: `message_id`. A send that returns was accepted by the provider; that does not mean delivered.
- **Failure is an exception**, always a `WhatsAppError`.

The fields of `WhatsAppInboundMessage`:

| Field | What it holds |
| --- | --- |
| `provider` | which provider delivered it (`"evolution"`, `"cloud_api"`, `"zap"`, `"fake"`) |
| `account` | the number that received it |
| `message_id` | the provider's id; the deduplication key |
| `sender` | the sender's phone, digits only |
| `type` | the kind, a `WhatsAppMessageTypeEnum` |
| `text` | text, caption or document name, as it arrived |
| `reply_id` | the id of the chosen button or list row, or `""` |
| `location` | the shared location, or `None` |
| `mimetype` | the MIME type of the media, or `""` |
| `file_name` | the file name, or `""` |
| `sender_name` | the contact's WhatsApp name, or `""` |
| `timestamp` | when it was sent, or `None` |
| `raw` | the provider's own object |

When the contact taps a button or picks a list row, `type` is `REPLY` and the choice is in `reply_id`: decide by the id, not by the text. A kind of message the package does not recognise arrives as `UNKNOWN`, so you know the contact sent something. Do not answer it as if it were text.

## The adapters

The provider is chosen in one place, and built once, when the service starts. In your service, `WhatsAppSettings` is your own `Settings`:

```python
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from tempest_common.http import HTTPClient
from tempest_integrations.messaging.whatsapp import (
    CLOUD_API_BASE_URL,
    CloudApiWhatsAppProvider,
    EvolutionWhatsAppProvider,
    WhatsAppProvider,
    ZapWhatsAppProvider,
)
from tempest_integrations.messaging.zap import zap_http_client
from tempest_integrations.testing.whatsapp import FakeWhatsAppProvider


@dataclass(frozen=True)
class WhatsAppSettings:
    """What the service reads from its environment."""

    evolution_url: str = "http://127.0.0.1:8080"
    evolution_api_key: str = "<api key>"
    evolution_instance: str = "loja"
    evolution_webhook_token: str = "<webhook token>"
    cloud_api_token: str = "<access token>"
    cloud_api_phone_number_id: str = "1234567890"
    cloud_api_app_secret: str = "<app secret>"
    cloud_api_verify_token: str = "<verify token>"
    zap_url: str = "http://127.0.0.1:3000"
    zap_api_key: str = "<api key>"
    zap_session: str = "loja"
    zap_webhook_secret: str = "<webhook secret>"
    timeout: float = 60.0


settings = WhatsAppSettings()


@asynccontextmanager
async def build(name: str) -> AsyncIterator[WhatsAppProvider]:
    """Build the configured provider and close its client on exit."""
    if name == "evolution":
        async with HTTPClient(
            base_url=settings.evolution_url,
            default_headers={"apikey": settings.evolution_api_key},
            timeout=settings.timeout,
        ) as http:
            yield EvolutionWhatsAppProvider(
                http,
                instance=settings.evolution_instance,
                webhook_token=settings.evolution_webhook_token,
            )
    elif name == "cloud_api":
        async with HTTPClient(
            base_url=CLOUD_API_BASE_URL,
            default_headers={"Authorization": f"Bearer {settings.cloud_api_token}"},
            timeout=settings.timeout,
        ) as http:
            yield CloudApiWhatsAppProvider(
                http,
                phone_number_id=settings.cloud_api_phone_number_id,
                app_secret=settings.cloud_api_app_secret,
                verify_token=settings.cloud_api_verify_token,
            )
    elif name == "zap":
        async with zap_http_client(
            settings.zap_url, settings.zap_api_key, timeout=settings.timeout
        ) as http:
            yield ZapWhatsAppProvider(
                http,
                session=settings.zap_session,
                webhook_secret=settings.zap_webhook_secret,
            )
    elif name == "fake":
        yield FakeWhatsAppProvider()
    else:
        raise ValueError(f"unknown WhatsApp provider: {name}")


async def main() -> None:
    """Run the example."""
    for name in ("evolution", "cloud_api", "zap", "fake"):
        async with build(name) as provider:
            print(provider.provider_name, provider.account)


asyncio.run(main())
# evolution loja
# cloud_api 1234567890
# zap loja
# fake fake
```

In FastAPI, enter `async with build(...)` inside the `lifespan`: the provider lives as long as the service, and the `HTTPClient` is closed on shutdown.

The `HTTPClient` carries the authentication: `apikey` for Evolution, `Authorization: Bearer` for the Cloud API. For zap-api, `zap_http_client` sets `x-api-key`. The provider reads no environment variable.

!!! warning "Raise the `timeout` if you handle media"
    A media download uses the `HTTPClient` timeout, 10 seconds by default. A large file on a slow network takes longer: configure a higher value, such as the `60.0` above.

!!! warning "`idempotency_key` only works on zap-api"
    Evolution and the Cloud API have no idempotency key, so the adapters ignore the argument and **do not retry** a send. zap-api has one: with the key, a send is retried when the answer is lost and the gateway drops the copy; without it, the send is attempted once. `FakeWhatsAppProvider` deduplicates too. To avoid answering twice, store the received `message_id` and ignore a repeat.

## The webhook endpoint

The package ships no router. You need a function that takes the **raw** body (the bytes, before any parsing) and the headers, and returns the status:

```python
import asyncio
import logging
from collections.abc import Mapping

from tempest_integrations.errors import (
    WhatsAppError,
    WhatsAppWebhookSignatureError,
)
from tempest_integrations.messaging.whatsapp import (
    WhatsAppCapabilityEnum,
    WhatsAppMessageTypeEnum,
    WhatsAppProvider,
)
from tempest_integrations.testing.whatsapp import (
    FAKE_WEBHOOK_TOKEN_HEADER,
    FakeWhatsAppProvider,
    make_whatsapp_inbound,
)

logger: logging.Logger = logging.getLogger(__name__)
seen: set[str] = set()


async def handle_webhook(
    receiver: WhatsAppProvider,
    numbers: Mapping[str, WhatsAppProvider],
    body: bytes,
    headers: dict[str, str],
) -> int:
    """Read one delivery and answer from the number that got it.

    Returns the HTTP status to reply with.
    """
    try:
        messages = receiver.parse_webhook(body, headers)
    except WhatsAppWebhookSignatureError as error:
        return error.status_code
    for message in messages:
        provider = numbers.get(message.account)
        if provider is None or message.message_id in seen:
            continue
        seen.add(message.message_id)
        if message.type == WhatsAppMessageTypeEnum.UNKNOWN:
            continue
        try:
            await provider.send_text(message.sender, f"Received at {message.account}")
        except WhatsAppError:
            logger.exception("Reply to %s failed", message.message_id)
    return 200


async def main() -> None:
    """Run the example."""
    first = FakeWhatsAppProvider(account="loja-centro")
    second = FakeWhatsAppProvider(account="loja-norte")
    mute = FakeWhatsAppProvider(
        account="loja-sul",
        capabilities=frozenset({WhatsAppCapabilityEnum.SEND_LOCATION}),
    )
    numbers = {p.account: p for p in (first, second, mute)}
    headers = {FAKE_WEBHOOK_TOKEN_HEADER: "fake-token"}

    body = make_whatsapp_inbound(account="loja-norte")
    print(await handle_webhook(first, numbers, body, headers))  # 200
    print(len(first.sent), second.sent[0].text)  # 0 Received at loja-norte

    print(await handle_webhook(first, numbers, body, headers))  # 200
    print(len(second.sent))  # 1

    unknown = make_whatsapp_inbound(
        account="loja-norte",
        message_id="in-2",
        type=WhatsAppMessageTypeEnum.UNKNOWN,
    )
    print(await handle_webhook(first, numbers, unknown, headers))  # 200
    print(len(second.sent))  # 1

    failing = make_whatsapp_inbound(account="loja-sul", message_id="in-3")
    print(await handle_webhook(first, numbers, failing, headers))  # 200

    print(await handle_webhook(first, numbers, body, {}))  # 401


asyncio.run(main())
```

Catch the `WhatsAppError` of the reply and log it. If it escapes, the endpoint answers an error, the provider redelivers the whole batch and the messages already answered are answered again. For the same reason, store the `message_id` before replying and ignore a repeat. The `set` in the example lives in one process's memory: in production, use shared storage, such as a unique constraint in the database.

In FastAPI, `body` is `await request.body()` and `headers` is `dict(request.headers)`.

Note the routing: `parse_webhook` authenticates the request but **does not filter by number**. On the Cloud API, one Meta app delivers the messages of all its `phone_number_id`s to the same endpoint. Check `message.account` before replying, as `numbers.get` does.

!!! warning "On Evolution, a token per instance calls for a URL per instance"
    The token proves the caller knows that secret, not that the message belongs to that instance. With distinct tokens, give each instance its own URL and discard anything with `message.account != receiver.account`.

!!! tip "Answer fast"
    The example replies inside the webhook to fit on one screen. In production, queue the message, return `200` and reply from the worker.

`parse_webhook` returns `[]` for anything that is not a new message from a contact: delivery statuses, own messages, groups, edits, reactions and protocol messages. Answer `200` in those cases too.

## Synchronous consumers: Django and Celery

`HTTPClient` wraps an `httpx.AsyncClient`, and its connections belong to the event loop that opened them. `asyncio.run` creates a loop per call, and `async_to_sync` called from synchronous code also runs the coroutine on a loop that is not the next call's. So build the `HTTPClient` and the provider **inside** the coroutine you run, with `async with`, that is, on every Celery task. Never keep a provider that sends at module level or in `AppConfig.ready()`.

`parse_webhook` is synchronous and does no I/O: call it straight from the Django view.

```python
import asyncio

import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.messaging.whatsapp import (
    EVOLUTION_TOKEN_HEADER,
    EvolutionWhatsAppProvider,
)
from tempest_integrations.testing.whatsapp import make_evolution_webhook


def server(request: httpx.Request) -> httpx.Response:
    """Play the Evolution server, accepting the send."""
    return httpx.Response(201, json={"key": {"id": "OUT1"}})


async def deliver(to: str, text: str) -> str:
    """Build the client and the provider on the running loop, then send."""
    async with HTTPClient(
        base_url="http://127.0.0.1:8080",
        default_headers={"apikey": "key"},
        transport=httpx.MockTransport(server),
    ) as http:
        provider = EvolutionWhatsAppProvider(
            http, instance="loja", webhook_token="secret"
        )
        result = await provider.send_text(to, text)
    return result.message_id


def reply_task(to: str, text: str) -> str:
    """The body of a Celery task."""
    return asyncio.run(deliver(to, text))


def webhook_view(body: bytes, headers: dict[str, str]) -> list[str]:
    """The body of a Django view: parse, then hand each message to a task."""
    receiver = EvolutionWhatsAppProvider(
        HTTPClient(base_url="http://127.0.0.1:8080"),
        instance="loja",
        webhook_token="secret",
    )
    return [message.sender for message in receiver.parse_webhook(body, headers)]


senders = webhook_view(
    make_evolution_webhook(instance="loja"), {EVOLUTION_TOKEN_HEADER: "secret"}
)
for sender in senders:
    print(reply_task(sender, "Hello!"))  # OUT1
    print(reply_task(sender, "Your order has arrived"))  # OUT1
```

The view does not call `reply_task` directly: it queues the task (`reply_task.delay(...)` in Celery) and answers `200`. The `HTTPClient` the view creates only to read the webhook never opens a connection.

## Evolution: webhook and media

```python
import asyncio
import base64

import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.messaging.whatsapp import (
    EVOLUTION_TOKEN_HEADER,
    EvolutionWhatsAppProvider,
)
from tempest_integrations.testing.whatsapp import make_evolution_webhook


def server(request: httpx.Request) -> httpx.Response:
    """Play the Evolution server, answering the media request."""
    encoded = base64.b64encode(b"jpeg-bytes").decode("ascii")
    return httpx.Response(200, json={"base64": encoded, "mimetype": "image/jpeg"})


async def main() -> None:
    """Run the example."""
    async with HTTPClient(
        base_url="http://127.0.0.1:8080",
        default_headers={"apikey": "key"},
        timeout=60.0,
        transport=httpx.MockTransport(server),
    ) as http:
        provider = EvolutionWhatsAppProvider(
            http, instance="loja", webhook_token="secret"
        )
        (message,) = provider.parse_webhook(
            make_evolution_webhook(
                instance="loja",
                message={"imageMessage": {"caption": "receipt"}},
            ),
            {EVOLUTION_TOKEN_HEADER: "secret"},
        )
        print(message.type, message.text)  # image receipt

        media = await provider.download_media(message)
        print(media.mimetype, len(media.content))  # image/jpeg 10


asyncio.run(main())
```

What to configure on the server:

- **Webhook header.** Evolution does not sign the body. Configure the **instance** webhook to send `X-Webhook-Token`. The global webhook sends no headers, so its requests are refused.
- **Media.** Turn on `DATABASE_SAVE_DATA_NEW_MESSAGE=true`. Without it the server cannot find the message by id, and `download_media` raises `WhatsAppMediaUnavailableError`.

!!! note "`@lid` senders"
    A `@lid` address is an opaque identifier, not a phone number. The adapter takes the number from `key.senderPn` or `key.remoteJidAlt`. If the payload carries neither, the message is dropped with a log warning.

## zap-api: webhook and location

*(since 0.6.0)* `ZapWhatsAppProvider` sits on the [zap client](zap.md). The API key selects the number; `session` is its name:

```python
import asyncio

import httpx
from tempest_integrations.messaging.whatsapp import (
    WhatsAppLocation,
    ZapWhatsAppProvider,
)
from tempest_integrations.messaging.zap import (
    ZAP_WEBHOOK_SIGNATURE_HEADER,
    MessageLocation,
    zap_http_client,
)
from tempest_integrations.testing import make_zap_inbound, sign_zap_webhook


def server(request: httpx.Request) -> httpx.Response:
    """Play the gateway, accepting the send."""
    return httpx.Response(
        202, json={"id": "OUT1", "status": "queued", "deduped": False}
    )


async def main() -> None:
    """Run the example."""
    async with zap_http_client(
        "http://127.0.0.1:3000",
        "<api key>",
        timeout=60.0,
        transport=httpx.MockTransport(server),
    ) as http:
        provider = ZapWhatsAppProvider(http, session="loja", webhook_secret="secret")
        pin = MessageLocation(
            latitude=-5.09, longitude=-42.8, name="Casa", address=None, live=False
        )
        inbound = make_zap_inbound(text=None, location=pin)
        body = inbound.model_dump_json(by_alias=True).encode()
        (message,) = provider.parse_webhook(
            body, {ZAP_WEBHOOK_SIGNATURE_HEADER: sign_zap_webhook(body, "secret")}
        )
        assert message.location is not None
        print(message.type, message.location.name)  # location Casa

        store = WhatsAppLocation(latitude=-5.08, longitude=-42.79, name="Loja Centro")
        result = await provider.send_location(
            message.sender, store, idempotency_key=f"reply-{message.message_id}"
        )
        print(result.message_id)  # OUT1


asyncio.run(main())
```

- **Webhook.** The gateway signs the body with the secret registered for the webhook. The same endpoint receives the status of your sends, which `parse_webhook` returns as `[]`; to read them, use `parse_delivery` from the [zap client](zap.md).
- **A live location** arrives as `LOCATION`, once per update. `message.raw["location"]["live"]` tells you.
- **`0, 0` is refused** by the gateway, with `WhatsAppSendError`.
- **Older gateway.** Without the `/message/send-location` route, sending a location raises `WhatsAppSendError` with `upstream_status` `404`.

## The ninth digit

`sender` holds the digits **as the provider delivered them**, country code included. A Brazilian mobile number may arrive without its ninth digit. Matching it against your records is the service's job:

```python
from tempest_common.http import HTTPClient
from tempest_integrations.messaging.whatsapp import EvolutionWhatsAppProvider
from tempest_integrations.testing.whatsapp import make_evolution_webhook


def brazilian_forms(number: str) -> set[str]:
    """Return a Brazilian mobile number with and without the ninth digit."""
    if number.startswith("55") and len(number) == 12:
        return {number, f"{number[:4]}9{number[4:]}"}
    if number.startswith("55") and len(number) == 13 and number[4] == "9":
        return {number, f"{number[:4]}{number[5:]}"}
    return {number}


provider = EvolutionWhatsAppProvider(
    HTTPClient(base_url="http://127.0.0.1:8080"),
    instance="loja",
    webhook_token="secret",
)
(message,) = provider.parse_webhook(
    make_evolution_webhook(sender_jid="558699990001@s.whatsapp.net"),
    {"X-Webhook-Token": "secret"},
)
print(message.sender)  # 558699990001
print("5586999990001" in brazilian_forms(message.sender))  # True
```

## Location, and when there is none

Each provider declares its `capabilities`. An operation outside them raises `WhatsAppUnsupportedError` before any request. Evolution, the Cloud API and zap-api do everything; the fake accepts a smaller set, to test the other path:

```python
import asyncio

from tempest_integrations.messaging.whatsapp import (
    WhatsAppCapabilityEnum,
    WhatsAppLocation,
    WhatsAppProvider,
    WhatsAppSendResult,
)
from tempest_integrations.testing.whatsapp import FakeWhatsAppProvider


async def send_place(
    provider: WhatsAppProvider, to: str, place: WhatsAppLocation
) -> WhatsAppSendResult:
    """Send a map pin, or a map link where pins are not supported."""
    if WhatsAppCapabilityEnum.SEND_LOCATION in provider.capabilities:
        return await provider.send_location(to, place)
    link = f"https://www.google.com/maps?q={place.latitude},{place.longitude}"
    return await provider.send_text(to, f"{place.name}: {link}")


async def main() -> None:
    """Run the example."""
    place = WhatsAppLocation(latitude=-5.09, longitude=-42.8, name="Downtown store")
    full = FakeWhatsAppProvider()
    limited = FakeWhatsAppProvider(
        capabilities=frozenset(WhatsAppCapabilityEnum)
        - {WhatsAppCapabilityEnum.SEND_LOCATION}
    )
    for provider in (full, limited):
        await send_place(provider, "5586999990001", place)

    print(full.sent[0].kind)  # location
    print(limited.sent[0].text)  # Downtown store: https://www.google.com/maps?q=-5.09,-42.8


asyncio.run(main())
```

The map link is your code, because the wording of a message is a product decision.

## Cloud API: the handshake

When you register the webhook, Meta sends a `GET` with `hub.mode`, `hub.verify_token` and `hub.challenge`. `verify_subscription` checks the token and returns the challenge, which goes back as the response body:

```python
from tempest_common.http import HTTPClient
from tempest_integrations.errors import WhatsAppWebhookSignatureError
from tempest_integrations.messaging.whatsapp import (
    CLOUD_API_BASE_URL,
    CloudApiWhatsAppProvider,
)


def handshake(
    provider: CloudApiWhatsAppProvider, params: dict[str, str]
) -> tuple[int, str]:
    """Answer Meta's GET with a status and a plain text body."""
    try:
        challenge = provider.verify_subscription(params)
    except WhatsAppWebhookSignatureError:
        return 403, ""
    if challenge is None:
        return 400, ""
    return 200, challenge


provider = CloudApiWhatsAppProvider(
    HTTPClient(base_url=CLOUD_API_BASE_URL),
    phone_number_id="1234567890",
    app_secret="app-secret",
    verify_token="verify-me",
)
params = {
    "hub.mode": "subscribe",
    "hub.verify_token": "verify-me",
    "hub.challenge": "1158201444",
}
print(handshake(provider, params))  # (200, '1158201444')
print(handshake(provider, {**params, "hub.verify_token": "no"}))  # (403, '')
print(handshake(provider, {**params, "hub.challenge": "<x>"}))  # (400, '')
```

- A wrong token raises `WhatsAppWebhookSignatureError`: answer `403`.
- A `hub.challenge` that is missing or not all digits returns `None`: answer `400`. Meta only sends digits, and echoing anything else would reflect third-party input.

`verify_subscription` belongs to the Cloud API and is not part of the contract.

## Cloud API: the 24-hour window

The Cloud API only accepts a free-form message within 24 hours of the contact's last one. When Graph refuses the send right away, `WhatsAppOutsideWindowError` is raised. Retrying the same send cannot succeed. The contract has no template send, so a contact outside the window cannot be messaged through it.

```python
import asyncio

import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.errors import WhatsAppOutsideWindowError
from tempest_integrations.messaging.whatsapp import (
    CLOUD_API_BASE_URL,
    CLOUD_API_SIGNATURE_HEADER,
    CloudApiWhatsAppProvider,
)
from tempest_integrations.testing.whatsapp import (
    make_cloud_api_webhook,
    sign_cloud_api_webhook,
)


def graph(request: httpx.Request) -> httpx.Response:
    """Play the Graph API refusing a late message."""
    error = {"code": 131047, "message": "Re-engagement message"}
    return httpx.Response(400, json={"error": error})


async def main() -> None:
    """Run the example."""
    async with HTTPClient(
        base_url=CLOUD_API_BASE_URL,
        default_headers={"Authorization": "Bearer token"},
        transport=httpx.MockTransport(graph),
    ) as http:
        provider = CloudApiWhatsAppProvider(
            http,
            phone_number_id="1234567890",
            app_secret="app-secret",
            verify_token="verify-me",
        )
        body = make_cloud_api_webhook(phone_number_id="1234567890")
        signature = sign_cloud_api_webhook(body, "app-secret")
        (message,) = provider.parse_webhook(
            body, {CLOUD_API_SIGNATURE_HEADER: signature}
        )
        print(message.account, message.sender_name)  # 1234567890 Maria

        try:
            await provider.send_text(message.sender, "Your order has arrived")
        except WhatsAppOutsideWindowError as error:
            print(error.provider_code, error.upstream_status)  # 131047 400


asyncio.run(main())
```

!!! warning "The refusal often arrives later"
    Error `131047` usually comes afterwards, as a failed delivery status, and the adapter ignores statuses. The exception covers only the synchronous refusal: an accepted send may still not be delivered.

`make_cloud_api_webhook` and `sign_cloud_api_webhook` build, in your tests, what Meta would send.

!!! note "`get_status` on the Cloud API"
    `connected` is `True` when Graph's `status` of the number is `CONNECTED`, and `False` for any other value; when the answer lacks the field, it is `True` with `state="ok"`.

## The errors

All of them live in `tempest_integrations.errors`, descend from `WhatsAppError` and carry `provider` and `account`:

| Error | When | `status_code` |
| --- | --- | --- |
| `WhatsAppSendError` | the send was refused or failed | 502 |
| `WhatsAppOutsideWindowError` | 24h window closed (a `WhatsAppSendError`) | 502 |
| `WhatsAppRequestError` | a status or media read failed | 502 |
| `WhatsAppMediaUnavailableError` | no media, or the provider no longer has it | 404 |
| `WhatsAppInvalidRecipientError` | recipient that is not a phone number (JID, letters or no digit) | 400 |
| `WhatsAppWebhookSignatureError` | unauthenticated webhook | 401 |
| `WhatsAppUnsupportedError` | the provider cannot do the operation | 501 |

## Recap

- The service depends on `WhatsAppProvider`; the adapter is chosen in one place.
- Give `parse_webhook` the raw bytes, and check `message.account` before replying.
- Deduplicate by `message_id`, catch the reply's `WhatsAppError` and answer `2xx`.
- Handle `REPLY` by `reply_id` and do not answer `UNKNOWN` as text.
- In synchronous code, build the provider inside the coroutine you run.
- Check `capabilities` before using what may be missing.
- Evolution: header on the instance webhook and `DATABASE_SAVE_DATA_NEW_MESSAGE=true`.
- Cloud API: `verify_subscription` on `GET`, and the 24h window may fail after the send.
- zap-api: a secret on the webhook, and `idempotency_key` to retry a send without duplicating it.
- `FakeWhatsAppProvider` tests the flow without a network.
