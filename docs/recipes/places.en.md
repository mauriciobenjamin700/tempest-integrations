---
description: "Search places with the Google Places API or a google-maps-scraper sidecar through the same contract, with no framework."
---

# Places

Two clients search places around a point: `GooglePlacesClient`, Google's paid
API, and `GmapsScraperClient`, which talks to a `gosom/google-maps-scraper`
sidecar you host. Both follow `tempest-geo`'s `PlacesBackend` and return
`PlaceSchema`.

```bash
uv add "tempest-integrations[places]"
```

## Google Places

`google_places_http_client` puts the key in the `X-Goog-Api-Key` header, never
in the URL. The `nearby` function below accepts any `PlacesBackend`. The
network is an `httpx.MockTransport`:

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

What the client does:

- `search_nearby` asks only for the fields in `DEFAULT_NEARBY_FIELD_MASK`, to
  keep the bill predictable. Pass `field_mask=` to ask for others.
- `max_results` goes from 1 to 20; `included_types` are Google types, such as
  `("restaurant", "cafe")`.
- `get_place_details` and `get_place_website` return `None` on a `404`. The
  default details mask does not ask for the position, so `coordinate` is `None`.
- A refusal from Google, a network failure and invalid JSON raise
  `GooglePlacesError`, with `upstream_status` and `reason`.

## google-maps-scraper

The sidecar works by **job**: the client creates it, waits for it to finish,
downloads the CSV and deletes the job. Here `included_types` are **search
keywords**, not Google types. Keep that in mind when swapping backends.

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

Both jobs print `job deleted`: the `DELETE` runs when the job fails too. What
else is worth knowing:

- Every job goes out with `fast_mode=True` and `email=False`, with no
  `proxies`.
- `max_time_seconds` is at least 180. `wait_seconds` (default 600) is the
  client's deadline; past it, `GmapsScraperJobError` with `reason="timeout"`.
- An HTTP status outside 2xx surfaces as `httpx.HTTPStatusError`, not as a
  package error.
- Without `included_types` or `default_keywords`, `search_nearby` raises
  `ValueError`.
- The parser drops rows with no `place_id`, title or coordinate, and
  duplicates.

If you already have the CSV, use `parse_gmaps_csv`, with no network or sidecar.

## Recap

- Both clients satisfy `PlacesBackend` and return `PlaceSchema`.
- The meaning of `included_types` differs between them.
- Google fails with `GooglePlacesError`; the scraper with
  `GmapsScraperJobError` or `httpx.HTTPStatusError`.
- To test without a network, see [Testing with fakes](testing.md).
