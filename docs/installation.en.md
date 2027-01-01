---
description: "How to install tempest-integrations, which extra each provider needs, the error you get without it and how to check the version."
---

# Installation

```bash
uv add tempest-integrations
```

That is enough for Mercado Pago, Stripe, zap over HTTP, RevenueCat, Apify,
Instagram, LinkedIn and Keycloak. The base depends on `httpx`, `pydantic[email]` and `tempest-common`.

You need Python 3.12 or newer.

## The extras

Some providers need one more library. Ask only for what you use:

```bash
uv add "tempest-integrations[openpix,places]"
```

| Extra | Installs | Unlocks |
| --- | --- | --- |
| `openpix` | `cryptography` | verifying the RSA signature of the OpenPix webhook |
| `google-drive` | `cryptography`, `pyjwt` | the Google Drive service account token |
| `places` | `tempest-geo` | `places.google_places`, `places.gmaps_scraper` and `FakeGmapsScraperClient` |
| `zap-ws` | `websockets` | `messaging.zap_ws` |
| `all` | all of the above | |

## Without the extra

The error shows up at different moments:

| Missing | When it fails | Error |
| --- | --- | --- |
| `openpix` | on the first `verify` call | `ImportError`: ``Install with `pip install tempest-integrations[openpix]`.`` |
| `google-drive` | when the first token is signed | `ImportError`: ``Install with `pip install tempest-integrations[google-drive]`.`` |
| `places` | on `import` of the module | `ImportError`: ``Install with `pip install tempest-integrations[places]`.`` |
| `zap-ws` | on `import` of the module | `ImportError`: ``Install with `pip install tempest-integrations[zap-ws]`.`` |

The rest of `payment.openpix` and `storage.google_drive` imports without extras.

## Google Drive with a refresh token

The `google-drive` extra is for the service account. If you authenticate with a
user's refresh token, you do not need it:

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

`MockTransport` plays Google, so the program runs without the network. Without
the extra installed, it prints the same token.

## Checking

This program prints the installed version:

```python
import tempest_integrations

print(tempest_integrations.__version__)
```

And this one checks that no framework came along:

```python
import sys

import tempest_integrations.payment

print(sorted({"fastapi", "sqlalchemy"} & set(sys.modules)))  # []
```

## Recap

- Python 3.12 or newer.
- The base covers most providers; `openpix`, `google-drive`, `places` and
  `zap-ws` are extras.
- `places` and `zap-ws` fail on `import`; the other two only on use.
