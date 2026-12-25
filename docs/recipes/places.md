---
description: "Busque lugares com a Google Places API ou com um sidecar do google-maps-scraper pelo mesmo contrato, sem framework."
---

# Lugares

Dois clientes buscam lugares ao redor de um ponto: `GooglePlacesClient`, a API
paga do Google, e `GmapsScraperClient`, que fala com um sidecar
`gosom/google-maps-scraper` que você hospeda. Os dois seguem o `PlacesBackend`
do `tempest-geo` e devolvem `PlaceSchema`.

```bash
uv add "tempest-integrations[places]"
```

## Google Places

`google_places_http_client` põe a chave no header `X-Goog-Api-Key`, nunca na
URL. A função `nearby` abaixo aceita qualquer `PlacesBackend`. A rede é um
`httpx.MockTransport`:

```python
import asyncio

import httpx
from tempest_geo import Coordinate, PlacesBackend

from tempest_integrations.places.google_places import (
    GooglePlacesClient,
    google_places_http_client,
)


def answer(request: httpx.Request) -> httpx.Response:
    """Answer like Google Places."""
    if request.method == "GET":
        return httpx.Response(404, json={"error": {"status": "NOT_FOUND"}})
    print(request.headers["X-Goog-FieldMask"].split(",")[0])  # places.id
    return httpx.Response(
        200,
        json={
            "places": [
                {
                    "id": "ChIJ1",
                    "displayName": {"text": "Padaria Central"},
                    "location": {"latitude": -5.0892, "longitude": -42.8019},
                }
            ]
        },
    )


async def nearby(backend: PlacesBackend, center: Coordinate) -> list[str]:
    """Return the names found by any places backend."""
    return [place.name for place in await backend.search_nearby(center, radius_m=500)]


async def main() -> None:
    """Search nearby, then ask for a place that does not exist."""
    http = google_places_http_client("api-key", transport=httpx.MockTransport(answer))
    places: GooglePlacesClient = GooglePlacesClient(http)
    center: Coordinate = Coordinate(latitude=-5.0892, longitude=-42.8019)
    print(await nearby(places, center))  # ['Padaria Central']
    print(await places.get_place_details("ChIJ404"))  # None
    await http.aclose()


asyncio.run(main())
```

O que o cliente faz:

- `search_nearby` pede só os campos de `DEFAULT_NEARBY_FIELD_MASK`, para
  controlar o custo. Passe `field_mask=` para pedir outros.
- `max_results` vai de 1 a 20; `included_types` são tipos do Google, como
  `("restaurant", "cafe")`.
- `get_place_details` e `get_place_website` devolvem `None` num `404`. A
  máscara padrão de detalhes não pede a posição, então `coordinate` vem `None`.
- Recusa do Google, falha de rede e JSON inválido levantam
  `GooglePlacesError`, com `upstream_status` e `reason`.

## google-maps-scraper

O sidecar trabalha por **job**: o cliente cria o job, espera terminar, baixa o
CSV e apaga o job. Aqui os `included_types` são **palavras de busca**, não
tipos do Google. Troque de backend sabendo disso.

```python
import asyncio

import httpx
from tempest_geo import Coordinate

from tempest_integrations.errors import GmapsScraperJobError
from tempest_integrations.places.gmaps_scraper import (
    GmapsScraperClient,
    gmaps_scraper_http_client,
)

CSV: str = (
    "place_id,title,latitude,longitude,phone\n"
    "ChIJ1,Padaria Central,-5.0892,-42.8019,(86)99407-0266\n"
)
statuses: list[str] = ["ok", "failed"]


def answer(request: httpx.Request) -> httpx.Response:
    """Answer like the scraper sidecar."""
    if request.method == "DELETE":
        print("job deleted")  # job deleted
        return httpx.Response(200)
    if request.method == "POST":
        return httpx.Response(201, json={"id": "job-1"})
    if request.url.path.endswith("/download"):
        return httpx.Response(200, text=CSV)
    return httpx.Response(200, json={"status": statuses.pop(0)})


async def main() -> None:
    """Run one job that succeeds and one that fails."""
    http = gmaps_scraper_http_client(
        "http://gmaps-scraper:8080", transport=httpx.MockTransport(answer)
    )
    scraper: GmapsScraperClient = GmapsScraperClient(
        http, default_keywords=("padaria",), poll_seconds=0.01
    )
    center: Coordinate = Coordinate(latitude=-5.0892, longitude=-42.8019)
    found = await scraper.search_nearby(center)
    print(found[0].phone)  # +55 86 99407-0266
    try:
        await scraper.search_nearby(center)
    except GmapsScraperJobError as exc:
        print(exc.status)  # failed
    await http.aclose()


asyncio.run(main())
```

Os dois jobs imprimem `job deleted`: o `DELETE` roda também quando o job
falha. O que mais vale saber:

- Todo job sai com `fast_mode=True` e `email=False`, sem `proxies`.
- `max_time_seconds` é no mínimo 180. `wait_seconds` (padrão 600) é o prazo do
  cliente; estourou, `GmapsScraperJobError` com `reason="timeout"`.
- Um status HTTP fora de 2xx sobe como `httpx.HTTPStatusError`, não como erro
  do pacote.
- Sem `included_types` nem `default_keywords`, `search_nearby` levanta
  `ValueError`.
- O parser descarta linha sem `place_id`, título ou coordenada, e repetidas.

Quem já tem o CSV usa `parse_gmaps_csv`, sem rede nem sidecar.

## Recapitulando

- Os dois clientes satisfazem `PlacesBackend` e devolvem `PlaceSchema`.
- O significado de `included_types` muda de um para o outro.
- Google falha com `GooglePlacesError`; o scraper, com `GmapsScraperJobError`
  ou `httpx.HTTPStatusError`.
- Para testar sem rede, veja [Testes com dublês](testing.md).
