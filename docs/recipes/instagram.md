---
description: "Publique foto, Reel, carrossel e Story no Instagram, com login OAuth, espera do processamento e dublê para teste."
---

# Instagram

`InstagramClient` publica foto, Reel, carrossel e Story. `InstagramOAuthClient`
faz o login e renova o token. Não precisa de extra.

Antes de começar:

- A conta precisa ser **profissional** (Business ou Creator).
- A mídia precisa estar numa **URL HTTPS pública**: é o Instagram que baixa o
  arquivo. Bucket privado funciona com URL assinada que dure mais que a espera.
- Foto é JPEG.

## Publicar

```python
import asyncio

import httpx

from tempest_integrations.social.instagram import (
    InstagramCarouselItemSchema,
    InstagramClient,
    instagram_http_client,
)

CDN: str = "https://cdn.example.com"


def answer(request: httpx.Request) -> httpx.Response:
    """Answer in Instagram's place, with every media ready at once."""
    if request.method == "GET":
        link: str = "https://www.instagram.com/p/abc/"
        return httpx.Response(200, json={"status_code": "FINISHED", "permalink": link})
    return httpx.Response(200, json={"id": "17900000000000001"})


async def main() -> None:
    """Publish one post of each kind."""
    account: str = "17841400000000000"
    http = instagram_http_client("token", transport=httpx.MockTransport(answer))
    async with InstagramClient(http) as client:
        post = await client.publish_image_post(
            account, f"{CDN}/photo.jpg", caption="Novidade", alt_text="Produto novo"
        )
        print(await client.get_media_permalink(post.media_id))  # https://www.instagram.com/p/abc/
        await client.publish_reel(account, f"{CDN}/reel.mp4", caption="Bastidores")
        await client.publish_carousel(
            account,
            [
                InstagramCarouselItemSchema(image_url=f"{CDN}/1.jpg", alt_text="Frente"),
                InstagramCarouselItemSchema(video_url=f"{CDN}/2.mp4"),
            ],
            caption="Frente e verso",
        )
        await client.publish_image_story(account, f"{CDN}/story.jpg")
        await client.publish_video_story(account, f"{CDN}/story.mp4")


asyncio.run(main())
```

Tire o `transport=` para falar com o Instagram de verdade.

| Método | Aceita |
| --- | --- |
| `publish_image_post` | `caption`, `alt_text` |
| `publish_reel` | `caption`, `cover_url` ou `thumb_offset`, `share_to_feed` |
| `publish_carousel` | 2 a 20 itens, `caption`. As fotos são cortadas na proporção da primeira |
| `publish_image_story`, `publish_video_story` | só a mídia |

URL sem HTTPS, `localhost`, IP privado, legenda acima de 2200 caracteres ou
campo que não vale para o tipo dão `ValueError` antes de qualquer requisição.

Com token do **Facebook Login**, passe
`base_url=INSTAGRAM_FACEBOOK_BASE_URL` ao `instagram_http_client`.

## Login e token

```python
import asyncio

import httpx

from tempest_integrations.social.instagram import InstagramOAuthClient


def answer(request: httpx.Request) -> httpx.Response:
    """Answer the token endpoints and the profile."""
    if request.url.path.endswith("/me"):
        return httpx.Response(200, json={"user_id": "17841400000000000"})
    return httpx.Response(200, json={"access_token": "token", "expires_in": 5184000})


async def main() -> None:
    """Build the consent URL and finish the sign-in."""
    redirect: str = "https://app.example.com/instagram/callback"
    async with InstagramOAuthClient(
        client_id="app-id",
        client_secret="app-secret",
        transport=httpx.MockTransport(answer),
    ) as oauth:
        url: str = oauth.authorization_url(redirect_uri=redirect, state="random-state")
        print(url.split("?")[0])  # https://www.instagram.com/oauth/authorize
        short = await oauth.exchange_code("code", redirect_uri=redirect)
        token = await oauth.exchange_long_lived_token(short.access_token)
        profile = await oauth.get_profile(token.access_token)
        print(profile.user_id, token.expires_in // 86400)  # 17841400000000000 60
        token = await oauth.refresh_long_lived_token(token.access_token)


asyncio.run(main())
```

- Guarde `profile.user_id`: é o primeiro argumento de todo método de
  publicação.
- O token dura 60 dias e **não há refresh token**. Renove com
  `refresh_long_lived_token` numa tarefa periódica. Ele aceita o token com mais
  de 24 horas e ainda válido; vencido, só um novo login resolve.
- A callback HTTP, a guarda do `state` e a cifra do token são do seu serviço.

## Vídeo demorado

Todo `publish_*` espera o Instagram processar a mídia, até 5 minutos. Dentro de
uma requisição HTTP isso é demais: publique numa tarefa em segundo plano, ou
separe os passos e guarde o `container_id`, que vale 24 horas.

```python
import asyncio

from tempest_integrations.errors import InstagramMediaProcessingError
from tempest_integrations.testing import FakeInstagramClient


async def main() -> None:
    """Give up waiting, then resume from the same container."""
    account: str = "17841400000000000"
    client = FakeInstagramClient(polls_until_ready=4)
    try:
        await client.publish_reel(account, "https://cdn.example.com/r.mp4", timeout=30)
    except InstagramMediaProcessingError as exc:
        print(exc.reason)  # processing_timeout
        assert exc.container_id is not None
        await client.wait_for_container(exc.container_id)
        await client.publish_container(account, exc.container_id)
    print(len(client.published))  # 1


asyncio.run(main())
```

Num carrossel, `container_id` é o do item que atrasou: publique o carrossel de
novo.

## Quando a resposta se perde

`publish_container` não tem chave de idempotência, então cada requisição sai
**uma vez só**. Num erro de rede ou `5xx` com `exc.container_id`, pergunte antes
de repetir:

```python
from tempest_integrations.errors import InstagramApiError
from tempest_integrations.social.instagram import (
    InstagramContainerStatusEnum,
    InstagramPublisher,
)


async def publish_once(
    client: InstagramPublisher, account: str, container_id: str
) -> None:
    """Publish, and repeat only when the first try did not go out."""
    try:
        await client.publish_container(account, container_id)
    except InstagramApiError as exc:
        unknown: bool = exc.upstream_status is None or exc.upstream_status >= 500
        if not unknown:
            raise
        state = await client.get_container_status(container_id)
        if state.status_code != InstagramContainerStatusEnum.PUBLISHED:
            await client.publish_container(account, container_id)
```

Tipe o seu service com `InstagramPublisher`: aceita o cliente real e o dublê.

## Erros

Toda recusa é uma subclasse de `InstagramApiError`, em
`tempest_integrations.errors`. O `status_code` é o que a **sua** API deve
responder:

| Situação | Exceção | `status_code` |
| --- | --- | --- |
| token inválido ou vencido | `InstagramUnauthorizedError` | 502 |
| falta permissão, conta restrita | `InstagramForbiddenError` | 502 |
| limite de chamadas ou de posts em 24 h | `InstagramRateLimitError`, com `retry_after` quando informado | 503 |
| arquivo recusado ou demorado | `InstagramMediaProcessingError` | 502 |
| outro motivo ou rede | `InstagramApiError` | 502 |

- `exc.reason` diz o motivo: `publishing_limit`, `unsupported_video_format`,
  `invalid_aspect_ratio`, `media_unreachable`, `caption_too_long`...
- O texto da Meta não entra na exceção, porque pode citar o token. Ficam
  `error_code`, `error_subcode` e `fbtrace_id`, que o suporte dela pede.
- A Meta documenta o limite diário ora como 50, ora como 100 posts. Pergunte à
  conta: `await client.get_publishing_limit(account)`.
- Com `enabled=False`, toda operação levanta `IntegrationDisabledError` (`503`).

!!! note "Medido com respostas simuladas"
    Os testes deste pacote rodam sem rede, com as respostas que a documentação
    da Meta mostra para a v27.0. Faça um post de teste na sua conta antes de ir
    para produção.

## Recapitulando

- URL HTTPS pública, conta profissional, foto em JPEG.
- Um método por tipo de post; todos esperam o processamento.
- Token de 60 dias: renove antes de vencer.
- Resposta perdida: confira o container antes de repetir.
- Para testar sem rede, [`FakeInstagramClient`](testing.md#lugares-apify-instagram-e-linkedin).
