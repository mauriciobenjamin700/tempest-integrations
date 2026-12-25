"""No password, client secret or token in a log, a ``repr`` or a traceback.

The traceback is rendered with ``capture_locals=True``, which prints the
``repr`` of every local of every frame: what an error tracker stores. Frames
of this test module are left out of the check, because the secrets are
written in it.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from collections.abc import Awaitable, Callable

import httpx
import pytest
from pydantic import SecretStr
from tempest_common.http import RetryPolicy

from tempest_integrations.identity.keycloak import (
    KeycloakAdminClient,
    KeycloakError,
    KeycloakNewUser,
)

PASSWORD: str = "pw-Zx81-user"
SECRET: str = "cs-Qy47-client"
TOKEN: str = "tk-Rw93-bearer"
SECRETS: tuple[str, ...] = (PASSWORD, SECRET, TOKEN)

Handler = Callable[[httpx.Request], httpx.Response]


def new_user() -> KeycloakNewUser:
    """Build an account with the password under watch."""
    return KeycloakNewUser(username="ana", password=SecretStr(PASSWORD))


def client(handler: Handler, *, secret: str = SECRET) -> KeycloakAdminClient:
    """Build a client over ``handler``; the token request always works."""

    def handle(request: httpx.Request) -> httpx.Response:
        """Issue the token or pass the request on."""
        if request.url.path.endswith("/token") and "token" not in handler.__name__:
            return httpx.Response(200, json={"access_token": TOKEN, "expires_in": 60})
        return handler(request)

    return KeycloakAdminClient(
        base_url="https://kc.test",
        realm="demo",
        client_id="svc",
        client_secret=secret,
        retry_policy=RetryPolicy(backoff_initial_seconds=0.0),
        transport=httpx.MockTransport(handle),
    )


def rendered(exc: BaseException) -> str:
    """Render a chain with the locals of every frame but this module's."""
    seen: list[str] = []
    pending: list[BaseException | None] = [exc]
    done: set[int] = set()
    while pending:
        current = pending.pop()
        if current is None or id(current) in done:
            continue
        done.add(id(current))
        pending += [current.__cause__, current.__context__]
        detail = traceback.TracebackException.from_exception(
            current, capture_locals=True
        )
        seen += [f"{current!r} {vars(current)!r}"]
        seen += [
            f"{frame.filename}:{frame.name} {frame.locals}"
            for frame in detail.stack
            if frame.filename != __file__
        ]
    return "\n".join(seen)


def timeout(request: httpx.Request) -> httpx.Response:
    """Lose the answer, quoting the request the way ``httpx`` can."""
    raise httpx.ReadTimeout("slow", request=request)


def illegal_header(request: httpx.Request) -> httpx.Response:
    """Raise what ``httpcore`` says about a header with a line break."""
    value = request.headers["authorization"]
    raise httpx.LocalProtocolError(f"Illegal header value {value!r}")


def echo(request: httpx.Request) -> httpx.Response:
    """Refuse and quote everything that was sent."""
    text = f"{request.content!r} {request.headers['authorization']} {SECRET}"
    return httpx.Response(400, json={"error": text, "error_description": text})


def token_echo(request: httpx.Request) -> httpx.Response:
    """Refuse the token request and quote its form."""
    text = request.content.decode()
    return httpx.Response(401, json={"error": text, "error_description": text})


def token_timeout(request: httpx.Request) -> httpx.Response:
    """Lose the token request."""
    raise httpx.ConnectTimeout(request.content.decode())


def broken(request: httpx.Request) -> httpx.Response:
    """Fail with something that is not an ``httpx`` error."""
    raise RuntimeError("bug in the transport")


async def create(admin: KeycloakAdminClient) -> None:
    """Create the account under watch."""
    await admin.create_user(new_user())


async def provision(admin: KeycloakAdminClient) -> None:
    """Create it through the context manager."""
    async with admin.provisioned_user(new_user()):
        pass


@pytest.mark.parametrize(
    "handler",
    [timeout, illegal_header, echo, token_echo, token_timeout, broken],
    ids=lambda item: item.__name__,
)
@pytest.mark.parametrize("call", [create, provision], ids=lambda item: item.__name__)
async def test_no_secret_in_the_exception_or_the_log(
    handler: Handler,
    call: Callable[[KeycloakAdminClient], Awaitable[None]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Message, attributes, chain, locals of every frame, and ``DEBUG`` logs."""
    caplog.set_level(logging.DEBUG)
    with pytest.raises((KeycloakError, RuntimeError)) as caught:
        await call(client(handler))
    text = rendered(caught.value) + caplog.text
    assert "keycloak/_transport.py" in text
    assert [secret for secret in SECRETS if secret in text] == []


async def test_no_secret_in_a_cancellation() -> None:
    """``CancelledError`` crosses the HTTP frames as well."""

    async def hang(request: httpx.Request) -> httpx.Response:
        """Hold the creation forever."""
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": TOKEN})
        await asyncio.Event().wait()
        raise AssertionError

    admin = KeycloakAdminClient(
        base_url="https://kc.test",
        realm="demo",
        client_id="svc",
        client_secret=SecretStr(SECRET),
        transport=httpx.MockTransport(hang),
    )
    with pytest.raises(TimeoutError) as caught:
        async with asyncio.timeout(0.05):
            await create(admin)
    text = rendered(caught.value)
    assert "keycloak/_transport.py" in text
    assert [secret for secret in SECRETS if secret in text] == []


async def test_the_check_sees_a_leak() -> None:
    """The same rendering finds the token in a plain ``httpx`` call."""

    async def plain() -> None:
        """Send the token without this package."""
        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as http:
            await http.get("https://kc.test", headers={"X": TOKEN})

    with pytest.raises(httpx.ReadTimeout) as caught:
        await plain()
    assert TOKEN in rendered(caught.value)


def test_no_secret_in_a_repr() -> None:
    """The client, the account, and a constructor that refuses."""
    admin = client(timeout)
    assert (
        repr(admin) == "KeycloakAdminClient(base_url='https://kc.test', realm='demo')"
    )
    texts = [repr(vars(admin)), repr(vars(admin._transport)), repr(new_user())]
    with pytest.raises(ValueError, match="base_url") as caught:
        KeycloakAdminClient(
            base_url="kc", realm="demo", client_id="svc", client_secret=SECRET
        )
    texts.append(rendered(caught.value))
    assert [secret for secret in SECRETS if secret in "".join(texts)] == []
