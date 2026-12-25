---
description: "WhatsApp through the zap-api gateway: idempotent sending, the fake, webhook signature, status events and the WebSocket flow."
---

# zap (WhatsApp)

`zap-api` is the in-house WhatsApp gateway. The package carries the generated HTTP client, webhook verification and the WebSocket client.

## Send a message

```python
import asyncio

import httpx
from tempest_integrations.messaging.zap import (
    SendTextRequest,
    ZapClient,
    zap_http_client,
)


def gateway(request: httpx.Request) -> httpx.Response:
    """Play the gateway."""
    print(request.url.path)  # /message/send-text
    print(request.headers["x-api-key"], request.headers["idempotency-key"])  # key msg-1
    return httpx.Response(
        202, json={"id": "out-1", "status": "queued", "deduped": False}
    )


async def main() -> None:
    """Run the example."""
    async with zap_http_client(
        "http://127.0.0.1:3000", "key", transport=httpx.MockTransport(gateway)
    ) as http:
        accepted = await ZapClient(http).send_text(
            body=SendTextRequest(to="5511999999999", text="oi"),
            idempotency_key="msg-1",
        )
    print(accepted.id, accepted.status)  # out-1 queued


asyncio.run(main())
```

Authentication is the `x-api-key` header, set by `zap_http_client`. `httpx.MockTransport` plays the gateway; in production, remove `transport`.

**Sending is not delivering.** The `202` says the message was queued. Later states arrive on the webhook. A gateway without persistence answers a null `id` and `status`.

Use a new `idempotency_key` per message and **the same one** when retrying that message. It also covers the automatic retry: the client from `zap_http_client` tries up to 3 times when the answer gets lost, and without the key each attempt can become a message.

## Test without a gateway

`FakeZapClient` is an in-memory `ZapClient`. It covers `send_text` and `get_message_media`:

```python
import asyncio

from tempest_integrations.messaging.zap import SendTextRequest, ZapClient
from tempest_integrations.testing import FakeZapClient


async def notify(client: ZapClient) -> None:
    """Send the same message twice."""
    body = SendTextRequest(to="5511999999999", text="oi")
    first = await client.send_text(body=body, idempotency_key="msg-1")
    second = await client.send_text(body=body, idempotency_key="msg-1")
    print(first.id, first.deduped)  # out-1 False
    print(second.id, second.deduped)  # out-1 True


fake = FakeZapClient()
asyncio.run(notify(fake))
print(len(fake.sent))  # 1
```

## Verify the webhook

Incoming messages and statuses reach the same URL. The `x-zap-signature` header is `sha256=<hex>`, an HMAC of the **raw body**:

```python
from tempest_integrations.messaging.zap import (
    ZapWebhookEventEnum,
    parse_delivery,
    verify_signature,
)
from tempest_integrations.testing import make_zap_inbound, sign_zap_webhook

body: bytes = make_zap_inbound(text="oi").model_dump_json(by_alias=True).encode()
signature: str = sign_zap_webhook(body, "secret")

print(verify_signature(body, signature, "secret"))  # True
print(verify_signature(body + b" ", signature, "secret"))  # False
print(verify_signature(body, None, "secret"))  # False

delivery = parse_delivery(body)
print(delivery.event is ZapWebhookEventEnum.MESSAGE_RECEIVED)  # True
assert delivery.inbound is not None
print(delivery.inbound.chat_key, delivery.inbound.text)  # 5511999999999 oi

unknown = parse_delivery(b'{"event": "message.edited"}')
print(unknown.event, unknown.event_name)  # None message.edited
```

`verify_signature` refuses a header that is absent (`None`, which is what `headers.get` returns) or has no `sha256=` prefix, and refuses everything when the secret is empty or blank.

`parse_delivery` checks nothing: call it afterwards. An unknown event, or a body that does not match its model, does not raise: `event` is `None`. Answer `2xx` and log it, or the gateway re-sends the same bytes.

The same message can arrive more than once: drop repeats by `message_id`, and group conversations by `chat_key`.

The HTTP route is not part of this package: see the [`tempest-fastapi-sdk` recipe](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/zap-inbound/).

## Statuses out of order

```python
from tempest_integrations.messaging.zap import (
    AcceptedResponseStatus,
    is_forward_transition,
    parse_delivery,
)
from tempest_integrations.testing import make_zap_status

stored: AcceptedResponseStatus | str | None = None
for status in (
    AcceptedResponseStatus.DELIVERED,
    AcceptedResponseStatus.SENT,
    AcceptedResponseStatus.READ,
):
    body = make_zap_status(status=status).model_dump_json(by_alias=True).encode()
    callback = parse_delivery(body).status
    assert callback is not None
    if is_forward_transition(stored, callback.status):
        stored = callback.status
    print(callback.status, "->", stored)
```

```text
delivered -> delivered
sent -> delivered
read -> read
```

The late `sent` does not downgrade `delivered`. Store a status only when `is_forward_transition` says it advances.

## WebSocket

Install the `zap-ws` extra (`websockets`):

```bash
uv add "tempest-integrations[zap-ws]"
```

`ZapStream` connects, sends frames and iterates the server's. The example starts a local server in place of the gateway:

```python
import asyncio
import json

from tempest_integrations.messaging.zap_ws import (
    AckFrame,
    ServerMessageFrame,
    SubscribeFrame,
    SubscribeFrameAction,
    ZapStream,
)
from websockets.asyncio.server import ServerConnection, serve


async def gateway(socket: ServerConnection) -> None:
    """Play the gateway."""
    assert json.loads(await socket.recv()) == {"action": "subscribe", "room": "*"}
    await socket.send(json.dumps({"type": "ack", "event": "subscribed", "room": "*"}))
    payload = {
        "remoteJid": "5511999999999@s.whatsapp.net",
        "messageId": "M1",
        "direction": "incoming",
        "text": "oi",
        "mediaType": None,
        "timestamp": "2026-04-21T18:30:00.000Z",
    }
    await socket.send(json.dumps({"type": "message", "payload": payload}))


async def main() -> None:
    """Run the example."""
    async with serve(gateway, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        url = f"ws://127.0.0.1:{port}/ws"
        async with ZapStream(url=url, x_api_key="key") as stream:
            await stream.send(
                SubscribeFrame(action=SubscribeFrameAction.SUBSCRIBE, room="*")
            )
            async for frame in stream:
                if isinstance(frame, AckFrame):
                    print(frame.event, frame.room)  # subscribed *
                elif isinstance(frame, ServerMessageFrame):
                    print(frame.payload.message_id, frame.payload.text)  # M1 oi


asyncio.run(main())
```

Against the real gateway, the default is `ws://127.0.0.1:3000/ws`, with the same key as HTTP.

- You send `SubscribeFrame`, `UnsubscribeFrame` or `SendFrame`.
- You receive `AckFrame`, `ErrorFrame` or `ServerMessageFrame`.
- A message that is not JSON, or of a type the document does not declare, raises `ZapStreamFrameError`, with what arrived in `payload`. The connection stays open: another `async for` goes on from the next message.

### When the connection closes

The client does not reconnect on its own, and how the iteration ends depends on the closing:

| The connection | The iteration |
| --- | --- |
| closes with `1000` (normal) or `1001` (server going away) | ends, with no exception |
| closes with another code | raises `websockets.exceptions.ConnectionClosedError`, with the code in `error.rcvd.code` |
| drops without a goodbye | raises the same exception, with `error.rcvd` set to `None` |

When it raises, wait a little, open another `ZapStream` and send the `SubscribeFrame` again. The `OSError` in the example is the gateway that is not back yet:

```python
import asyncio
import json

from tempest_integrations.messaging.zap_ws import (
    SubscribeFrame,
    SubscribeFrameAction,
    ZapStream,
)
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosedError

codes: list[int] = [1012, 1000]


async def gateway(socket: ServerConnection) -> None:
    """Play a gateway that restarts once."""
    await socket.recv()
    await socket.send(json.dumps({"type": "ack", "event": "subscribed", "room": "*"}))
    await socket.close(codes.pop(0))


async def follow(url: str) -> None:
    """Print the frames, opening the connection again when it breaks."""
    while True:
        try:
            async with ZapStream(url=url, x_api_key="key") as stream:
                await stream.send(
                    SubscribeFrame(action=SubscribeFrameAction.SUBSCRIBE, room="*")
                )
                async for frame in stream:
                    print(type(frame).__name__)  # AckFrame
        except (ConnectionClosedError, OSError) as error:
            print("broke:", type(error).__name__)  # broke: ConnectionClosedError
            await asyncio.sleep(0.1)
        else:
            print("closed by the server")  # closed by the server
            return


async def main() -> None:
    """Run the example."""
    async with serve(gateway, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        await follow(f"ws://127.0.0.1:{port}/ws")


asyncio.run(main())
```

The example stops on the normal closing. If your service should go on listening after a `1001`, reopen there too, instead of the `return`.

The gateway's document does not promise to resend what went by while the connection was down. `ZapClient.get_history` reads the stored conversation with a number.

## Where the clients come from

HTTP is generated from `vendor/zap-openapi.yaml` (27 operations in 0.1.0); the WebSocket, from `vendor/zap-asyncapi.yaml`. There is no public URL: the origin is a running gateway, in the `DEFAULT_SPEC_URL` constant of `scripts/regen_zap.py` (`http://127.0.0.1:3000/openapi.json`) and of `scripts/regen_zap_ws.py` (`.../asyncapi.json`). `ZAP_OPENAPI_URL` and `ZAP_ASYNCAPI_URL` change the address.

```bash
make zap-fetch
make zap-regen
make zap-ws-fetch
make zap-ws-regen
```

## Recap

- `zap_http_client` + `ZapClient`; retry with the same key.
- `verify_signature` over the raw body, then `parse_delivery`.
- Apply a status only when it advances.
- `ZapStream` for the live flow, with the `zap-ws` extra.
