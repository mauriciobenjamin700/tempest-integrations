---
description: "Publish photos, Reels, carousels and Stories on Instagram, with OAuth sign-in, processing wait and a fake for tests."
---

# Instagram

`InstagramClient` publishes photos, Reels, carousels and Stories.
`InstagramOAuthClient` signs in and renews the token. No extra needed.

Before you start:

- The account must be **professional** (Business or Creator).
- The media must be at a **public HTTPS URL**: Instagram downloads the file. A
  private bucket works with a signed URL that outlives the wait.
- Photos are JPEG.

## Publish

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
            account, f"{CDN}/photo.jpg", caption="New in", alt_text="New product"
        )
        print(await client.get_media_permalink(post.media_id))  # https://www.instagram.com/p/abc/
        await client.publish_reel(account, f"{CDN}/reel.mp4", caption="Backstage")
        await client.publish_carousel(
            account,
            [
                InstagramCarouselItemSchema(image_url=f"{CDN}/1.jpg", alt_text="Front"),
                InstagramCarouselItemSchema(video_url=f"{CDN}/2.mp4"),
            ],
            caption="Front and back",
        )
        await client.publish_image_story(account, f"{CDN}/story.jpg")
        await client.publish_video_story(account, f"{CDN}/story.mp4")


asyncio.run(main())
```

Drop `transport=` to talk to the real Instagram.

| Method | Takes |
| --- | --- |
| `publish_image_post` | `caption`, `alt_text` |
| `publish_reel` | `caption`, `cover_url` or `thumb_offset`, `share_to_feed` |
| `publish_carousel` | 2 to 20 items, `caption`. Photos are cropped to the proportion of the first |
| `publish_image_story`, `publish_video_story` | only the media |

A URL without HTTPS, `localhost`, a private IP, a caption over 2200 characters or a
field that does not apply to the type raises `ValueError` before any request.

With a **Facebook Login** token, pass
`base_url=INSTAGRAM_FACEBOOK_BASE_URL` to `instagram_http_client`.

## Sign-in and token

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

- Store `profile.user_id`: it is the first argument of every publishing method.
- The token lasts 60 days and **there is no refresh token**. Renew it with
  `refresh_long_lived_token` in a periodic task. It takes a token over 24 hours
  old and still valid; an expired one needs a new sign-in.
- The HTTP callback, keeping the `state` and encrypting the token belong to your
  service.

## Slow video

Every `publish_*` waits for Instagram to process the media, up to 5 minutes. That
is too long inside an HTTP request: publish in a background task, or split the
steps and store the `container_id`, valid for 24 hours.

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

In a carousel, `container_id` is the one of the late item: publish the carousel
again.

## When the answer gets lost

`publish_container` has no idempotency key, so each request goes out **once**. On a
network error or a `5xx` with `exc.container_id`, ask before repeating:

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

Type your service with `InstagramPublisher`: it takes the real client and the fake.

## Errors

Every refusal is a subclass of `InstagramApiError`, in `tempest_integrations.errors`.
`status_code` is what **your** API should answer:

| Situation | Exception | `status_code` |
| --- | --- | --- |
| invalid or expired token | `InstagramUnauthorizedError` | 502 |
| missing permission, restricted account | `InstagramForbiddenError` | 502 |
| limit of calls or of posts in 24 h | `InstagramRateLimitError`, with `retry_after` when informed | 503 |
| refused or slow file | `InstagramMediaProcessingError` | 502 |
| any other reason or the network | `InstagramApiError` | 502 |

- `exc.reason` tells why: `publishing_limit`, `unsupported_video_format`,
  `invalid_aspect_ratio`, `media_unreachable`, `caption_too_long`...
- Meta's text is left out of the exception, because it may quote the token.
  `error_code`, `error_subcode` and `fbtrace_id`, which its support asks for, stay.
- Meta documents the daily limit as 50 in one place and 100 posts in another. Ask
  the account: `await client.get_publishing_limit(account)`.
- With `enabled=False`, every operation raises `IntegrationDisabledError` (`503`).

!!! note "Measured with simulated answers"
    The tests of this package run without network, with the answers Meta's
    documentation shows for v27.0. Publish a test post on your account before going
    to production.

## Recap

- Public HTTPS URL, professional account, JPEG photos.
- One method per kind of post; all of them wait for the processing.
- 60-day token: renew it before it expires.
- Lost answer: check the container before repeating.
- To test without network, [`FakeInstagramClient`](testing.md#places-apify-instagram-and-linkedin).
