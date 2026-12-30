---
description: "WhatsApp pelo gateway zap-api: envio com idempotência, dublê, assinatura do webhook, eventos de status e o fluxo por WebSocket."
---

# zap (WhatsApp)

A `zap-api` é o gateway de WhatsApp da casa. O pacote traz o cliente HTTP gerado, a verificação do webhook e o cliente WebSocket.

## Enviar uma mensagem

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

A autenticação é o header `x-api-key`, posto por `zap_http_client`. O `httpx.MockTransport` faz o papel do gateway; em produção, remova o `transport`.

**Enviar não é entregar.** O `202` diz que a mensagem entrou na fila. Os estados seguintes chegam no webhook. Um gateway sem persistência responde `id` e `status` nulos.

Use uma `idempotency_key` nova por mensagem e **a mesma** ao repetir aquela mensagem. Ela também cobre a repetição automática: o cliente de `zap_http_client` tenta até 3 vezes quando a resposta se perde, e sem a chave cada tentativa pode virar uma mensagem.

## Grupo, status e prévia de link

*(desde a 0.4.0)* O `send_text` manda para uma pessoa com `to` ou para um grupo com `chat`. O `send_status` publica no status, visto só por quem está em `recipients`:

```python
import asyncio

from tempest_integrations.messaging.zap import (
    SendStatusRequest,
    SendTextRequest,
    ZapClient,
)
from tempest_integrations.testing import FakeZapClient

LINK: str = "https://example.com/share/42"


async def publish(client: ZapClient) -> None:
    """Send one link to a person, a group and the status."""
    await client.send_text(
        body=SendTextRequest(to="5511999999999", text=LINK),
        idempotency_key="share-42-person",
    )
    await client.send_text(
        body=SendTextRequest(chat="120363000000000000@g.us", text=LINK),
        idempotency_key="share-42-group",
    )
    await client.send_status(
        body=SendStatusRequest(text=LINK, recipients=["5511999999999"]),
        idempotency_key="share-42-status",
    )


fake = FakeZapClient()
asyncio.run(publish(fake))
print([item.to for item in fake.sent])  # ['5511999999999', '120363000000000000@g.us']
print(fake.statuses[0].recipients)  # ('5511999999999',)
```

- **Grupo:** `chat` é o JID `...@g.us` que o webhook entrega em `message.from_`. Vale também para imagem, vídeo, áudio e documento. Mande `to` **ou** `chat`: os dois, ou nenhum, é `400`.
- **Status:** só texto, com até 256 números em `recipients`. No webhook, o `kind` é `ZapOutboundKindEnum.STATUS`.
- **Prévia:** com uma URL no texto, o gateway busca a primeira e monta o cartão com as tags Open Graph da página (`og:title`, `og:description` e `og:image`). Se a página não responde, a mensagem sai sem o cartão. `link_preview=False` desliga a busca. A página precisa estar num endereço público: o gateway não busca em `localhost` nem em rede privada.

Quem escreveu num grupo está em `message.participant`, e `message.chat_type` separa grupo de conversa particular. Um gateway anterior a esses campos deixa os dois em `None`, e o `send_status` depende de um gateway que já tenha a rota `/message/send-status`.

## Localização

*(desde a 0.6.0)* `send_location` manda um ponto no mapa, para uma pessoa (`to`) ou um grupo (`chat`). A localização que o contato manda chega em `message.location`:

```python
import asyncio

from tempest_integrations.messaging.zap import (
    MessageLocation,
    SendLocationRequest,
    ZapClient,
    parse_delivery,
)
from tempest_integrations.testing import FakeZapClient, make_zap_inbound


async def send_store(client: ZapClient, to: str) -> None:
    """Send the pin of the store."""
    await client.send_location(
        body=SendLocationRequest(
            to=to,
            latitude=-5.0892,
            longitude=-42.8019,
            name="Loja Centro",
            address="Av. Frei Serafim, 2000",
        ),
        idempotency_key="store-pin-1",
    )


fake = FakeZapClient()
asyncio.run(send_store(fake, "5511999999999"))
print(fake.locations[0].body.name)  # Loja Centro

pin = MessageLocation(
    latitude=-5.09, longitude=-42.8, name=None, address=None, live=False
)
received = make_zap_inbound(text=None, location=pin)
inbound = parse_delivery(received.model_dump_json(by_alias=True).encode()).inbound
assert inbound is not None and inbound.location is not None
print(inbound.location.latitude, inbound.location.live)  # -5.09 False
```

- **`name` e `address`** são opcionais no envio. Na recepção, vêm `None` quando o contato não os mandou.
- **`live`** é `True` numa localização em tempo real: ela se repete a cada atualização. O envio só faz ponto fixo.
- **`0, 0`** é recusado com `400`, e nunca é entregue.
- **Onde aparece:** no webhook, no WebSocket, no histórico da conversa e nas mensagens de grupo. É `None` em toda mensagem que não é localização e num gateway anterior ao campo. O `send_location` depende de um gateway que já tenha a rota `/message/send-location`.

## Testar sem gateway

`FakeZapClient` é um `ZapClient` em memória. Ele cobre `send_text`, `send_status`, `send_location` e `get_message_media`:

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

## Verificar o webhook

Mensagens recebidas e estados chegam na mesma URL. O header `x-zap-signature` é `sha256=<hex>`, um HMAC do **corpo cru**:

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

`verify_signature` recusa um header ausente (`None`, o que `headers.get` devolve) ou sem o prefixo `sha256=`, e recusa tudo quando o segredo está vazio ou em branco.

`parse_delivery` não confere nada: chame-o depois. Evento desconhecido ou corpo que não bate com o modelo não levanta: `event` vem `None`. Responda `2xx` e registre, senão o gateway reenvia os mesmos bytes.

A mesma mensagem pode chegar mais de uma vez: descarte por `message_id`, e agrupe conversas por `chat_key`.

A rota HTTP não faz parte deste pacote: veja a [receita do `tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/zap-inbound/).

## Estados fora de ordem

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

O `sent` atrasado não rebaixa o `delivered`. Grave o estado só quando `is_forward_transition` disser que avança.

## WebSocket

Instale o extra `zap-ws` (`websockets`):

```bash
uv add "tempest-integrations[zap-ws]"
```

`ZapStream` conecta, envia frames e itera os do servidor. O exemplo sobe um servidor local no lugar do gateway:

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

Contra o gateway real, o padrão é `ws://127.0.0.1:3000/ws`, com a mesma chave do HTTP.

- Você envia `SubscribeFrame`, `UnsubscribeFrame` ou `SendFrame`.
- Chegam `AckFrame`, `ErrorFrame` ou `ServerMessageFrame`.
- Uma mensagem que não é JSON, ou de um tipo que o documento não declara, levanta `ZapStreamFrameError`, com o que chegou em `payload`. A conexão continua aberta: outro `async for` segue da mensagem seguinte.

### Quando a conexão fecha

O cliente não reconecta sozinho, e o fim da iteração depende do fechamento:

| A conexão | A iteração |
| --- | --- |
| fecha com `1000` (normal) ou `1001` (servidor saindo do ar) | termina, sem exceção |
| fecha com outro código | levanta `websockets.exceptions.ConnectionClosedError`, com o código em `error.rcvd.code` |
| cai sem se despedir | levanta a mesma exceção, com `error.rcvd` igual a `None` |

Quando ela levanta, espere um pouco, abra outro `ZapStream` e mande o `SubscribeFrame` de novo. O `OSError` do exemplo é o gateway que ainda não voltou:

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

O exemplo para no fechamento normal. Se o seu serviço deve continuar ouvindo depois de um `1001`, reabra ali também, no lugar do `return`.

O documento do gateway não promete reenviar o que passou com a conexão fora. `ZapClient.get_history` lê a conversa guardada com um número.

## De onde vêm os clientes

O HTTP é gerado de `vendor/zap-openapi.yaml` (34 operações na 0.4.0); o WebSocket, de `vendor/zap-asyncapi.yaml`. Não há URL pública: a origem é um gateway rodando, na constante `DEFAULT_SPEC_URL` de `scripts/regen_zap.py` (`http://127.0.0.1:3000/openapi.json`) e de `scripts/regen_zap_ws.py` (`.../asyncapi.json`). `ZAP_OPENAPI_URL` e `ZAP_ASYNCAPI_URL` trocam o endereço.

```bash
make zap-fetch
make zap-regen
make zap-ws-fetch
make zap-ws-regen
```

## Recapitulando

- `zap_http_client` + `ZapClient`; repita com a mesma chave.
- `verify_signature` sobre o corpo cru, depois `parse_delivery`.
- Aplique estado só quando avança.
- `ZapStream` para o fluxo ao vivo, com o extra `zap-ws`.
