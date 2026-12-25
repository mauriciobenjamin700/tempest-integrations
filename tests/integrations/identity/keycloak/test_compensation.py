"""``provisioned_user`` never leaves an account behind in silence."""

from __future__ import annotations

import asyncio
import logging

import anyio
import httpx
import pytest

from tempest_integrations.identity.keycloak import (
    KeycloakAdminClient,
    KeycloakNewUser,
    KeycloakUnavailableError,
)
from tempest_integrations.testing import FakeKeycloakServer

USER: KeycloakNewUser = KeycloakNewUser(username="ana", email="ana@example.com")


class Gate:
    """Server that holds the requests of one verb until released.

    Attributes:
        reached (asyncio.Event): Set when a held request arrives.
        release (asyncio.Event): Lets held requests through.
    """

    def __init__(self, fake: FakeKeycloakServer, method: str, path: str) -> None:
        """Hold ``method`` requests whose path ends with ``path``."""
        self._fake: FakeKeycloakServer = fake
        self._method: str = method
        self._path: str = path
        self.reached: asyncio.Event = asyncio.Event()
        self.release: asyncio.Event = asyncio.Event()

    async def handle(self, request: httpx.Request) -> httpx.Response:
        """Take effect first, then hold the answer."""
        response = self._fake.handle(request)
        if request.method == self._method and request.url.path.endswith(self._path):
            self.reached.set()
            await self.release.wait()
        return response

    def client(self) -> KeycloakAdminClient:
        """Build a client behind the gate."""
        return KeycloakAdminClient(
            base_url="https://kc.test",
            realm="demo",
            client_id="svc",
            client_secret="s",
            transport=httpx.MockTransport(self.handle),
        )


def criticals(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Return the messages logged as critical."""
    return [r.getMessage() for r in caplog.records if r.levelno == logging.CRITICAL]


async def test_cancellation_inside_the_block_deletes_the_account(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The task ends cancelled, after the account is gone."""
    fake = FakeKeycloakServer()
    inside = asyncio.Event()
    async with fake.client() as admin:

        async def work() -> None:
            """Stay in the block forever."""
            async with admin.provisioned_user(USER):
                inside.set()
                await asyncio.Event().wait()

        task = asyncio.create_task(work())
        await inside.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()
        assert fake.users == {}
    assert criticals(caplog) == []


async def test_a_timeout_around_the_block_deletes_the_account() -> None:
    """``asyncio.timeout`` still turns into ``TimeoutError``."""
    fake = FakeKeycloakServer()
    async with fake.client() as admin:
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05), admin.provisioned_user(USER):
                await asyncio.Event().wait()
        assert fake.users == {}


@pytest.mark.parametrize(
    "method,path", [("POST", "/users"), ("POST", "/role-mappings/realm")]
)
async def test_cancellation_before_the_block_deletes_the_account(
    method: str, path: str
) -> None:
    """Cancelled with the creation, or the grant, in flight."""
    fake = FakeKeycloakServer(roles=["buyer"])
    gate = Gate(fake, method, path)
    async with gate.client() as admin:

        async def work() -> None:
            """Never get to the block."""
            async with admin.provisioned_user(USER, roles=["buyer"]):
                raise AssertionError("the block ran")

        task = asyncio.create_task(work())
        await gate.reached.wait()
        assert len(fake.users) == 1
        task.cancel()
        await asyncio.sleep(0)
        gate.release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert fake.users == {}


async def test_a_second_cancellation_leaves_the_deletion_running() -> None:
    """The task ends at once; ``aclose`` waits for the deletion."""
    fake = FakeKeycloakServer()
    gate = Gate(fake, "DELETE", "")
    admin = gate.client()
    inside = asyncio.Event()

    async def work() -> None:
        """Stay in the block forever."""
        async with admin.provisioned_user(USER):
            inside.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(work())
    await inside.wait()
    task.cancel()
    await gate.reached.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    closing = asyncio.create_task(admin.aclose())
    await asyncio.sleep(0.01)
    assert not closing.done()
    gate.release.set()
    await closing
    assert fake.users == {}


async def test_an_anyio_scope_that_keeps_cancelling() -> None:
    """What Starlette uses: it cancels again at every ``await``."""
    fake = FakeKeycloakServer()
    async with fake.client() as admin:
        with anyio.move_on_after(0.02) as scope:
            async with admin.provisioned_user(USER):
                await anyio.sleep_forever()
        assert scope.cancelled_caught
    assert fake.users == {}


async def test_a_deletion_that_fails_is_critical_and_hides_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The original error comes out; the log names the account."""
    fake = FakeKeycloakServer()
    error = RuntimeError("insert failed")
    async with fake.client() as admin:
        fake.fail_next("DELETE", "", httpx.ReadTimeout("slow"))
        with pytest.raises(RuntimeError) as caught:
            async with admin.provisioned_user(USER) as user_id:
                raise error
    assert caught.value is error
    assert caught.value.__cause__ is None
    [message] = criticals(caplog)
    assert user_id in message
    assert "demo" in message
    assert list(fake.users) == [user_id]


async def test_an_account_already_gone_is_not_a_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The block deleted it itself."""
    fake = FakeKeycloakServer()
    async with fake.client() as admin:
        with pytest.raises(RuntimeError):
            async with admin.provisioned_user(USER) as user_id:
                await admin.delete_user(user_id)
                raise RuntimeError
    assert criticals(caplog) == []


async def test_a_creation_nobody_confirmed_is_critical(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The id is unknown, so nothing is deleted by guess."""
    fake = FakeKeycloakServer()
    async with fake.client() as admin:
        fake.fail_next("POST", "/users", httpx.ReadTimeout("x"), lose_answer=True)
        with pytest.raises(KeycloakUnavailableError) as caught:
            async with admin.provisioned_user(USER):
                raise AssertionError("the block ran")
    assert caught.value.maybe_applied
    assert len(criticals(caplog)) == 1
    assert len(fake.users) == 1


async def test_what_runs_after_the_block_is_not_covered() -> None:
    """The limit the documentation states."""
    fake = FakeKeycloakServer()
    async with fake.client() as admin:
        with pytest.raises(RuntimeError):
            async with admin.provisioned_user(USER):
                pass
            raise RuntimeError("commit failed")
    assert len(fake.users) == 1
