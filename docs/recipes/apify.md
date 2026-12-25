---
description: "Rode actors do Apify de forma síncrona e leia perfis e posts do Instagram em schemas tipados, sem framework."
---

# Apify

`ApifyClient` roda um actor do [Apify](https://apify.com/) e devolve os itens
do dataset. Sobre ele, `InstagramApifyScraper` lê perfis e posts do Instagram.
Não precisa de extra.

## Rodar um actor

O token vai no header `Authorization`, nunca na URL. O exemplo troca a rede
por um `httpx.MockTransport`:

```python
import asyncio

import httpx
from pydantic import JsonValue

from tempest_integrations.errors import ApifyRequestError
from tempest_integrations.scraping.apify import ApifyClient, apify_http_client


def answer(request: httpx.Request) -> httpx.Response:
    """Answer like Apify: one actor works, the other is unknown."""
    if "apify~missing" in request.url.path:
        return httpx.Response(
            404, json={"error": {"type": "actor-not-found", "message": "no actor"}}
        )
    print(request.url.path)  # /v2/acts/apify~web-scraper/run-sync-get-dataset-items
    return httpx.Response(201, json=[{"title": "Home"}])


async def main() -> None:
    """Run a good actor and a missing one."""
    http = apify_http_client("apify_api_token", transport=httpx.MockTransport(answer))
    async with ApifyClient(http) as client:
        items: list[dict[str, JsonValue]] = await client.run_actor_sync_items(
            "apify/web-scraper", {"startUrls": [{"url": "https://example.com"}]}
        )
        print(items)  # [{'title': 'Home'}]
        try:
            await client.run_actor_sync_items("apify/missing", {})
        except ApifyRequestError as exc:
            print(exc.upstream_status, exc.upstream_detail)  # 404 actor-not-found: no actor


asyncio.run(main())
```

- O `actor_id` aceita `dono/actor`, `dono~actor` ou o id opaco. Um `..`, barra
  sobrando, espaço, `?` ou `#` levanta `ValueError` antes de qualquer
  requisição.
- Falha de rede, status fora de 2xx, JSON inválido ou resposta que não é lista
  de objetos levanta `ApifyRequestError`. Nada vira lista vazia calada.
- A chamada é síncrona no Apify: ela espera o actor terminar. O `timeout`
  padrão é 120 s, e a política padrão não repete em `ReadTimeout`: um actor
  mais lento que o `timeout` roda uma vez só.
- Conexão derrubada, `429`, `500`, `502`, `503` e `504` ainda são repetidos, até
  3 tentativas, e cada tentativa roda o actor. Se a segunda execução custa mais
  que a falha, passe `retry_policy=RetryPolicy(max_attempts=1)`, de
  `tempest_common.http`.

## Normalizar handles

Duas funções puras, sem rede:

```python
from tempest_integrations.scraping.apify import (
    extract_instagram_username,
    instagram_profile_url,
)

print(extract_instagram_username("https://instagram.com/Padaria.Central/"))  # padaria.central
print(extract_instagram_username("https://instagram.com/reel/abc"))  # None
print(instagram_profile_url("@padaria.central"))  # https://www.instagram.com/padaria.central/
```

`extract_instagram_username` aceita URL, `@handle`, handle puro ou texto com a
URL no meio. Rota que não é perfil (`p`, `reel`, `stories`, `explore`...),
e-mail e outro domínio devolvem `None`. `instagram_profile_url` levanta
`ValueError` no que não der para normalizar.

## Perfil e posts

`validate_profile` diz se o perfil existe. `scrape_profile_posts` traz os
posts recentes:

```python
import asyncio

import httpx

from tempest_integrations.scraping.apify import (
    ApifyClient,
    InstagramApifyScraper,
    InstagramPostSchema,
    apify_http_client,
)


def answer(request: httpx.Request) -> httpx.Response:
    """Answer the profile actor and the post actor."""
    if "profile-scraper" in request.url.path:
        return httpx.Response(201, json=[{"username": "padaria", "followersCount": 2400}])
    return httpx.Response(201, json=[{"shortCode": "CxYz1", "likesCount": -1}])


async def main() -> None:
    """Check the profile, then read its posts."""
    http = apify_http_client("apify_api_token", transport=httpx.MockTransport(answer))
    async with ApifyClient(http) as client:
        scraper: InstagramApifyScraper = InstagramApifyScraper(client)
        profile = await scraper.validate_profile("@padaria")
        print(profile.exists, profile.followers_count)  # True 2400
        posts: list[InstagramPostSchema] = await scraper.scrape_profile_posts(
            profile.username, max_posts=5
        )
        print(posts[0].post_url, posts[0].likes_count)  # https://www.instagram.com/p/CxYz1/ None


asyncio.run(main())
```

Contagem negativa (o Apify manda `-1` quando as curtidas estão ocultas) vira
`None`. Perfil sem item no dataset volta com `exists=False`. Os actors padrão
são `apify~instagram-profile-scraper` e `apify~instagram-scraper`; troque com
`profile_actor_id=` e `post_actor_id=`.

## Recapitulando

- `apify_http_client` + `ApifyClient.run_actor_sync_items` rodam qualquer actor.
- Toda falha vira `ApifyRequestError`; `actor_id` ruim vira `ValueError`.
- `InstagramApifyScraper` devolve schemas de perfil e de post.
- Para testar sem rede, veja [Testes com dublês](testing.md).
