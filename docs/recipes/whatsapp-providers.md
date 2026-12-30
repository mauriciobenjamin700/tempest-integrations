---
description: "Um contrato de WhatsApp para Evolution API, Cloud API e zap-api: WhatsAppProvider, webhook, mídia, localização, janela de 24h e FakeWhatsAppProvider."
---

# WhatsApp com vários provedores

Cada gateway de WhatsApp nomeia campos, endpoints e webhooks do seu jeito. Se o bot lê esses nomes, trocar de provedor reescreve o bot. O contrato `WhatsAppProvider` evita isso: o serviço fala com o contrato, e o provedor vira configuração.

O contrato cobre uma conversa um a um: enviar texto, imagem e localização, baixar a mídia recebida, ler o estado da conexão e ler o webhook. Nenhum extra é necessário.

## O contrato

`FakeWhatsAppProvider` implementa o contrato em memória. É o menor jeito de vê-lo:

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
    return await provider.send_text(to, "Olá!")


async def main() -> None:
    """Run the example."""
    provider = FakeWhatsAppProvider()
    (message,) = provider.parse_webhook(
        make_whatsapp_inbound(text="oi"),
        {FAKE_WEBHOOK_TOKEN_HEADER: "fake-token"},
    )
    print(message.sender, message.type, message.text)  # 5586999990001 text oi

    result = await answer(provider, message.sender)
    print(result.provider, result.message_id)  # fake fake-1
    print(provider.sent[0].to, provider.sent[0].text)  # 5586999990001 Olá!


asyncio.run(main())
```

`answer` recebe `WhatsAppProvider`, não uma classe concreta. É isso que o torna portável.

- **Um objeto, um número.** `account` é o nome da instância (Evolution), o `phone_number_id` (Cloud API) ou a sessão (zap-api).
- **Entra um `WhatsAppInboundMessage`**, com os campos da tabela abaixo.
- **Sai um `WhatsAppSendResult`**: `message_id`. Um envio que retorna foi aceito pelo provedor; não quer dizer entregue.
- **Falha é exceção**, sempre um `WhatsAppError`.

Os campos de `WhatsAppInboundMessage`:

| Campo | O que traz |
| --- | --- |
| `provider` | qual provedor entregou (`"evolution"`, `"cloud_api"`, `"zap"`, `"fake"`) |
| `account` | o número que recebeu |
| `message_id` | o id no provedor; é a chave de deduplicação |
| `sender` | o telefone de quem mandou, só dígitos |
| `type` | o tipo, um `WhatsAppMessageTypeEnum` |
| `text` | texto, legenda ou nome do documento, como chegou |
| `reply_id` | o id do botão ou da linha de lista escolhida, ou `""` |
| `location` | a localização compartilhada, ou `None` |
| `mimetype` | o tipo MIME da mídia, ou `""` |
| `file_name` | o nome do arquivo, ou `""` |
| `sender_name` | o nome que o contato usa no WhatsApp, ou `""` |
| `timestamp` | quando foi enviada, ou `None` |
| `raw` | o objeto original do provedor |

Quando o contato toca num botão ou escolhe uma linha de lista, `type` é `REPLY` e a escolha vem em `reply_id`: decida pelo id, não pelo texto. Um tipo de mensagem que o pacote não reconhece chega como `UNKNOWN`, para você saber que o contato mandou algo. Não responda como se fosse texto.

## Os adapters

A escolha do provedor fica num lugar só, e o provedor é montado uma vez, na subida do serviço. No seu serviço, `WhatsAppSettings` é o seu `Settings`:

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

No FastAPI, entre no `async with build(...)` dentro do `lifespan`: o provedor vale enquanto o serviço está de pé, e o `HTTPClient` é fechado no desligamento.

O `HTTPClient` carrega a autenticação: `apikey` na Evolution, `Authorization: Bearer` na Cloud API. Na zap-api, o `zap_http_client` monta o `x-api-key`. O provedor não lê variável de ambiente.

!!! warning "Aumente o `timeout` se você lida com mídia"
    O download de mídia usa o `timeout` do `HTTPClient`, que por padrão é de 10 segundos. Arquivo grande em rede lenta passa disso: configure um valor maior, como o `60.0` do exemplo.

!!! warning "`idempotency_key` só vale na zap-api"
    Evolution e Cloud API não têm chave de idempotência, então os adapters ignoram o argumento e **não repetem** o envio. A zap-api tem: com a chave, o envio é repetido quando a resposta se perde e o gateway descarta a cópia; sem a chave, é tentado uma vez. O `FakeWhatsAppProvider` também deduplica. Para não responder duas vezes, grave o `message_id` recebido e ignore o repetido.

## O endpoint de webhook

O pacote não traz router. Você precisa de uma função que recebe o corpo **cru** (os bytes, antes de qualquer parse) e os headers, e devolve o status:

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
            await provider.send_text(message.sender, f"Recebido em {message.account}")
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
    print(len(first.sent), second.sent[0].text)  # 0 Recebido em loja-norte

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

Capture o `WhatsAppError` da resposta e registre no log. Se ele escapar, o endpoint devolve erro, o provedor reentrega o lote inteiro e as mensagens já respondidas são respondidas de novo. Pelo mesmo motivo, guarde o `message_id` antes de responder e ignore o repetido. O `set` do exemplo vive na memória de um processo: em produção, use um armazenamento compartilhado, como uma constraint única no banco.

No FastAPI, `body` é `await request.body()` e `headers` é `dict(request.headers)`.

Repare no roteamento: `parse_webhook` autentica a requisição, mas **não filtra o número**. Na Cloud API, um app da Meta entrega mensagens de todos os seus `phone_number_id` no mesmo endpoint. Confira `message.account` antes de responder, como o `numbers.get` faz.

!!! warning "Na Evolution, um token por instância pede uma URL por instância"
    O token prova que quem chamou conhece aquele segredo, não que a mensagem é daquela instância. Com tokens diferentes, dê uma URL a cada instância e descarte o que vier com `message.account != receiver.account`.

!!! tip "Responda rápido"
    O exemplo responde dentro do webhook para caber numa tela. Em produção, enfileire a mensagem, devolva `200` e responda no worker.

`parse_webhook` devolve `[]` para tudo que não é uma mensagem nova de um contato: status de entrega, mensagem própria, grupo, edição, reação e mensagem de protocolo. Responda `200` nesses casos também.

## Consumidor síncrono: Django e Celery

O `HTTPClient` embrulha um `httpx.AsyncClient`, e as conexões dele pertencem ao loop de eventos que as abriu. `asyncio.run` cria um loop por chamada, e o `async_to_sync` chamado de código síncrono também roda a corrotina num loop que não é o da próxima chamada. Então monte o `HTTPClient` e o provedor **dentro** da corrotina que você roda, com `async with`, ou seja, a cada task do Celery. Nunca guarde no módulo ou no `AppConfig.ready()` um provedor que envia.

`parse_webhook` é síncrono e não faz I/O: chame direto na view do Django.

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
    print(reply_task(sender, "Olá!"))  # OUT1
    print(reply_task(sender, "Seu pedido chegou"))  # OUT1
```

A view não chama `reply_task` direto: ela enfileira a task (`reply_task.delay(...)` no Celery) e responde `200`. O `HTTPClient` que a view cria só para ler o webhook nunca abre conexão.

## Evolution: webhook e mídia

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
                message={"imageMessage": {"caption": "comprovante"}},
            ),
            {EVOLUTION_TOKEN_HEADER: "secret"},
        )
        print(message.type, message.text)  # image comprovante

        media = await provider.download_media(message)
        print(media.mimetype, len(media.content))  # image/jpeg 10


asyncio.run(main())
```

O que configurar no servidor:

- **Header do webhook.** A Evolution não assina o corpo. Configure o webhook **da instância** para enviar `X-Webhook-Token`. O webhook global não manda header, e as chamadas dele são recusadas.
- **Mídia.** Ligue `DATABASE_SAVE_DATA_NEW_MESSAGE=true`. Sem isso o servidor não acha a mensagem pelo id, e `download_media` levanta `WhatsAppMediaUnavailableError`.

!!! note "Remetente `@lid`"
    Um endereço `@lid` é um identificador opaco, não um telefone. O adapter pega o número em `key.senderPn` ou `key.remoteJidAlt`. Se o payload não traz nenhum dos dois, a mensagem é descartada com um aviso no log.

## zap-api: webhook e localização

*(desde a 0.6.0)* O `ZapWhatsAppProvider` fica sobre o [cliente zap](zap.md). A chave de API escolhe o número; `session` é o nome dele:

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

- **Webhook.** O gateway assina o corpo com o segredo cadastrado no webhook. O mesmo endpoint recebe o estado dos envios, que `parse_webhook` devolve como `[]`; para lê-los, use `parse_delivery` do [cliente zap](zap.md).
- **Localização em tempo real** chega como `LOCATION`, uma vez por atualização. `message.raw["location"]["live"]` diz se é o caso.
- **`0, 0` é recusado** pelo gateway, com `WhatsAppSendError`.
- **Gateway antigo.** Sem a rota `/message/send-location`, o envio de localização levanta `WhatsAppSendError` com `upstream_status` `404`.

## O nono dígito

`sender` são os dígitos **como o provedor entregou**, com o código do país. Um celular brasileiro pode chegar sem o nono dígito. Casar o número com o seu cadastro é trabalho do serviço:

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

## Localização, e quando não há

Cada provedor declara `capabilities`. Uma operação fora delas levanta `WhatsAppUnsupportedError` antes de qualquer requisição. Evolution, Cloud API e zap-api fazem tudo; o dublê aceita um conjunto menor, para testar o outro caminho:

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
    place = WhatsAppLocation(latitude=-5.09, longitude=-42.8, name="Loja Centro")
    full = FakeWhatsAppProvider()
    limited = FakeWhatsAppProvider(
        capabilities=frozenset(WhatsAppCapabilityEnum)
        - {WhatsAppCapabilityEnum.SEND_LOCATION}
    )
    for provider in (full, limited):
        await send_place(provider, "5586999990001", place)

    print(full.sent[0].kind)  # location
    print(limited.sent[0].text)  # Loja Centro: https://www.google.com/maps?q=-5.09,-42.8


asyncio.run(main())
```

O link de mapa é código seu, porque o texto da mensagem é decisão do produto.

## Cloud API: o handshake

Ao cadastrar o webhook, a Meta manda um `GET` com `hub.mode`, `hub.verify_token` e `hub.challenge`. `verify_subscription` confere o token e devolve o desafio, que vai como corpo da resposta:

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

- Token errado levanta `WhatsAppWebhookSignatureError`: responda `403`.
- `hub.challenge` ausente ou que não é só dígitos devolve `None`: responda `400`. A Meta só manda dígitos, e ecoar outra coisa seria refletir entrada de terceiro.

`verify_subscription` é da Cloud API e não faz parte do contrato.

## Cloud API: a janela de 24 horas

A Cloud API só aceita mensagem livre até 24 horas depois da última mensagem do contato. Quando a Graph recusa o envio na hora, sobe `WhatsAppOutsideWindowError`. Repetir o mesmo envio não adianta. O contrato não tem envio de template, então um contato fora da janela não pode ser alcançado por ele.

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
            await provider.send_text(message.sender, "Seu pedido chegou")
        except WhatsAppOutsideWindowError as error:
            print(error.provider_code, error.upstream_status)  # 131047 400


asyncio.run(main())
```

!!! warning "Muitas vezes a recusa chega depois"
    O erro `131047` costuma vir mais tarde, como um status de entrega com falha, e o adapter ignora status. A exceção cobre só a recusa síncrona: um envio aceito ainda pode não ser entregue.

`make_cloud_api_webhook` e `sign_cloud_api_webhook` montam, nos seus testes, o que a Meta mandaria.

!!! note "`get_status` na Cloud API"
    `connected` é `True` quando o `status` do número na Graph é `CONNECTED`, e `False` para qualquer outro valor; se a resposta não traz o campo, é `True` com `state="ok"`.

## Os erros

Todos ficam em `tempest_integrations.errors`, descendem de `WhatsAppError` e trazem `provider` e `account`:

| Erro | Quando | `status_code` |
| --- | --- | --- |
| `WhatsAppSendError` | o envio foi recusado ou falhou | 502 |
| `WhatsAppOutsideWindowError` | janela de 24h fechada (é um `WhatsAppSendError`) | 502 |
| `WhatsAppRequestError` | leitura de estado ou mídia falhou | 502 |
| `WhatsAppMediaUnavailableError` | sem mídia, ou o provedor não a tem mais | 404 |
| `WhatsAppInvalidRecipientError` | destinatário que não é um telefone (JID, letras ou sem dígito) | 400 |
| `WhatsAppWebhookSignatureError` | webhook não autenticado | 401 |
| `WhatsAppUnsupportedError` | o provedor não faz a operação | 501 |

## Recapitulando

- O serviço depende de `WhatsAppProvider`; o adapter é escolhido num lugar só.
- Entregue ao `parse_webhook` os bytes crus, e confira `message.account` antes de responder.
- Deduplique por `message_id`, capture o `WhatsAppError` da resposta e devolva `2xx`.
- Trate `REPLY` pelo `reply_id` e não responda `UNKNOWN` como texto.
- Em código síncrono, monte o provedor dentro da corrotina que você roda.
- Teste `capabilities` antes de usar o que pode faltar.
- Evolution: header no webhook da instância e `DATABASE_SAVE_DATA_NEW_MESSAGE=true`.
- Cloud API: `verify_subscription` no `GET`, e a janela de 24h pode falhar depois do envio.
- zap-api: segredo no webhook, e `idempotency_key` para repetir um envio sem duplicar.
- `FakeWhatsAppProvider` testa o fluxo sem rede.
