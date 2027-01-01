---
description: "Como instalar o tempest-integrations, qual extra cada provedor pede, o erro que aparece sem ele e como conferir a versão."
---

# Instalação

```bash
uv add tempest-integrations
```

Isso basta para Mercado Pago, Stripe, zap por HTTP, RevenueCat, Apify,
Instagram, LinkedIn e Keycloak. A base depende de `httpx`, `pydantic[email]` e `tempest-common`.

Precisa de Python 3.12 ou mais novo.

## Os extras

Alguns provedores pedem uma biblioteca a mais. Peça só o que usa:

```bash
uv add "tempest-integrations[openpix,places]"
```

| Extra | Instala | Libera |
| --- | --- | --- |
| `openpix` | `cryptography` | verificar a assinatura RSA do webhook da OpenPix |
| `google-drive` | `cryptography`, `pyjwt` | o token de service account do Google Drive |
| `places` | `tempest-geo` | `places.google_places`, `places.gmaps_scraper` e `FakeGmapsScraperClient` |
| `zap-ws` | `websockets` | `messaging.zap_ws` |
| `all` | tudo acima | |

## Sem o extra

O erro aparece em momentos diferentes:

| Falta | Quando falha | Erro |
| --- | --- | --- |
| `openpix` | na primeira chamada de `verify` | `ImportError`: ``Install with `pip install tempest-integrations[openpix]`.`` |
| `google-drive` | ao assinar o primeiro token | `ImportError`: ``Install with `pip install tempest-integrations[google-drive]`.`` |
| `places` | no `import` do módulo | `ImportError`: ``Install with `pip install tempest-integrations[places]`.`` |
| `zap-ws` | no `import` do módulo | `ImportError`: ``Install with `pip install tempest-integrations[zap-ws]`.`` |

O resto do `payment.openpix` e do `storage.google_drive` importa sem extra.

## Google Drive com refresh token

O extra `google-drive` serve à service account. Quem autentica com o refresh
token de um usuário não precisa dele:

```python
import asyncio

import httpx

from tempest_integrations.storage.google_drive import OAuthRefreshTokenProvider


def answer(request: httpx.Request) -> httpx.Response:
    """Play Google's token endpoint, without touching the network."""
    return httpx.Response(200, json={"access_token": "ya29.demo", "expires_in": 3600})


async def main() -> None:
    """Trade a refresh token for an access token."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        provider: OAuthRefreshTokenProvider = OAuthRefreshTokenProvider(
            client_id="id",
            client_secret="secret",
            refresh_token="refresh",
            http_client=http,
        )
        print(await provider.access_token())  # ya29.demo


asyncio.run(main())
```

O `MockTransport` faz o papel do Google, então o programa roda sem rede. Sem o
extra instalado, ele imprime o mesmo token.

## Conferindo

Este programa imprime a versão instalada:

```python
import tempest_integrations

print(tempest_integrations.__version__)
```

E este confere que nenhum framework veio junto:

```python
import sys

import tempest_integrations.payment

print(sorted({"fastapi", "sqlalchemy"} & set(sys.modules)))  # []
```

## Recapitulando

- Python 3.12 ou mais novo.
- A base cobre a maioria dos provedores; `openpix`, `google-drive`, `places` e
  `zap-ws` são extras.
- `places` e `zap-ws` falham no `import`; os outros dois, só no uso.
