"""Typed HTTP client generated from the zap-api OpenAPI spec.

Do not edit by hand — run `make zap-regen` to refresh.

The client wraps an injected ``HTTPClient``, so the caller keeps
control of the base URL, timeout, retry policy, circuit breaker and
auth headers. Pass an ``httpx.MockTransport`` through the client in
tests to exercise these methods without network access.
"""

from __future__ import annotations

from datetime import date, datetime, time
from enum import Enum
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, TypeAdapter
from tempest_common.http import HTTPClient

from .schemas import (
    AcceptedResponse,
    CheckNumberResponse,
    GroupChangesResponse,
    GroupDetailResponse,
    GroupHistoryAcceptedResponse,
    GroupHistoryRequest,
    GroupListResponse,
    GroupMessagePageResponse,
    GroupSendersResponse,
    HistoryMessageDirection,
    HistoryResponse,
    QrResponse,
    ReactionRequest,
    ReadRequest,
    SendAudioBase64Request,
    SendAudioRequest,
    SendDocumentBase64Request,
    SendDocumentRequest,
    SendImageBase64Request,
    SendImageRequest,
    SendLocationRequest,
    SendStatusRequest,
    SendTextRequest,
    SendVideoBase64Request,
    SendVideoRequest,
    SessionStartResponse,
    SessionStatusResponse,
    TypingRequest,
)

DEFAULT_BASE_URL: str = "/"
"""``servers[0].url`` from the specification."""


def _dump(payload: Any) -> Any:
    """Serialize a request body to JSON-ready data.

    ``exclude_unset`` rides along with ``exclude_none`` so a field
    the caller never touched stays off the wire. An optional array
    is generated with ``default_factory=list``, and to an API
    "informed as empty" is a different claim from "not informed":
    Woovi answers ``{"splits": []}`` with 400 *O array de split
    precisa ter ao menos um item*, and accepts the same body
    without the key.

    Args:
        payload (Any): A generated schema instance, or already-plain
            data when the specification typed the body loosely.

    Returns:
        Any: ``model_dump(by_alias=True, mode="json")`` for a Pydantic
        model — the wire spelling the third party expects — and the
        value untouched for anything else.
    """
    if isinstance(payload, BaseModel):
        return payload.model_dump(
            by_alias=True,
            mode="json",
            exclude_none=True,
            exclude_unset=True,
        )
    return payload


def _validate[T](annotation: type[T], data: Any) -> T:
    """Validate a response body against the generated annotation.

    Args:
        annotation (type[_T]): The response type — a generated model,
            a ``list[Model]``, or a primitive.
        data (Any): The decoded JSON body.

    Returns:
        _T: The validated value. ``TypeAdapter`` is used rather than
        ``Model.model_validate`` so container and union annotations
        work through the same call site.

    Generic rather than ``-> Any``: every method returns this call's
    result, so an ``Any`` here made each one a
    ``no-any-return`` under a strict type checker — 98 of them on a
    real specification, in the consumer's own gate.
    """
    return TypeAdapter(annotation).validate_python(data)


def _param(value: Any) -> Any:
    """Normalize a query-parameter value for the wire.

    Args:
        value (Any): The argument as the caller passed it.

    Returns:
        Any: ``Enum`` members become their ``value`` and dates their
        ISO-8601 form; lists and tuples are normalized element-wise.
        Without this, an ``Enum`` would reach the query string through
        ``str()`` — which for ``tempest-common``'s ``BaseStrEnum`` renders
        ``"Class.MEMBER"``, not the value the third party expects.
    """
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (list, tuple)):
        return [_param(item) for item in value]
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return value


def _path_param(value: Any) -> str:
    """Escape a value into exactly one path segment.

    Args:
        value (Any): The argument as the caller passed it,
            normalized through ``_param`` first so an ``Enum``
            reaches the path as its value rather than as
            ``"Class.MEMBER"``.

    Returns:
        str: The value percent-encoded with an empty ``safe``
        set, so every reserved character is escaped — ``/``
        included, because an identifier is one segment and must
        not become two.

    Raises:
        ValueError: When the value is empty, ``.`` or ``..``.

    Without this, a reserved character does not fail: it
    *retargets*. ``order#42`` interpolated raw yields
    ``/charge/order#42``, whose fragment the HTTP client never
    sends — so the request addresses ``/charge/order``, and on a
    ``DELETE`` route that is a destructive call against a
    different resource. Percent-encoding cannot cover the dot
    segments: ``quote`` leaves ``.`` alone and the HTTP client
    resolves ``..`` before sending, so ``/charge/..`` would go
    out as a request to the parent path, with the same method
    and credentials. An empty value collapses the segment the
    same way, so the three are refused instead.
    """
    text = str(_param(value))
    if text in {"", ".", ".."}:
        raise ValueError(f"invalid path segment: {text!r}")
    return quote(text, safe="")


class ZapClient:
    """Client for zap-api (version 1.0.0)."""

    def __init__(self, client: HTTPClient) -> None:
        """Initialize the client.

        Args:
            client (HTTPClient): The transport to issue requests
                through. Build it with
                ``HTTPClient(base_url=DEFAULT_BASE_URL)`` to target
                the server the specification declares, and attach
                credentials via its ``default_headers``.
        """
        self._client: HTTPClient = client

    async def list_groups(self) -> GroupListResponse:
        """Groups this number is in.

        Read from WhatsApp and reused for a minute. Use `chat` of an entry on the other
        group endpoints and to send to the group.

        Returns:
            GroupListResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                401, 429, 500, 503.
        """
        path = "/group"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return _validate(GroupListResponse, response.json())

    async def get_group(
        self,
        chat: str,
    ) -> GroupDetailResponse:
        """One group and its members.

        Read from WhatsApp and reused for a minute.

        Args:
            chat (str): The chat value.

        Returns:
            GroupDetailResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 404, 429, 500, 503.
        """
        path = f"/group/{_path_param(chat)}"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return _validate(GroupDetailResponse, response.json())

    async def list_group_changes(
        self,
        chat: str,
        *,
        after: int | None = None,
        limit: int | None = None,
        participant: str | None = None,
    ) -> GroupChangesResponse:
        """What was stored since you last looked, oldest first.

        For following a group without a socket. Keep `nextAfter` and send it as `after`
        on the next call: nothing is skipped or repeated, and what arrived while you
        were down is still there. Messages recovered from the past also show up here,
        marked `backfilled`. For real time, use the webhook or the WebSocket.

        Args:
            chat (str): The chat value.
            after (int | None): `nextAfter` of the previous call, or the `seq` of the
                last message you have. `0` starts from the first stored message. Omitted
                from the query when None.
            limit (int | None): How many messages to return (1-200). Omitted from the
                query when None.
            participant (str | None): Only messages written by this person: phone
                digits, or the `participant` a webhook or a message of this API
                delivered. Omitted from the query when None.

        Returns:
            GroupChangesResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 500, 503.
        """
        path = f"/group/{_path_param(chat)}/changes"
        params: dict[str, Any] = {}
        if after is not None:
            params["after"] = _param(after)
        if limit is not None:
            params["limit"] = _param(limit)
        if participant is not None:
            params["participant"] = _param(participant)
        response = await self._client.request(
            "GET",
            path,
            params=params,
        )
        response.raise_for_status()
        return _validate(GroupChangesResponse, response.json())

    async def request_group_history(
        self,
        chat: str,
        *,
        body: GroupHistoryRequest | None = None,
    ) -> GroupHistoryAcceptedResponse:
        """Ask the phone for older messages.

        Asks for the messages before the oldest one stored. The answer comes from the
        paired phone, which has to be online, so `202` means asked, not received. What
        arrives is stored without firing the webhook or the WebSocket; read it from
        `messages` or `changes`.

        Args:
            chat (str): The chat value.
            body (GroupHistoryRequest): The request body. Optional.

        Returns:
            GroupHistoryAcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 409, 429, 500, 503.
        """
        path = f"/group/{_path_param(chat)}/history"
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            json=payload,
        )
        response.raise_for_status()
        return _validate(GroupHistoryAcceptedResponse, response.json())

    async def list_group_messages(
        self,
        chat: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        participant: str | None = None,
        direction: HistoryMessageDirection | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> GroupMessagePageResponse:
        """Stored messages of a group, newest first.

        `limit` is how many to read; send `nextCursor` back as `cursor` to go further
        into the past. `participant` keeps only what one person wrote.

        Args:
            chat (str): The chat value.
            limit (int | None): How many messages to return (1-200). Omitted from the
                query when None.
            cursor (str | None): `nextCursor` of the previous page. Omit it for the
                newest page. Omitted from the query when None.
            participant (str | None): Only messages written by this person: phone
                digits, or the `participant` a webhook or a message of this API
                delivered. Omitted from the query when None.
            direction (HistoryMessageDirection | None): Only messages received, or only
                messages this number sent. Omitted from the query when None.
            since (datetime | None): Only messages written at or after this instant (ISO
                8601). Omitted from the query when None.
            until (datetime | None): Only messages written before this instant (ISO
                8601). Omitted from the query when None.

        Returns:
            GroupMessagePageResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 500, 503.
        """
        path = f"/group/{_path_param(chat)}/messages"
        params: dict[str, Any] = {}
        if limit is not None:
            params["limit"] = _param(limit)
        if cursor is not None:
            params["cursor"] = _param(cursor)
        if participant is not None:
            params["participant"] = _param(participant)
        if direction is not None:
            params["direction"] = _param(direction)
        if since is not None:
            params["since"] = _param(since)
        if until is not None:
            params["until"] = _param(until)
        response = await self._client.request(
            "GET",
            path,
            params=params,
        )
        response.raise_for_status()
        return _validate(GroupMessagePageResponse, response.json())

    async def list_group_senders(
        self,
        chat: str,
    ) -> GroupSendersResponse:
        """Who wrote in a group.

        One entry per person, most recently active first, counted over the stored
        messages. Messages stored before the author was recorded are not counted.

        Args:
            chat (str): The chat value.

        Returns:
            GroupSendersResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 500, 503.
        """
        path = f"/group/{_path_param(chat)}/senders"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return _validate(GroupSendersResponse, response.json())

    async def health(self) -> None:
        """Liveness probe — always 200 while the process is up.

        Answers 200 even while WhatsApp is disconnected: the gateway still accepts sends
        into the outbox. Use /ready to gate traffic.

        Returns:
            None: Nothing — the operation answers 200 with no body.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                no error status.
        """
        path = "/health"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return None

    async def check_number(
        self,
        number: str,
    ) -> CheckNumberResponse:
        """Check whether a number is registered on WhatsApp.

        Args:
            number (str): The number value.

        Returns:
            CheckNumberResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 500.
        """
        path = f"/message/check-number/{_path_param(number)}"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return _validate(CheckNumberResponse, response.json())

    async def get_history(
        self,
        chat: str,
        *,
        limit: int | None = None,
    ) -> HistoryResponse:
        """Stored conversation with a number, newest first.

        Lets a bot rebuild context without keeping its own copy of the history. Accepts
        either the digits or the full JID the inbound webhook delivers. The raw Baileys
        envelope is never exposed.

        Args:
            chat (str): Phone digits, or the JID from the inbound webhook
            limit (int | None): The limit value. Omitted from the query when None.

        Returns:
            HistoryResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 500, 503.
        """
        path = f"/message/history/{_path_param(chat)}"
        params: dict[str, Any] = {}
        if limit is not None:
            params["limit"] = _param(limit)
        response = await self._client.request(
            "GET",
            path,
            params=params,
        )
        response.raise_for_status()
        return _validate(HistoryResponse, response.json())

    async def react(
        self,
        *,
        body: ReactionRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue an emoji reaction to a message.

        Goes through the outbox like any other send. An empty `emoji` removes a reaction
        previously sent.

        Args:
            body (ReactionRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/react"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def mark_read(
        self,
        *,
        body: ReadRequest | None = None,
    ) -> None:
        """Mark inbound messages as read (blue ticks).

        Visible to the other side, so it is an explicit call rather than something the
        gateway does on delivery. Bypasses the outbox for the same reason as presence.

        Args:
            body (ReadRequest): The request body. Optional.

        Returns:
            None: Nothing — the operation answers 204 with no body.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 503.
        """
        path = "/message/read"
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            json=payload,
        )
        response.raise_for_status()
        return None

    async def send_audio(
        self,
        *,
        body: SendAudioRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue an audio message.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendAudioRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-audio"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_audio_base64(
        self,
        *,
        body: SendAudioBase64Request | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue an audio file sent as base64.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendAudioBase64Request): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 429, 500.
        """
        path = "/message/send-audio-base64"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_document(
        self,
        *,
        body: SendDocumentRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a document message.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendDocumentRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-document"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_document_base64(
        self,
        *,
        body: SendDocumentBase64Request | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a document sent as base64.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendDocumentBase64Request): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 429, 500.
        """
        path = "/message/send-document-base64"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_image(
        self,
        *,
        body: SendImageRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue an image message.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendImageRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-image"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_image_base64(
        self,
        *,
        body: SendImageBase64Request | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue an image sent as base64.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendImageBase64Request): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 429, 500.
        """
        path = "/message/send-image-base64"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_location(
        self,
        *,
        body: SendLocationRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a location message.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendLocationRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-location"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_status(
        self,
        *,
        body: SendStatusRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a text status update.

        Publishes a text status (story) seen only by `recipients` — WhatsApp has no "all
        contacts" on the wire, so the list is required (Baileys' `statusJidList`, at
        most 256 numbers). Numbers are resolved to accounts at dispatch; one without an
        account is skipped, and the send fails only when none has one. Image and video
        status are not supported.

        When the text contains an http(s) URL, the gateway fetches the first one at
        dispatch and builds the preview Baileys sends with the message from its Open
        Graph tags (`og:title`, `og:description`, `og:image` as the thumbnail). The
        fetch only reaches public addresses — a host that resolves to a private,
        loopback or link-local address is not fetched — and is bounded in time and size.
        A page that cannot be fetched sends the text without a preview; it never fails
        the send. `linkPreview: false` skips the fetch.

        Args:
            body (SendStatusRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-status"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_text(
        self,
        *,
        body: SendTextRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a text message.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        When the text contains an http(s) URL, the gateway fetches the first one at
        dispatch and builds the preview Baileys sends with the message from its Open
        Graph tags (`og:title`, `og:description`, `og:image` as the thumbnail). The
        fetch only reaches public addresses — a host that resolves to a private,
        loopback or link-local address is not fetched — and is bounded in time and size.
        A page that cannot be fetched sends the text without a preview; it never fails
        the send. `linkPreview: false` skips the fetch.

        Args:
            body (SendTextRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-text"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_video(
        self,
        *,
        body: SendVideoRequest | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a video message.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendVideoRequest): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 500.
        """
        path = "/message/send-video"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def send_video_base64(
        self,
        *,
        body: SendVideoBase64Request | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Enqueue a video sent as base64.

        Send to a phone number with `to`, or to a group with `chat` (the `@g.us` JID the
        inbound webhook delivers as `remoteJid`). Exactly one of the two: both, or
        neither, is a `400`.

        Args:
            body (SendVideoBase64Request): The request body. Optional.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 429, 500.
        """
        path = "/message/send-video-base64"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def set_typing(
        self,
        *,
        body: TypingRequest | None = None,
    ) -> None:
        """Publish a typing / recording indicator, or clear it.

        Sent straight to WhatsApp rather than through the outbox: presence is ephemeral,
        and an indicator replayed after a restart would misreport what the sender is
        doing. WhatsApp expires it on its own, so a caller that dies mid-thought stops
        showing as typing with no cleanup call.

        Args:
            body (TypingRequest): The request body. Optional.

        Returns:
            None: Nothing — the operation answers 204 with no body.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 429, 503.
        """
        path = "/message/typing"
        payload = None if body is None else _dump(body)
        response = await self._client.request(
            "POST",
            path,
            json=payload,
        )
        response.raise_for_status()
        return None

    async def upload_audio(
        self,
        *,
        file: bytes,
        to: str | None = None,
        chat: str | None = None,
        reply_to: str | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Upload an audio file and enqueue it.

        The file travels in the request, so nothing has to be publicly reachable first —
        this is the route to use when the media exists only on the caller's disk.

        Capped at `MEDIA_MAX_BYTES` (16MB by default), enforced while the body streams:
        an oversized upload is cut off mid-flight rather than buffered in full and
        refused afterwards.

        Args:
            file (bytes): The file itself — the form's only file part
            to (str | None): Recipient phone number, digits only. Mutually exclusive
                with `chat`. Omitted from the form body when None.
            chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers
                it. Mutually exclusive with `to`. Omitted from the form body when None.
            reply_to (str | None): Message id being replied to, quoted above this one.
                Omitted from the form body when None.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 415, 429, 500.
        """
        path = "/message/upload-audio"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        data: dict[str, Any] = {}
        if to is not None:
            data["to"] = _param(to)
        if chat is not None:
            data["chat"] = _param(chat)
        if reply_to is not None:
            data["replyTo"] = _param(reply_to)
        files: dict[str, Any] = {}
        files["file"] = file
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            data=data,
            files=files,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def upload_document(
        self,
        *,
        file: bytes,
        to: str | None = None,
        chat: str | None = None,
        file_name: str | None = None,
        reply_to: str | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Upload a document and enqueue it.

        The file travels in the request, so nothing has to be publicly reachable first —
        this is the route to use when the media exists only on the caller's disk.

        Capped at `MEDIA_MAX_BYTES` (16MB by default), enforced while the body streams:
        an oversized upload is cut off mid-flight rather than buffered in full and
        refused afterwards.

        Args:
            file (bytes): The file itself — the form's only file part
            to (str | None): Recipient phone number, digits only. Mutually exclusive
                with `chat`. Omitted from the form body when None.
            chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers
                it. Mutually exclusive with `to`. Omitted from the form body when None.
            file_name (str | None): Name the recipient sees. Falls back to the uploaded
                part's own file name. Omitted from the form body when None.
            reply_to (str | None): Message id being replied to, quoted above this one.
                Omitted from the form body when None.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 415, 429, 500.
        """
        path = "/message/upload-document"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        data: dict[str, Any] = {}
        if to is not None:
            data["to"] = _param(to)
        if chat is not None:
            data["chat"] = _param(chat)
        if file_name is not None:
            data["fileName"] = _param(file_name)
        if reply_to is not None:
            data["replyTo"] = _param(reply_to)
        files: dict[str, Any] = {}
        files["file"] = file
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            data=data,
            files=files,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def upload_image(
        self,
        *,
        file: bytes,
        to: str | None = None,
        chat: str | None = None,
        caption: str | None = None,
        reply_to: str | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Upload an image and enqueue it.

        The file travels in the request, so nothing has to be publicly reachable first —
        this is the route to use when the media exists only on the caller's disk.

        Capped at `MEDIA_MAX_BYTES` (16MB by default), enforced while the body streams:
        an oversized upload is cut off mid-flight rather than buffered in full and
        refused afterwards.

        Args:
            file (bytes): The file itself — the form's only file part
            to (str | None): Recipient phone number, digits only. Mutually exclusive
                with `chat`. Omitted from the form body when None.
            chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers
                it. Mutually exclusive with `to`. Omitted from the form body when None.
            caption (str | None): The caption value. Omitted from the form body when
                None.
            reply_to (str | None): Message id being replied to, quoted above this one.
                Omitted from the form body when None.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 415, 429, 500.
        """
        path = "/message/upload-image"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        data: dict[str, Any] = {}
        if to is not None:
            data["to"] = _param(to)
        if chat is not None:
            data["chat"] = _param(chat)
        if caption is not None:
            data["caption"] = _param(caption)
        if reply_to is not None:
            data["replyTo"] = _param(reply_to)
        files: dict[str, Any] = {}
        files["file"] = file
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            data=data,
            files=files,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def upload_video(
        self,
        *,
        file: bytes,
        to: str | None = None,
        chat: str | None = None,
        caption: str | None = None,
        reply_to: str | None = None,
        idempotency_key: str | None = None,
    ) -> AcceptedResponse:
        """Upload a video and enqueue it.

        The file travels in the request, so nothing has to be publicly reachable first —
        this is the route to use when the media exists only on the caller's disk.

        Capped at `MEDIA_MAX_BYTES` (16MB by default), enforced while the body streams:
        an oversized upload is cut off mid-flight rather than buffered in full and
        refused afterwards.

        Args:
            file (bytes): The file itself — the form's only file part
            to (str | None): Recipient phone number, digits only. Mutually exclusive
                with `chat`. Omitted from the form body when None.
            chat (str | None): Group JID (`<id>@g.us`), as the inbound webhook delivers
                it. Mutually exclusive with `to`. Omitted from the form body when None.
            caption (str | None): The caption value. Omitted from the form body when
                None.
            reply_to (str | None): Message id being replied to, quoted above this one.
                Omitted from the form body when None.
            idempotency_key (str | None): Optional. Guards against a retry becoming a
                duplicate message.  Because the send is asynchronous, a lost `202`
                leaves you unable to tell whether the message was enqueued. Send a fresh
                key (a UUID) with each new message, and reuse that same key when
                retrying it: the second call returns the original row with `deduped:
                true` instead of enqueueing a second message. The key is scoped to your
                consumer, and stays claimed for as long as the row exists — so reusing
                an old key for a *new* message answers `deduped: true` and sends
                nothing.  This header does not authenticate. Auth is `x-api-key`
                (Authorize, top right). Omitted from the request headers when None.

        Returns:
            AcceptedResponse: The 202 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 413, 415, 429, 500.
        """
        path = "/message/upload-video"
        headers: dict[str, str] = {}
        if idempotency_key is not None:
            headers["idempotency-key"] = str(idempotency_key)
        data: dict[str, Any] = {}
        if to is not None:
            data["to"] = _param(to)
        if chat is not None:
            data["chat"] = _param(chat)
        if caption is not None:
            data["caption"] = _param(caption)
        if reply_to is not None:
            data["replyTo"] = _param(reply_to)
        files: dict[str, Any] = {}
        files["file"] = file
        response = await self._client.request(
            "POST",
            path,
            headers=headers,
            data=data,
            files=files,
        )
        response.raise_for_status()
        return _validate(AcceptedResponse, response.json())

    async def get_message_media(
        self,
        message_id: str,
    ) -> bytes:
        """Media bytes of a stored message.

        Addressed by the WhatsApp message id — the same id the inbound webhook delivers
        as `messageId`, and the one its `mediaUrl` points at.

        Media is fetched while the message is still in memory and never re-downloadable
        from WhatsApp afterwards, so a message whose download failed or exceeded
        `MEDIA_MAX_BYTES` is stored with a media type and no file, and answers `404`
        here.

        The response `Content-Type` is the media's own (`image/jpeg`, `video/mp4`, …),
        not `application/octet-stream`.

        Args:
            message_id (str): The WhatsApp message id (`messageId` in the webhook)

        Returns:
            bytes: The 200 response body, undecoded — the operation answers
                application/octet-stream, which is handed over as bytes rather than
                parsed.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                400, 401, 404, 503.
        """
        path = f"/message/{_path_param(message_id)}/media"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return response.content

    async def metrics(self) -> bytes:
        """Prometheus metrics (text exposition format).

        Returns:
            bytes: The 200 response body, undecoded — the operation answers text/plain,
                which is handed over as bytes rather than parsed.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                no error status.
        """
        path = "/metrics"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return response.content

    async def ready(self) -> None:
        """Readiness probe — 503 unless every paired number is connected.

        200 when at least one session is connected and no session that was ever paired
        is down. A number registered but not yet paired does not count against
        readiness. The body lists every session.

        Returns:
            None: Nothing — the operation answers 200 with no body.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                503.
        """
        path = "/ready"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return None

    async def disconnect_session(self) -> SessionStatusResponse:
        """Log out and invalidate the session.

        A deliberate logout: the reconnect loop does not undo it. Pairing again requires
        a new QR scan.

        Returns:
            SessionStatusResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                401.
        """
        path = "/session/disconnect"
        response = await self._client.request(
            "DELETE",
            path,
        )
        response.raise_for_status()
        return _validate(SessionStatusResponse, response.json())

    async def get_session_qr(self) -> QrResponse:
        """Authenticated URL of the current pairing QR.

        Returns:
            QrResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                401, 404.
        """
        path = "/session/qr"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return _validate(QrResponse, response.json())

    async def get_session_qr_image(self) -> bytes:
        """The pairing QR as a PNG.

        Served `image/png` with `Cache-Control: no-store`. Behind the same API key as
        everything else — the pairing code is never public.

        Returns:
            bytes: The 200 response body, undecoded — the operation answers image/png,
                which is handed over as bytes rather than parsed.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                401, 404.
        """
        path = "/session/qr/image"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return response.content

    async def start_session(self) -> SessionStartResponse:
        """Start the WhatsApp connection.

        Idempotent: calling it while already connected returns the current status. `qr`
        is the authenticated URL of the pairing image, not the code itself.

        Returns:
            SessionStartResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                401.
        """
        path = "/session/start"
        response = await self._client.request(
            "POST",
            path,
        )
        response.raise_for_status()
        return _validate(SessionStartResponse, response.json())

    async def get_session_status(self) -> SessionStatusResponse:
        """Status of the WhatsApp number this API key is bound to.

        Returns:
            SessionStatusResponse: The 200 response body, validated.

        Raises:
            httpx.HTTPStatusError: For any non-2xx response. The specification documents
                401.
        """
        path = "/session/status"
        response = await self._client.request(
            "GET",
            path,
        )
        response.raise_for_status()
        return _validate(SessionStatusResponse, response.json())


__all__: list[str] = [
    "DEFAULT_BASE_URL",
    "ZapClient",
]
