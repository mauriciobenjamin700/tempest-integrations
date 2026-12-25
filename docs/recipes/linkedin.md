---
description: "Faça o login OAuth do LinkedIn e publique texto, artigo e imagem pela Posts API, sem framework."
---

# LinkedIn

`LinkedInOAuthClient` faz o login OAuth 2.0 e `LinkedInClient` publica, apaga
posts e envia imagens. Não precisa de extra. A callback HTTP e a guarda do
`state` são do seu serviço.

## Login e URN do autor

Três passos: montar a URL de consentimento, trocar o `code` por token e ler o
`userinfo`. Os escopos padrão são os pessoais; para publicar como página,
passe `LINKEDIN_ORGANIZATION_SCOPES`, que exige o produto Community Management
aprovado no app.

```python
import asyncio

import httpx

from tempest_integrations.social.linkedin import LinkedInOAuthClient


def answer(request: httpx.Request) -> httpx.Response:
    """Answer the token and userinfo endpoints."""
    if request.url.path.endswith("/accessToken"):
        return httpx.Response(200, json={"access_token": "token", "expires_in": 5184000})
    return httpx.Response(200, json={"sub": "abc123"})


async def main() -> None:
    """Build the consent URL and finish the sign-in."""
    redirect: str = "https://app.example.com/linkedin/callback"
    async with LinkedInOAuthClient(
        client_id="app-id",
        client_secret="app-secret",
        transport=httpx.MockTransport(answer),
    ) as oauth:
        url: str = oauth.authorization_url(redirect_uri=redirect, state="random-state")
        print(url.split("scope=")[1])  # openid+profile+w_member_social
        token = await oauth.exchange_code("code", redirect_uri=redirect)
        userinfo = await oauth.get_userinfo(token.access_token)
        print(userinfo.person_urn)  # urn:li:person:abc123


asyncio.run(main())
```

## Publicar

`linkedin_http_client` monta os headers exigidos: `Authorization`,
`LinkedIn-Version` (`YYYYMM`, padrão `202505`) e
`X-Restli-Protocol-Version: 2.0.0`.

```python
import asyncio

import httpx

from tempest_integrations.errors import LinkedInRateLimitError
from tempest_integrations.social.linkedin import (
    LinkedInClient,
    linkedin_http_client,
)

UPLOAD_URL: str = "https://upload.example.com/image"
calls: list[str] = []


def answer(request: httpx.Request) -> httpx.Response:
    """Answer the Posts and Images APIs."""
    calls.append(f"{request.method} {request.url.raw_path.decode()}")
    if request.url.path == "/rest/images":
        value = {"uploadUrl": UPLOAD_URL, "image": "urn:li:image:C4D"}
        return httpx.Response(200, json={"value": value})
    if request.url.path == "/rest/posts" and len(calls) > 4:
        return httpx.Response(429, headers={"Retry-After": "60"})
    return httpx.Response(201, headers={"x-restli-id": "urn:li:share:1"})


async def main() -> None:
    """Upload, publish, delete, then hit the rate limit."""
    http = linkedin_http_client("token", transport=httpx.MockTransport(answer))
    author: str = "urn:li:person:abc123"
    async with LinkedInClient(http) as client:
        image: str = await client.upload_image(author, b"png", content_type="image/png")
        post = await client.publish_post(
            author, "Release is out.", media_urn=image, alt_text="Diagram"
        )
        print(post.post_urn)  # urn:li:share:1
        await client.delete_post(post.post_urn)
        print(calls[-1])  # DELETE /rest/posts/urn%3Ali%3Ashare%3A1
        try:
            await client.publish_post(author, "One more")
        except LinkedInRateLimitError as exc:
            print(exc.status_code, exc.retry_after)  # 503 60.0


asyncio.run(main())
```

- `upload_image` faz os dois passos da Images API (iniciar e enviar os bytes)
  e devolve o `urn:li:image:...`.
- `article=` (`LinkedInArticleContentSchema`) e `media_urn=` não vão juntos, e
  `alt_text` sem `media_urn` é recusado: `ValueError` antes da requisição.
- `delete_post` codifica o URN, como o Rest.li 2.0 exige.

## Quando a resposta se perde

O `POST` que cria o post não leva chave de idempotência. Por isso
`linkedin_http_client` manda cada requisição **uma vez só**, e quem decide
repetir é você:

```python
import asyncio

import httpx

from tempest_integrations.errors import LinkedInApiError
from tempest_integrations.social.linkedin import (
    LinkedInClient,
    linkedin_http_client,
)

received: list[str] = []


def lose_the_answer(request: httpx.Request) -> httpx.Response:
    """Receive the post and never answer."""
    received.append(request.url.path)
    raise httpx.ReadTimeout("no answer", request=request)


async def main() -> None:
    """Publish once and look at why it failed."""
    http = linkedin_http_client("token", transport=httpx.MockTransport(lose_the_answer))
    async with LinkedInClient(http) as client:
        try:
            await client.publish_post("urn:li:person:abc123", "Release is out.")
        except LinkedInApiError as exc:
            print(exc.details["reason"])  # network_error
            never_received: bool = isinstance(
                exc.__cause__, (httpx.ConnectError, httpx.ConnectTimeout)
            )
            print(never_received)  # False
    print(len(received))  # 1


asyncio.run(main())
```

- `httpx.ConnectError` e `httpx.ConnectTimeout` em `exc.__cause__`: o LinkedIn
  não recebeu nada. Pode repetir.
- Qualquer outra falha de rede, ou um `5xx`: o post **pode existir**. Confira o
  perfil ou a página antes de publicar de novo.
- `upload_image` também não repete. Chamar de novo pede outro URN, e o primeiro
  fica sem uso.

Para repetir assim mesmo, passe a política:
`linkedin_http_client(token, retry_policy=RetryPolicy())`, de
`tempest_common.http`. Ela vale para toda chamada, inclusive `publish_post`. Um
`HTTPClient` montado por você fica com a política dele.

## Erros

Toda recusa é uma subclasse de `LinkedInApiError`, em
`tempest_integrations.errors`. O `status_code` é o que a **sua** API deve
responder:

| LinkedIn | Exceção | `status_code` |
| --- | --- | --- |
| `401` | `LinkedInUnauthorizedError` | 502 |
| `403` | `LinkedInForbiddenError` | 502 |
| `429` | `LinkedInRateLimitError`, com `retry_after` | 503 |
| outro status ou rede | `LinkedInApiError` | 502 |

O `401` vira `502` para o token do LinkedIn vencido não parecer a sessão do
seu usuário vencida. Com `enabled=False` no cliente, toda operação levanta
`IntegrationDisabledError` (`503`).

## Recapitulando

- `LinkedInOAuthClient` dá a URL, o token e o `person_urn`.
- `linkedin_http_client` + `LinkedInClient` publicam, enviam imagem e apagam.
- Nada é repetido sozinho: resposta perdida pode ser post publicado.
- Os erros formam a hierarquia `LinkedInApiError`.
- Para testar sem rede, veja [Testes com dublês](testing.md).
