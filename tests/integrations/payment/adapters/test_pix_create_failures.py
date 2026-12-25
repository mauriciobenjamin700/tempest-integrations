"""What each failed create proves, over the real adapters.

``create_pix_charge_classified`` is compared for OpenPix and Mercado Pago
against a scripted transport, and for the transport failures also against a
socket on the loopback: the class of the exception is what ``httpx`` says
about the bytes that left. No request reaches a provider.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from tempest_common.http import CircuitOpenError, HTTPClient, RetryPolicy

from tempest_integrations.errors import (
    PixCreateError,
    PixCreateInvalidError,
    PixCreateRejectedError,
    PixCreateUnavailableError,
    PixCreateUncertainError,
)
from tempest_integrations.payment import PixChargeRequest, PixProviderRouter
from tempest_integrations.payment.adapters import (
    MercadoPagoPixProvider,
    OpenPixPixProvider,
)
from tempest_integrations.payment.openpix import OpenPixClient
from tests.integrations.payment.adapters._openpix_wire_support import CAPTURED_CHARGE

Adapter = MercadoPagoPixProvider | OpenPixPixProvider
Step = httpx.Response | Exception

REQUEST: PixChargeRequest = PixChargeRequest(amount_cents=1190, reference="order-1")
ORDER: dict[str, Any] = {
    "id": "ORD01",
    "status": "action_required",
    "external_reference": "order-1",
    "total_amount": "11.90",
    "transactions": {"payments": [{"id": "PAY01", "amount": "11.90"}]},
}
OK: dict[str, Any] = {"openpix": {"charge": CAPTURED_CHARGE}, "mercado_pago": ORDER}
NAMES: list[str] = ["openpix", "mercado_pago"]


class Script:
    """Answer each request with the next step, the last one repeated."""

    def __init__(self, *steps: Step) -> None:
        self.steps: list[Step] = list(steps)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(step, Exception):
            raise step
        return httpx.Response(step.status_code, content=step.content)


def _adapter(name: str, http: HTTPClient) -> Adapter:
    if name == "openpix":
        return OpenPixPixProvider(OpenPixClient(http))
    return MercadoPagoPixProvider(http)


def _over(
    name: str,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    attempts: int = 3,
) -> Adapter:
    return _adapter(
        name,
        HTTPClient(
            base_url="https://provider.test",
            transport=httpx.MockTransport(handler),
            retry_policy=RetryPolicy(max_attempts=attempts, backoff_initial_seconds=0),
        ),
    )


async def _failure(adapter: Adapter) -> PixCreateError:
    with pytest.raises(PixCreateError) as caught:
        await adapter.create_pix_charge_classified(REQUEST)
    assert caught.value.provider == adapter.provider_name
    assert caught.value.reference == "order-1"
    return caught.value


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, PixCreateInvalidError),
        (401, PixCreateRejectedError),
        (402, PixCreateRejectedError),
        (403, PixCreateRejectedError),
        (404, PixCreateRejectedError),
        (405, PixCreateRejectedError),
        (408, PixCreateUncertainError),
        (409, PixCreateUncertainError),
        (413, PixCreateInvalidError),
        (422, PixCreateInvalidError),
        (423, PixCreateUncertainError),
        (425, PixCreateUncertainError),
        (429, PixCreateUncertainError),
        (500, PixCreateUncertainError),
        (502, PixCreateUncertainError),
        (503, PixCreateUncertainError),
        (504, PixCreateUncertainError),
        (302, PixCreateUncertainError),
    ],
)
async def test_each_status(
    name: str, status: int, expected: type[PixCreateError]
) -> None:
    error = await _failure(_over(name, Script(httpx.Response(status, json={}))))
    assert type(error) is expected
    assert error.upstream_status == status
    assert isinstance(error.__cause__, httpx.HTTPStatusError)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (httpx.ConnectError("x"), PixCreateUnavailableError),
        (httpx.ConnectTimeout("x"), PixCreateUnavailableError),
        (httpx.PoolTimeout("x"), PixCreateUnavailableError),
        (httpx.ProxyError("x"), PixCreateUnavailableError),
        (httpx.ReadTimeout("x"), PixCreateUncertainError),
        (httpx.WriteTimeout("x"), PixCreateUncertainError),
        (httpx.ReadError("x"), PixCreateUncertainError),
        (httpx.WriteError("x"), PixCreateUncertainError),
        (httpx.RemoteProtocolError("x"), PixCreateUncertainError),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else None,
)
async def test_each_transport_failure(
    name: str, raised: Exception, expected: type[PixCreateError]
) -> None:
    error = await _failure(_over(name, Script(raised)))
    assert type(error) is expected
    assert error.__cause__ is raised
    assert error.upstream_status is None


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("body", [b"{}", b"<html>", b"[]"])
async def test_a_success_nobody_can_read_is_uncertain(name: str, body: bytes) -> None:
    error = await _failure(_over(name, Script(httpx.Response(200, content=body))))
    assert type(error) is PixCreateUncertainError


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    "last", [httpx.ConnectError("x"), httpx.Response(401), httpx.Response(400)]
)
async def test_an_uncertain_attempt_is_not_forgotten(name: str, last: Step) -> None:
    """The retry fails definitively; the first attempt still may have landed."""
    lost = httpx.ReadTimeout("x")
    script = Script(lost, last)
    error = await _failure(_over(name, script))
    assert type(error) is PixCreateUncertainError
    assert error.__cause__ is lost
    assert len(script.requests) >= 2


@pytest.mark.parametrize("name", NAMES)
async def test_a_retry_that_works_answers_the_charge(name: str) -> None:
    script = Script(httpx.ReadTimeout("x"), httpx.Response(200, json=OK[name]))
    charge = await _over(name, script).create_pix_charge_classified(REQUEST)
    assert charge.provider == name
    assert len(script.requests) == 2
    keys = {request.headers.get("X-Idempotency-Key") for request in script.requests}
    assert len(keys) == 1


@pytest.mark.parametrize("name", NAMES)
async def test_the_attempts_are_those_of_the_retry_policy(name: str) -> None:
    script = Script(httpx.ConnectError("x"))
    await _failure(_over(name, script, attempts=2))
    assert len(script.requests) == 2
    refused = Script(httpx.Response(401))
    await _failure(_over(name, refused))
    assert len(refused.requests) == 1


@pytest.mark.parametrize("name", NAMES)
async def test_an_open_circuit_sends_nothing(name: str) -> None:
    script = Script(httpx.ConnectError("x"))
    http = HTTPClient(
        base_url="https://provider.test",
        transport=httpx.MockTransport(script),
        failure_threshold=1,
        retry_policy=RetryPolicy(max_attempts=1),
    )
    adapter = _adapter(name, http)
    await _failure(adapter)
    error = await _failure(adapter)
    assert type(error) is PixCreateUnavailableError
    assert isinstance(error.__cause__, CircuitOpenError)
    assert len(script.requests) == 1


async def test_one_call_uses_one_key_even_with_a_random_builder() -> None:
    script = Script(httpx.ReadTimeout("x"), httpx.Response(200, json=ORDER))
    http = HTTPClient(
        base_url="https://provider.test",
        transport=httpx.MockTransport(script),
        retry_policy=RetryPolicy(backoff_initial_seconds=0),
    )
    adapter = MercadoPagoPixProvider(http, idempotency_key=lambda _: str(uuid.uuid4()))
    await adapter.create_pix_charge_classified(REQUEST)
    keys = [request.headers["X-Idempotency-Key"] for request in script.requests]
    assert len(keys) == 2
    assert len(set(keys)) == 1


@pytest.mark.parametrize(
    ("name", "amount"), [("mercado_pago", -1), ("openpix", "not a number")]
)
async def test_data_refused_before_sending_is_invalid(name: str, amount: Any) -> None:
    script = Script(httpx.Response(200, json=OK[name]))
    request = REQUEST.model_copy(update={"amount_cents": amount})
    with pytest.raises(PixCreateInvalidError):
        await _over(name, script).create_pix_charge_classified(request)
    assert script.requests == []


async def test_a_reference_reused_with_other_data_is_invalid() -> None:
    body = {"errors": [{"code": "idempotency_key_already_used"}]}
    adapter = _over("mercado_pago", Script(httpx.Response(409, json=body)))
    assert type(await _failure(adapter)) is PixCreateInvalidError


@pytest.mark.parametrize("name", NAMES)
async def test_the_direct_create_still_raises_what_httpx_raised(name: str) -> None:
    adapter = _over(name, Script(httpx.Response(401)))
    with pytest.raises(httpx.HTTPStatusError):
        await adapter.create_pix_charge(REQUEST)


async def test_the_router_falls_back_between_the_real_adapters() -> None:
    first = Script(httpx.ConnectError("x"))
    second = Script(httpx.Response(200, json=OK["openpix"]))
    router = PixProviderRouter(
        [_over("mercado_pago", first), _over("openpix", second)],
        primary="mercado_pago",
        fallbacks=["openpix"],
    )
    charge = await router.create_pix_charge(REQUEST)
    assert (charge.provider, charge.maybe_open_at) == ("openpix", [])
    assert (len(first.requests), len(second.requests)) == (3, 1)


async def test_the_router_stops_when_the_answer_was_lost() -> None:
    second = Script(httpx.Response(200, json=OK["openpix"]))
    router = PixProviderRouter(
        [
            _over("mercado_pago", Script(httpx.ReadTimeout("x"))),
            _over("openpix", second),
        ],
        primary="mercado_pago",
        fallbacks=["openpix"],
    )
    with pytest.raises(PixCreateUncertainError) as caught:
        await router.create_pix_charge(REQUEST)
    assert caught.value.provider == "mercado_pago"
    assert second.requests == []


@asynccontextmanager
async def _socket_server(*, answer: bool) -> AsyncIterator[tuple[str, list[bytes]]]:
    """Serve the loopback: read the request, then hang up or stay silent."""
    received: list[bytes] = []
    done = asyncio.Event()

    async def handle(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        received.append(await reader.read(65536))
        if not answer:
            await done.wait()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port: int = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}", received
    finally:
        done.set()
        server.close()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("hangs_up", [True, False])
async def test_over_a_socket_a_lost_answer_is_uncertain(
    name: str, hangs_up: bool
) -> None:
    async with _socket_server(answer=hangs_up) as (url, received):
        http = HTTPClient(
            base_url=url, timeout=0.3, retry_policy=RetryPolicy(max_attempts=1)
        )
        error = await _failure(_adapter(name, http))
        await http.aclose()
    assert type(error) is PixCreateUncertainError
    assert received[0].startswith(b"POST ")


@pytest.mark.parametrize("name", NAMES)
async def test_over_a_socket_a_closed_port_is_unavailable(name: str) -> None:
    async with _socket_server(answer=True) as (url, _):
        pass
    http = HTTPClient(base_url=url, retry_policy=RetryPolicy(max_attempts=1))
    error = await _failure(_adapter(name, http))
    await http.aclose()
    assert type(error) is PixCreateUnavailableError
    assert isinstance(error.__cause__, httpx.ConnectError)
