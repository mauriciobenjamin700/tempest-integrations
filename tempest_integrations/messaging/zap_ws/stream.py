"""Typed WebSocket client generated from the zap-api WebSocket AsyncAPI document.

Do not edit by hand — run `make zap-ws-regen` to refresh.

The connection is /ws. Directions are the client's: `send` puts a frame on the wire, and
iterating the stream yields what the server sends.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from types import TracebackType
from typing import Any

try:
    from websockets.asyncio.client import ClientConnection, connect
except ImportError as error:
    raise ImportError(
        "The zap WebSocket client requires websockets. "
        "Install with `pip install tempest-integrations[zap-ws]`."
    ) from error

from .schemas import (
    AckFrame,
    ErrorFrame,
    SendFrame,
    ServerMessageFrame,
    SubscribeFrame,
    UnsubscribeFrame,
)

DEFAULT_URL: str = "ws://127.0.0.1:3000/ws"
"""Connection URL the document's first server entry declares."""

ZapStreamClientFrame = SubscribeFrame | UnsubscribeFrame | SendFrame

ZapStreamServerFrame = AckFrame | ErrorFrame | ServerMessageFrame

_INBOUND_FRAMES: dict[str, type[ZapStreamServerFrame]] = {
    "ack": AckFrame,
    "error": ErrorFrame,
    "message": ServerMessageFrame,
}


class ZapStreamFrameError(ValueError):
    """Raised for an inbound message that is not a declared frame.

    Carries the payload so a caller can log what actually arrived. A
    server that grows a frame the checked-in document predates is the
    common cause, and the fix is to regenerate. For a message that is not
    JSON, `tag` is `None` and `payload` is the message as it arrived.
    """

    def __init__(self, tag: object, payload: Any) -> None:
        """Initialize.

        Args:
            tag (object): The discriminant value that matched nothing.
            payload (Any): The decoded frame, or the message itself
                when it is not JSON.
        """
        super().__init__(f"unknown inbound frame {tag!r}")
        self.tag: object = tag
        self.payload: Any = payload


class _ZapStreamNotJsonError(ZapStreamFrameError, json.JSONDecodeError):
    """Raised for an inbound message that is not JSON.

    It is both errors, so `except json.JSONDecodeError` catches it too.
    """

    def __init__(self, payload: str | bytes, error: Exception) -> None:
        """Initialize.

        Args:
            payload (str | bytes): The message as it arrived.
            error (Exception): What `json.loads` raised. Its message and
                position are kept when it is a `json.JSONDecodeError`.
        """
        text = payload if isinstance(payload, str) else payload.decode(errors="replace")
        decoding = error if isinstance(error, json.JSONDecodeError) else None
        json.JSONDecodeError.__init__(
            self,
            decoding.msg if decoding else f"{type(error).__name__}: {error}",
            decoding.doc if decoding else text,
            decoding.pos if decoding else 0,
        )
        self.tag = None
        self.payload = payload


def _decode(message: str | bytes) -> ZapStreamServerFrame:
    """Parse one message off the wire.

    Args:
        message (str | bytes): The message as it arrived.

    Returns:
        ZapStreamServerFrame: The parsed frame.

    Raises:
        ZapStreamFrameError: For a message that is not JSON, or whose
            `type` the document does not declare.
        pydantic.ValidationError: For a declared `type` whose fields do not
            match.
    """
    try:
        raw: Any = json.loads(message)
    except (ValueError, RecursionError) as error:
        raise _ZapStreamNotJsonError(message, error) from error
    tag = raw.get("type") if isinstance(raw, dict) else None
    model = _INBOUND_FRAMES.get(tag) if isinstance(tag, str) else None
    if model is None:
        raise ZapStreamFrameError(tag, raw)
    return model.model_validate(raw)


class ZapStream:
    """Typed client for zap-api WebSocket.

    One connection per client. WebSocket has no virtual channels, so rooms are a concept
    of the frames below, not of the transport: a client subscribes to a `remoteJid` (or
    to `*`) and receives the messages fanned out to it.

    Use it as an async context manager; iterating yields the frames
    the server sends, already parsed into their generated types.
    """

    def __init__(
        self,
        *,
        url: str = DEFAULT_URL,
        x_api_key: str,
        extra_headers: Mapping[str, str] | None = None,
    ) -> None:
        """Initialize.

        Args:
            url (str): Connection URL.
            x_api_key (str): Sent as the `x-api-key` header on the upgrade.
            extra_headers (Mapping[str, str] | None): Extra headers merged onto the
                upgrade request.
        """
        self.url: str = url
        headers: dict[str, str] = {}
        headers["x-api-key"] = x_api_key
        if extra_headers is not None:
            headers.update(extra_headers)
        self.headers: dict[str, str] = headers
        self._socket: ClientConnection | None = None

    async def __aenter__(self) -> ZapStream:
        """Open the connection.

        Returns:
            ZapStream: This client, connected.
        """
        self._socket = await connect(self.url, additional_headers=self.headers)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the connection.

        Args:
            exc_type (type[BaseException] | None): Raised type, if any.
            exc (BaseException | None): Raised exception, if any.
            traceback (TracebackType | None): Its traceback, if any.
        """
        if self._socket is not None:
            await self._socket.close()
            self._socket = None

    @property
    def socket(self) -> ClientConnection:
        """The live connection.

        Returns:
            ClientConnection: The open socket.

        Raises:
            RuntimeError: When used outside the context manager.
        """
        if self._socket is None:
            raise RuntimeError(
                "ZapStream is not connected — use it as an async context manager."
            )
        return self._socket

    async def send(self, frame: ZapStreamClientFrame) -> None:
        """Put one frame on the wire.

        Args:
            frame (ZapStreamClientFrame): The frame to send.
        """
        payload = frame.model_dump(mode="json", by_alias=True)
        await self.socket.send(json.dumps(payload))

    async def receive(self) -> ZapStreamServerFrame:
        """Read the next frame the server sends.

        Returns:
            ZapStreamServerFrame: The parsed frame.

        Raises:
            ZapStreamFrameError: For a message that is not JSON, or whose
                `type` the document does not declare. The connection stays
                open, and the next call reads the next message.
            pydantic.ValidationError: For a declared `type` whose fields do
                not match.
            websockets.exceptions.ConnectionClosed: When the connection is
                closed, whatever the code.
        """
        return _decode(await self.socket.recv())

    async def __aiter__(self) -> AsyncIterator[ZapStreamServerFrame]:
        """Iterate the frames the server sends.

        Yields:
            ZapStreamServerFrame: Each parsed frame, until the server closes
                the connection with `1000` or `1001`.

        Raises:
            ZapStreamFrameError: For a message that is not JSON, or whose
                `type` the document does not declare. The connection stays
                open, and iterating again reads on.
            pydantic.ValidationError: For a declared `type` whose fields do
                not match.
            websockets.exceptions.ConnectionClosedError: When the server
                closes with any other code, or the connection drops.
        """
        async for message in self.socket:
            yield _decode(message)


__all__: list[str] = [
    "DEFAULT_URL",
    "ZapStream",
    "ZapStreamClientFrame",
    "ZapStreamFrameError",
    "ZapStreamServerFrame",
]
