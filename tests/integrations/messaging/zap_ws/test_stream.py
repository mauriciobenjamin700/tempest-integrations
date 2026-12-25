"""``ZapStream`` against a WebSocket server on the loopback.

The generated module is compared with its generator elsewhere; here it runs.
What matters to a consumer is how the stream *stops*: which closings end the
iteration, which raise, and what a message that is not a frame does.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import pytest
from pydantic import ValidationError
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosedError, ConnectionClosedOK

from tempest_integrations.messaging.zap_ws import (
    AckFrame,
    ZapStream,
    ZapStreamFrameError,
    ZapStreamServerFrame,
)

Gateway = Callable[[ServerConnection], Awaitable[None]]
"""What the server does with the one connection it gets."""

ACK: str = json.dumps({"type": "ack", "event": "subscribed", "room": "*"})
"""A frame the document declares."""


@asynccontextmanager
async def connected(gateway: Gateway) -> AsyncIterator[ZapStream]:
    """Serve one connection and open a stream to it.

    Args:
        gateway (Gateway): Plays the server side.

    Yields:
        ZapStream: The connected client.
    """
    async with serve(gateway, "127.0.0.1", 0) as server:
        port: int = next(iter(server.sockets)).getsockname()[1]
        async with ZapStream(
            url=f"ws://127.0.0.1:{port}/ws", x_api_key="key"
        ) as stream:
            yield stream


def sending(*messages: str | bytes, code: int = 1000) -> Gateway:
    """Build a gateway that sends ``messages`` and closes.

    Args:
        *messages (str | bytes): What goes on the wire, in order.
        code (int): Close code sent afterwards.

    Returns:
        Gateway: The server side.
    """

    async def gateway(socket: ServerConnection) -> None:
        for message in messages:
            await socket.send(message)
        await socket.close(code)

    return gateway


class TestHowTheIterationEnds:
    """``async for`` stops on a closing that says the server is done."""

    @pytest.mark.parametrize("code", [1000, 1001])
    @pytest.mark.asyncio
    async def test_a_normal_closing_ends_it(self, code: int) -> None:
        """``1000`` is a normal closure and ``1001`` a server going away."""
        async with connected(sending(ACK, code=code)) as stream:
            frames: list[ZapStreamServerFrame] = [frame async for frame in stream]
        assert [type(frame) for frame in frames] == [AckFrame]

    @pytest.mark.parametrize("code", [1008, 1011, 1012])
    @pytest.mark.asyncio
    async def test_any_other_code_raises(self, code: int) -> None:
        """The exception of ``websockets`` carries the code to act on."""
        frames: list[ZapStreamServerFrame] = []
        async with connected(sending(ACK, code=code)) as stream:
            with pytest.raises(ConnectionClosedError) as caught:
                async for frame in stream:
                    frames.append(frame)
        assert len(frames) == 1
        assert caught.value.rcvd is not None
        assert caught.value.rcvd.code == code

    @pytest.mark.asyncio
    async def test_a_dropped_connection_raises(self) -> None:
        """Nobody said goodbye, so there is no close frame to read."""

        async def gateway(socket: ServerConnection) -> None:
            socket.transport.abort()

        async with connected(gateway) as stream:
            with pytest.raises(ConnectionClosedError) as caught:
                async for _ in stream:
                    pass
        assert caught.value.rcvd is None


class TestReceiveOnAClosedConnection:
    """``receive`` has no way to say "no more", so every closing raises."""

    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            (1000, ConnectionClosedOK),
            (1001, ConnectionClosedOK),
            (1011, ConnectionClosedError),
        ],
    )
    @pytest.mark.asyncio
    async def test_it_raises_whatever_the_code(
        self, code: int, expected: type[Exception]
    ) -> None:
        """The two exceptions share ``ConnectionClosed``."""
        async with connected(sending(ACK, code=code)) as stream:
            assert isinstance(await stream.receive(), AckFrame)
            with pytest.raises(expected):
                await stream.receive()


MALFORMED: pytest.MarkDecorator = pytest.mark.parametrize(
    "message",
    [
        pytest.param("not json", id="text"),
        pytest.param("", id="empty"),
        pytest.param(b"\xff\xfe\x00", id="binary"),
        pytest.param("[" * 200_000, id="nested"),
    ],
)
"""Messages that are not JSON, or are nested past what ``json`` reads."""


class TestMessageThatIsNotAFrame:
    """It raises ``ZapStreamFrameError``, and the connection survives it."""

    @MALFORMED
    @pytest.mark.asyncio
    async def test_receive_raises_and_goes_on(self, message: str | bytes) -> None:
        """The next ``receive`` reads the next message."""
        async with connected(sending(message, ACK)) as stream:
            with pytest.raises(ZapStreamFrameError) as caught:
                await stream.receive()
            assert isinstance(caught.value, json.JSONDecodeError)
            assert caught.value.tag is None
            assert caught.value.payload == message
            assert isinstance(await stream.receive(), AckFrame)

    @MALFORMED
    @pytest.mark.asyncio
    async def test_iterating_raises_and_can_start_again(
        self, message: str | bytes
    ) -> None:
        """A second ``async for`` picks up after the message."""
        async with connected(sending(message, ACK)) as stream:
            with pytest.raises(ZapStreamFrameError) as caught:
                async for _ in stream:
                    pass
            assert caught.value.payload == message
            assert [type(frame) async for frame in stream] == [AckFrame]

    @pytest.mark.parametrize("message", ['{"type":"later"}', '{"a":1}', "[]", "3"])
    @pytest.mark.asyncio
    async def test_json_of_an_undeclared_type_keeps_the_payload(
        self, message: str
    ) -> None:
        """``payload`` is the decoded value here, and ``tag`` its ``type``."""
        async with connected(sending(message, ACK)) as stream:
            with pytest.raises(ZapStreamFrameError) as caught:
                await stream.receive()
            assert caught.value.payload == json.loads(message)
            assert isinstance(await stream.receive(), AckFrame)

    @pytest.mark.asyncio
    async def test_a_declared_type_with_the_wrong_fields(self) -> None:
        """Pydantic names the field; the message was a frame, only a bad one."""
        async with connected(sending('{"type":"ack"}', ACK)) as stream:
            with pytest.raises(ValidationError):
                await stream.receive()
            assert isinstance(await stream.receive(), AckFrame)
