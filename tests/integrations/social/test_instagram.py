"""Offline tests for Instagram OAuth, publishing and FakeInstagramClient."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tempest_integrations.errors import (
    InstagramApiError,
    InstagramForbiddenError,
    InstagramMediaProcessingError,
    InstagramRateLimitError,
    InstagramUnauthorizedError,
    IntegrationDisabledError,
)
from tempest_integrations.social.instagram import (
    INSTAGRAM_FACEBOOK_BASE_URL,
    InstagramCarouselItemSchema,
    InstagramClient,
    InstagramContainerCreateSchema,
    InstagramContainerStatusEnum,
    InstagramMediaTypeEnum,
    InstagramOAuthClient,
    InstagramShortLivedTokenSchema,
    InstagramTokenSchema,
    instagram_http_client,
    validate_public_media_url,
)
from tempest_integrations.testing import FakeInstagramClient

ACCOUNT: str = "17841400000000000"
PHOTO: str = "https://cdn.example.com/photo.jpg"
VIDEO: str = "https://cdn.example.com/video.mp4"
REDIRECT: str = "https://app.example.com/instagram/callback"


class Server:
    """A small Instagram: containers finish after ``polls`` status checks."""

    def __init__(self, *, polls: int = 0, final: str = "FINISHED") -> None:
        self.polls: int = polls
        self.final: str = final
        self.requests: list[httpx.Request] = []
        self.created: list[dict[str, Any]] = []
        self.checks: dict[str, int] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Answer one request."""
        self.requests.append(request)
        path: str = request.url.path
        if path.endswith("/media"):
            self.created.append(json.loads(request.content))
            return httpx.Response(200, json={"id": str(100 + len(self.created))})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "900"})
        if path.endswith("/content_publishing_limit"):
            config = {"quota_total": 50, "quota_duration": 86400}
            return httpx.Response(
                200, json={"data": [{"quota_usage": 2, "config": config}]}
            )
        if request.url.params.get("fields") == "permalink":
            return httpx.Response(200, json={"permalink": "https://instagram.com/p/x"})
        container: str = path.rsplit("/", 1)[1]
        self.checks[container] = self.checks.get(container, 0) + 1
        done: bool = self.checks[container] > self.polls
        return httpx.Response(
            200, json={"status_code": self.final if done else "IN_PROGRESS"}
        )


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], *, enabled: bool = True
) -> InstagramClient:
    """Build a client that answers from ``handler``."""
    http = instagram_http_client("tok3n", transport=httpx.MockTransport(handler))
    return InstagramClient(http, enabled=enabled)


@pytest.fixture
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the pauses between status checks instead of sleeping."""
    slept: list[float] = []

    async def sleep(_: InstagramClient, seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(InstagramClient, "_sleep", sleep)
    monkeypatch.setattr(InstagramClient, "_clock", lambda _: sum(slept))
    return slept


class TestPublishing:
    """The requests each kind of post sends."""

    async def test_image_post(self) -> None:
        server = Server()
        async with make_client(server) as client:
            post = await client.publish_image_post(
                ACCOUNT, PHOTO, caption="Hi", alt_text="A cat"
            )
        assert (post.media_id, post.container_id) == ("900", "101")
        assert server.created == [
            {"image_url": PHOTO, "caption": "Hi", "alt_text": "A cat"}
        ]
        assert [(r.method, r.url.path) for r in server.requests] == [
            ("POST", f"/v27.0/{ACCOUNT}/media"),
            ("GET", "/v27.0/101"),
            ("POST", f"/v27.0/{ACCOUNT}/media_publish"),
        ]
        assert json.loads(server.requests[2].content) == {"creation_id": "101"}
        for request in server.requests:
            assert request.headers["authorization"] == "Bearer tok3n"
            assert "tok3n" not in str(request.url)

    async def test_reel(self) -> None:
        server = Server()
        async with make_client(server) as client:
            await client.publish_reel(
                ACCOUNT,
                VIDEO,
                caption="Reel",
                cover_url=PHOTO,
                thumb_offset=0,
                share_to_feed=False,
            )
        assert server.created == [
            {
                "media_type": "REELS",
                "video_url": VIDEO,
                "caption": "Reel",
                "cover_url": PHOTO,
                "thumb_offset": 0,
                "share_to_feed": False,
            }
        ]

    async def test_stories(self) -> None:
        server = Server()
        async with make_client(server) as client:
            await client.publish_image_story(ACCOUNT, PHOTO)
            await client.publish_video_story(ACCOUNT, VIDEO)
        assert server.created == [
            {"media_type": "STORIES", "image_url": PHOTO},
            {"media_type": "STORIES", "video_url": VIDEO},
        ]

    async def test_carousel_keeps_the_order(self, pauses: list[float]) -> None:
        server = Server(polls=1)
        async with make_client(server) as client:
            post = await client.publish_carousel(
                ACCOUNT,
                [
                    InstagramCarouselItemSchema(image_url=PHOTO, alt_text="A cat"),
                    InstagramCarouselItemSchema(video_url=VIDEO),
                ],
                caption="Album",
            )
        assert server.created == [
            {"image_url": PHOTO, "alt_text": "A cat", "is_carousel_item": True},
            {"media_type": "VIDEO", "video_url": VIDEO, "is_carousel_item": True},
            {"media_type": "CAROUSEL", "caption": "Album", "children": "101,102"},
        ]
        assert post.container_id == "103"
        assert pauses

    async def test_permalink_and_limit(self) -> None:
        async with make_client(Server()) as client:
            assert (
                await client.get_media_permalink("900") == "https://instagram.com/p/x"
            )
            limit = await client.get_publishing_limit(ACCOUNT)
        assert (limit.quota_usage, limit.quota_total, limit.quota_duration) == (
            2,
            50,
            86400,
        )

    async def test_facebook_login_host(self) -> None:
        server = Server()
        http = instagram_http_client(
            "t",
            base_url=INSTAGRAM_FACEBOOK_BASE_URL,
            graph_version="v26.0",
            transport=httpx.MockTransport(server),
        )
        async with InstagramClient(http) as client:
            await client.get_media_permalink("1")
        assert str(server.requests[0].url).startswith(
            "https://graph.facebook.com/v26.0/"
        )


class TestWaiting:
    """Polling of ``wait_for_container``."""

    async def test_pause_doubles_up_to_a_minute(self, pauses: list[float]) -> None:
        async with make_client(Server(polls=6)) as client:
            state = await client.wait_for_container("1")
        assert state.status_code == InstagramContainerStatusEnum.FINISHED
        assert pauses == [5, 10, 20, 40, 60, 60]

    async def test_timeout_keeps_the_container(self, pauses: list[float]) -> None:
        async with make_client(Server(polls=99)) as client:
            with pytest.raises(InstagramMediaProcessingError) as caught:
                await client.publish_reel(ACCOUNT, VIDEO, timeout=12)
        assert pauses == [5, 7]
        assert caught.value.reason == "processing_timeout"
        assert caught.value.container_id == "101"

    async def test_carousel_shares_one_deadline(self, pauses: list[float]) -> None:
        items = [InstagramCarouselItemSchema(video_url=VIDEO)] * 5
        async with make_client(Server(polls=1)) as client:
            with pytest.raises(InstagramMediaProcessingError):
                await client.publish_carousel(ACCOUNT, items, timeout=8)
        assert sum(pauses) == 8

    @pytest.mark.parametrize(
        ("body", "reason", "subcode"),
        [
            (
                {"status_code": "ERROR", "status": "Error: failed, code 2207026"},
                "unsupported_video_format",
                2207026,
            ),
            ({"status_code": "ERROR"}, "processing_failed", None),
            ({"status_code": "EXPIRED"}, "container_expired", None),
        ],
    )
    async def test_failure(
        self, body: dict[str, str], reason: str, subcode: int | None
    ) -> None:
        async with make_client(lambda _: httpx.Response(200, json=body)) as client:
            with pytest.raises(InstagramMediaProcessingError) as caught:
                await client.wait_for_container("7")
        error = caught.value
        assert (error.reason, error.error_subcode, error.container_id) == (
            reason,
            subcode,
            "7",
        )

    @pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
    async def test_refuses_a_bad_timeout(self, value: float) -> None:
        async with make_client(Server()) as client:
            with pytest.raises(ValueError, match="timeout"):
                await client.wait_for_container("7", timeout=value)


def graph_error(code: int, subcode: int | None = None) -> dict[str, Any]:
    """Build Meta's error envelope."""
    error: dict[str, Any] = {
        "message": "Malformed access token s3cret",
        "type": "OAuthException",
        "code": code,
        "fbtrace_id": "Trace1",
    }
    if subcode is not None:
        error["error_subcode"] = subcode
    return {"error": error}


class TestErrors:
    """Refusals become typed errors, without Meta's text."""

    @pytest.mark.parametrize(
        ("status", "code", "subcode", "kind", "reason"),
        [
            (400, 190, 463, InstagramUnauthorizedError, "unauthorized"),
            (401, 1, None, InstagramUnauthorizedError, "unauthorized"),
            (400, 10, None, InstagramForbiddenError, "forbidden"),
            (403, 200, None, InstagramForbiddenError, "forbidden"),
            (400, 25, 2207050, InstagramForbiddenError, "account_restricted"),
            (400, 4, None, InstagramRateLimitError, "rate_limited"),
            (429, 1, None, InstagramRateLimitError, "rate_limited"),
            (400, 9, 2207042, InstagramRateLimitError, "publishing_limit"),
            (400, 4, 2207051, InstagramApiError, "action_blocked"),
            (400, 9004, 2207052, InstagramMediaProcessingError, "media_unreachable"),
            (400, 36004, 2207010, InstagramApiError, "caption_too_long"),
            (500, 2, None, InstagramApiError, "upstream_error"),
        ],
    )
    async def test_classification(
        self,
        status: int,
        code: int,
        subcode: int | None,
        kind: type[InstagramApiError],
        reason: str,
    ) -> None:
        answer = httpx.Response(status, json=graph_error(code, subcode))
        async with make_client(lambda _: answer) as client:
            with pytest.raises(InstagramApiError) as caught:
                await client.publish_container(ACCOUNT, "55")
        error = caught.value
        assert type(error) is kind
        assert (error.reason, error.error_code, error.error_subcode) == (
            reason,
            code,
            subcode,
        )
        assert (error.fbtrace_id, error.container_id) == ("Trace1", "55")
        assert "s3cret" not in f"{error} {error.details}"

    @pytest.mark.parametrize(
        ("headers", "expected"),
        [
            ({"Retry-After": "30"}, 30.0),
            (
                {
                    "X-Business-Use-Case-Usage": json.dumps(
                        {"1": [{"estimated_time_to_regain_access": 3}, {}]}
                    )
                },
                180.0,
            ),
            ({"X-Business-Use-Case-Usage": "not json"}, None),
            ({}, None),
        ],
    )
    async def test_retry_after(
        self, headers: dict[str, str], expected: float | None
    ) -> None:
        answer = httpx.Response(429, headers=headers)
        async with make_client(lambda _: answer) as client:
            with pytest.raises(InstagramRateLimitError) as caught:
                await client.get_publishing_limit(ACCOUNT)
        assert caught.value.retry_after == expected
        assert caught.value.status_code == 503

    async def test_lost_publish_is_not_repeated(self) -> None:
        received: list[str] = []

        def lose(request: httpx.Request) -> httpx.Response:
            received.append(request.url.path)
            raise httpx.ReadTimeout("no answer", request=request)

        async with make_client(lose) as client:
            with pytest.raises(InstagramApiError) as caught:
                await client.publish_container(ACCOUNT, "55")
        assert len(received) == 1
        assert (caught.value.reason, caught.value.container_id) == (
            "network_error",
            "55",
        )

    @pytest.mark.parametrize("body", [b"not json", b"[]", b"{}", b'{"id": ""}'])
    async def test_answer_without_the_fields(self, body: bytes) -> None:
        answer = httpx.Response(200, content=body)
        async with make_client(lambda _: answer) as client:
            for call in (
                client.publish_container(ACCOUNT, "55"),
                client.get_container_status("55"),
                client.get_publishing_limit(ACCOUNT),
            ):
                with pytest.raises(InstagramApiError) as caught:
                    await call
                assert caught.value.reason == "invalid_response"

    async def test_kill_switch(self) -> None:
        server = Server()
        async with make_client(server, enabled=False) as client:
            with pytest.raises(IntegrationDisabledError):
                await client.publish_image_post(ACCOUNT, PHOTO)
        assert server.requests == []


class TestValidation:
    """Arguments refused before any request."""

    @pytest.mark.parametrize(
        "url",
        [
            "http://cdn.example.com/a.jpg",
            "/a.jpg",
            "https://",
            "https://localhost/a.jpg",
            "https://minio/a.jpg",
            "https://app.local/a.jpg",
            "https://127.0.0.1/a.jpg",
            "https://10.0.0.5/a.jpg",
            "https://[::1]/a.jpg",
            "https://user:pass@cdn.example.com/a.jpg",
        ],
    )
    def test_media_url_must_be_public(self, url: str) -> None:
        with pytest.raises(ValueError, match="media URL"):
            validate_public_media_url(url)

    def test_signed_url_is_kept(self) -> None:
        url = "https://s3.example.com/b/a.jpg?X-Amz-Signature=a%2Fb&X-Amz-Expires=900"
        assert validate_public_media_url(url) == url

    @pytest.mark.parametrize(
        "fields",
        [
            {},
            {"image_url": PHOTO, "video_url": VIDEO},
            {"video_url": VIDEO},
            {"media_type": "REELS", "image_url": PHOTO},
            {"media_type": "VIDEO", "video_url": VIDEO},
            {"media_type": "REELS", "video_url": VIDEO, "is_carousel_item": True},
            {"media_type": "REELS", "video_url": VIDEO, "alt_text": "x"},
            {"media_type": "STORIES", "image_url": PHOTO, "caption": "x"},
            {"image_url": PHOTO, "caption": "x", "is_carousel_item": True},
            {"image_url": PHOTO, "caption": "x" * 2201},
            {"image_url": PHOTO, "alt_text": "x" * 1001},
            {"image_url": PHOTO, "cover_url": PHOTO},
            {"image_url": PHOTO, "thumb_offset": 1},
            {"image_url": PHOTO, "children": ["1"]},
            {"media_type": "CAROUSEL", "children": ["1"]},
            {"media_type": "CAROUSEL", "children": ["1"] * 21},
            {"media_type": "CAROUSEL", "children": ["1", "../2"]},
            {"media_type": "CAROUSEL", "children": ["1", "2"], "image_url": PHOTO},
        ],
    )
    def test_container_combinations(self, fields: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            InstagramContainerCreateSchema.model_validate(fields)

    def test_carousel_item_needs_one_media(self) -> None:
        for fields in ({}, {"image_url": PHOTO, "video_url": VIDEO}):
            with pytest.raises(ValueError):
                InstagramCarouselItemSchema.model_validate(fields)

    async def test_carousel_size_is_checked_first(self) -> None:
        server = Server()
        async with make_client(server) as client:
            with pytest.raises(ValueError, match="2 to 20"):
                await client.publish_carousel(
                    ACCOUNT, [InstagramCarouselItemSchema(image_url=PHOTO)]
                )
        assert server.requests == []

    @pytest.mark.parametrize("value", ["", "me", "1/2", "..", "\u0661"])
    async def test_ids_are_digits(self, value: str) -> None:
        async with make_client(Server()) as client:
            with pytest.raises(ValueError, match="only digits"):
                await client.publish_image_post(value, PHOTO)

    @pytest.mark.parametrize(
        "options",
        [
            {"access_token": " "},
            {"graph_version": "27"},
            {"graph_version": "v27.0/../x"},
            {"base_url": " "},
            {"timeout": 0},
        ],
    )
    def test_http_client_arguments(self, options: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            instagram_http_client(**{"access_token": "t", **options})


def make_oauth(
    handler: Callable[[httpx.Request], httpx.Response], *, enabled: bool = True
) -> InstagramOAuthClient:
    """Build an OAuth client that answers from ``handler``."""
    return InstagramOAuthClient(
        client_id="app",
        client_secret="app-s3cret",
        transport=httpx.MockTransport(handler),
        enabled=enabled,
    )


class TestOAuth:
    """Sign-in and token renewal."""

    def test_authorization_url(self) -> None:
        url = make_oauth(Server()).authorization_url(redirect_uri=REDIRECT, state="s")
        parts = urlsplit(url)
        assert parts.netloc + parts.path == "www.instagram.com/oauth/authorize"
        assert parse_qs(parts.query) == {
            "client_id": ["app"],
            "redirect_uri": [REDIRECT],
            "response_type": ["code"],
            "scope": ["instagram_business_basic,instagram_business_content_publish"],
            "state": ["s"],
        }

    @pytest.mark.parametrize(
        "options", [{"state": " "}, {"redirect_uri": ""}, {"scopes": []}]
    )
    def test_authorization_url_refuses_empty(self, options: dict[str, Any]) -> None:
        arguments = {"redirect_uri": REDIRECT, "state": "s", **options}
        with pytest.raises(ValueError):
            make_oauth(Server()).authorization_url(**arguments)

    @pytest.mark.parametrize(
        "body",
        [
            {"data": [{"access_token": "t", "user_id": "12", "permissions": "a,b"}]},
            {"access_token": "t", "user_id": 12, "permissions": ["a", "b"]},
        ],
    )
    async def test_exchange_code(self, body: dict[str, Any]) -> None:
        sent: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return httpx.Response(200, json=body)

        async with make_oauth(answer) as oauth:
            token = await oauth.exchange_code("c0de#_", redirect_uri=REDIRECT)
        assert (token.access_token, token.user_id) == ("t", "12")
        assert token.permissions == ["a", "b"]
        assert str(sent[0].url) == "https://api.instagram.com/oauth/access_token"
        assert parse_qs(sent[0].content.decode()) == {
            "client_id": ["app"],
            "client_secret": ["app-s3cret"],
            "grant_type": ["authorization_code"],
            "redirect_uri": [REDIRECT],
            "code": ["c0de"],
        }

    async def test_refused_code(self) -> None:
        body = {"error_type": "OAuthException", "code": 400, "error_message": "used"}
        async with make_oauth(lambda _: httpx.Response(400, json=body)) as oauth:
            with pytest.raises(InstagramApiError) as caught:
                await oauth.exchange_code("c", redirect_uri=REDIRECT)
        assert caught.value.upstream_status == 400

    async def test_long_lived_tokens_stay_out_of_the_log(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        sent: list[httpx.URL] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request.url)
            return httpx.Response(200, json={"access_token": "new", "expires_in": 60})

        with caplog.at_level(logging.INFO, logger="httpx"):
            async with make_oauth(answer) as oauth:
                token = await oauth.exchange_long_lived_token("sh0rt")
                await oauth.refresh_long_lived_token("l0ng")
        assert (token.access_token, token.expires_in) == ("new", 60)
        assert dict(sent[0].params) == {
            "grant_type": "ig_exchange_token",
            "client_secret": "app-s3cret",
            "access_token": "sh0rt",
        }
        assert sent[0].path == "/access_token"
        assert dict(sent[1].params) == {
            "grant_type": "ig_refresh_token",
            "access_token": "l0ng",
        }
        assert sent[1].path == "/refresh_access_token"
        assert "graph.instagram.com" in caplog.text
        for secret in ("app-s3cret", "sh0rt", "l0ng"):
            assert secret not in caplog.text

    @pytest.mark.parametrize(
        "body",
        [
            {"data": [{"user_id": ACCOUNT, "username": "shop"}]},
            {"user_id": int(ACCOUNT), "username": "shop", "id": "5"},
        ],
    )
    async def test_profile(self, body: dict[str, Any]) -> None:
        sent: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return httpx.Response(200, json=body)

        async with make_oauth(answer) as oauth:
            profile = await oauth.get_profile("tok3n")
        assert (profile.user_id, profile.username) == (ACCOUNT, "shop")
        assert sent[0].url.path == "/v27.0/me"
        assert sent[0].headers["authorization"] == "Bearer tok3n"

    async def test_answer_without_the_fields(self) -> None:
        async with make_oauth(lambda _: httpx.Response(200, json={})) as oauth:
            for call in (
                oauth.exchange_code("c", redirect_uri=REDIRECT),
                oauth.exchange_long_lived_token("t"),
                oauth.get_profile("t"),
            ):
                with pytest.raises(InstagramApiError) as caught:
                    await call
                assert caught.value.reason == "invalid_response"

    async def test_kill_switch(self) -> None:
        async with make_oauth(Server(), enabled=False) as oauth:
            with pytest.raises(IntegrationDisabledError):
                oauth.authorization_url(redirect_uri=REDIRECT, state="s")
            with pytest.raises(IntegrationDisabledError):
                await oauth.refresh_long_lived_token("t")

    def test_tokens_stay_out_of_repr(self) -> None:
        assert "s3" not in repr(InstagramShortLivedTokenSchema(access_token="s3"))
        assert "s3" not in repr(InstagramTokenSchema(access_token="s3", expires_in=1))


class TestFake:
    """``FakeInstagramClient`` runs the real flow without waiting."""

    async def test_records_a_carousel(self) -> None:
        fake = FakeInstagramClient(polls_until_ready=2)
        post = await fake.publish_carousel(
            ACCOUNT,
            [
                InstagramCarouselItemSchema(image_url=PHOTO),
                InstagramCarouselItemSchema(video_url=VIDEO),
            ],
            caption="Album",
        )
        published = fake.published[0]
        assert published.media_id == post.media_id
        assert published.container.media_type == InstagramMediaTypeEnum.CAROUSEL
        assert [item.video_url for item in published.items] == [None, VIDEO]
        assert fake.waited_seconds > 0
        state = await fake.get_container_status(post.container_id)
        assert state.status_code == InstagramContainerStatusEnum.PUBLISHED
        assert (await fake.get_publishing_limit(ACCOUNT)).quota_usage == 1

    async def test_times_out_without_waiting(self) -> None:
        fake = FakeInstagramClient(polls_until_ready=1000)
        with pytest.raises(InstagramMediaProcessingError) as caught:
            await fake.publish_reel(ACCOUNT, VIDEO)
        assert caught.value.reason == "processing_timeout"
        assert fake.waited_seconds == 300

    async def test_fails_on_demand(self) -> None:
        fake = FakeInstagramClient()
        fake.fail_processing_next()
        with pytest.raises(InstagramMediaProcessingError) as caught:
            await fake.publish_reel(ACCOUNT, VIDEO)
        assert caught.value.reason == "unsupported_video_format"
        fake.fail_next(InstagramRateLimitError.build(reason="publishing_limit"))
        with pytest.raises(InstagramRateLimitError):
            await fake.publish_image_post(ACCOUNT, PHOTO)
        assert fake.published == []

    async def test_refuses_a_container_that_is_not_ready(self) -> None:
        fake = FakeInstagramClient(polls_until_ready=1)
        container = await fake.create_media_container(
            ACCOUNT, InstagramContainerCreateSchema(image_url=PHOTO)
        )
        with pytest.raises(InstagramMediaProcessingError) as caught:
            await fake.publish_container(ACCOUNT, container)
        assert caught.value.reason == "container_not_ready"
