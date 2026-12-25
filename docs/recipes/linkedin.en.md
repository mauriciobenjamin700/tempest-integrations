---
description: "Run LinkedIn's OAuth sign-in and publish text, article and image posts through the Posts API, with no framework."
---

# LinkedIn

`LinkedInOAuthClient` runs the OAuth 2.0 sign-in and `LinkedInClient`
publishes, deletes posts and uploads images. No extra is needed. The HTTP
callback and keeping the `state` are your service's job.

## Sign-in and author URN

Three steps: build the consent URL, exchange the `code` for a token and read
`userinfo`. The default scopes are the personal ones; to publish as a page,
pass `LINKEDIN_ORGANIZATION_SCOPES`, which needs the Community Management
product approved on the app.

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

## Publish

`linkedin_http_client` sets the required headers: `Authorization`,
`LinkedIn-Version` (`YYYYMM`, default `202505`) and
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

- `upload_image` runs the two steps of the Images API (initialize and send the
  bytes) and returns the `urn:li:image:...`.
- `article=` (`LinkedInArticleContentSchema`) and `media_urn=` do not go
  together, and `alt_text` without `media_urn` is refused: `ValueError` before
  the request.
- `delete_post` percent-encodes the URN, as Rest.li 2.0 requires.

## When the answer gets lost

The `POST` that creates the post carries no idempotency key. That is why
`linkedin_http_client` sends each request **once**, and repeating is your
decision:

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

- `httpx.ConnectError` and `httpx.ConnectTimeout` in `exc.__cause__`: LinkedIn
  received nothing. You can repeat.
- Any other network failure, or a `5xx`: the post **may exist**. Check the
  profile or the page before publishing again.
- `upload_image` does not repeat either. Calling it again asks for another URN,
  and the first one stays unused.

To repeat anyway, pass the policy:
`linkedin_http_client(token, retry_policy=RetryPolicy())`, from
`tempest_common.http`. It applies to every call, `publish_post` included. An
`HTTPClient` you built yourself keeps its own policy.

## Errors

Every refusal is a subclass of `LinkedInApiError`, in
`tempest_integrations.errors`. `status_code` is what **your** API should
answer:

| LinkedIn | Exception | `status_code` |
| --- | --- | --- |
| `401` | `LinkedInUnauthorizedError` | 502 |
| `403` | `LinkedInForbiddenError` | 502 |
| `429` | `LinkedInRateLimitError`, with `retry_after` | 503 |
| other status or network | `LinkedInApiError` | 502 |

`401` becomes `502` so an expired LinkedIn token does not look like your
user's session expiring. With `enabled=False` on the client, every operation
raises `IntegrationDisabledError` (`503`).

## Recap

- `LinkedInOAuthClient` gives the URL, the token and the `person_urn`.
- `linkedin_http_client` + `LinkedInClient` publish, upload images and delete.
- Nothing is repeated on its own: a lost answer may be a published post.
- Errors form the `LinkedInApiError` hierarchy.
- To test without a network, see [Testing with fakes](testing.md).
