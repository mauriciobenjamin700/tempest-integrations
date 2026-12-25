---
description: "Run Apify actors synchronously and read Instagram profiles and posts into typed schemas, with no framework."
---

# Apify

`ApifyClient` runs an [Apify](https://apify.com/) actor and returns the
dataset items. On top of it, `InstagramApifyScraper` reads Instagram profiles
and posts. No extra is needed.

## Run an actor

The token goes in the `Authorization` header, never in the URL. The example
replaces the network with an `httpx.MockTransport`:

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

- `actor_id` accepts `owner/actor`, `owner~actor` or the opaque id. A `..`, an
  extra slash, a space, `?` or `#` raises `ValueError` before any request.
- A network failure, a status outside 2xx, invalid JSON or an answer that is
  not a list of objects raises `ApifyRequestError`. Nothing becomes a silent
  empty list.
- The call is synchronous on Apify: it waits for the actor to finish. The
  default `timeout` is 120 s, and the default policy does not retry on
  `ReadTimeout`: an actor slower than the `timeout` runs once.
- A dropped connection, `429`, `500`, `502`, `503` and `504` are still
  repeated, up to 3 attempts, and each attempt runs the actor. If a second run
  costs more than the failure, pass `retry_policy=RetryPolicy(max_attempts=1)`,
  from `tempest_common.http`.

## Normalize handles

Two pure functions, with no network:

```python
from tempest_integrations.scraping.apify import (
    extract_instagram_username,
    instagram_profile_url,
)

print(extract_instagram_username("https://instagram.com/Padaria.Central/"))  # padaria.central
print(extract_instagram_username("https://instagram.com/reel/abc"))  # None
print(instagram_profile_url("@padaria.central"))  # https://www.instagram.com/padaria.central/
```

`extract_instagram_username` accepts a URL, `@handle`, a bare handle or text
with the URL inside. A route that is not a profile (`p`, `reel`, `stories`,
`explore`...), an e-mail and another domain return `None`.
`instagram_profile_url` raises `ValueError` on what it cannot normalize.

## Profile and posts

`validate_profile` says whether the profile exists. `scrape_profile_posts`
brings the recent posts:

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

A negative count (Apify sends `-1` when likes are hidden) becomes `None`. A
profile with no dataset item comes back with `exists=False`. The default actors
are `apify~instagram-profile-scraper` and `apify~instagram-scraper`; swap them
with `profile_actor_id=` and `post_actor_id=`.

## Recap

- `apify_http_client` + `ApifyClient.run_actor_sync_items` run any actor.
- Every failure becomes `ApifyRequestError`; a bad `actor_id` becomes
  `ValueError`.
- `InstagramApifyScraper` returns profile and post schemas.
- To test without a network, see [Testing with fakes](testing.md).
