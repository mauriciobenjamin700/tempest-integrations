"""Say what a failed Pix create proves, for the adapters of this package.

``HTTPClient`` repeats a failed request and raises only the last failure. A
first attempt that lost its answer, followed by a refused connection, looks
from outside like nothing was ever sent. So the classified create sends one
request at a time, here, and remembers whether any of them may have landed.

The table is in :mod:`tempest_integrations.payment.routing`.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
from collections.abc import Awaitable, Callable
from typing import Final

import httpx
from tempest_common.http import CircuitOpenError, HTTPClient, RetryPolicy

from tempest_integrations.errors import (
    PixCreateError,
    PixCreateInvalidError,
    PixCreateRejectedError,
    PixCreateUnavailableError,
    PixCreateUncertainError,
)
from tempest_integrations.payment.base import PixCharge

INVALID_STATUSES: Final[frozenset[int]] = frozenset({400, 413, 422})
"""The provider read the request and refused its data."""

REJECTED_STATUSES: Final[frozenset[int]] = frozenset(
    {401, 402, 403, 404, 405, 406, 410, 411, 414, 415, 431}
)
"""The provider refused this account, route or format, before any charge.

``408``, ``409``, ``423``, ``425`` and ``429`` are left out: they can speak
of a request that is still being processed.
"""

NOT_SENT_ERRORS: Final[tuple[type[Exception], ...]] = (
    CircuitOpenError,
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
    httpx.UnsupportedProtocol,
)
"""Failures raised before the first byte of the request is written.

``httpx`` raises them while it opens the connection (TLS included) or waits
for a free one, and the breaker of ``HTTPClient`` before calling ``httpx``.
"""


def single_attempt(http: HTTPClient) -> HTTPClient:
    """Return a client that sends each request once.

    Args:
        http (HTTPClient): The configured client.

    Returns:
        HTTPClient: A copy that shares the connection pool, the headers and
        the circuit breaker; ``http`` itself when it already sends once.
    """
    if not isinstance(http, HTTPClient) or http.retry_policy.max_attempts == 1:
        return http
    single = copy.copy(http)
    single.retry_policy = dataclasses.replace(http.retry_policy, max_attempts=1)
    return single


def _classify(
    error: Exception,
    *,
    provider: str,
    reference: str,
    is_invalid: Callable[[httpx.Response], bool] | None,
) -> PixCreateError:
    """Turn the failure of one attempt into what it proves.

    Args:
        error (Exception): What the attempt raised.
        provider (str): The adapter's ``provider_name``.
        reference (str): The charge's reference.
        is_invalid (Callable[[httpx.Response], bool] | None): Recognizes an
            answer that refuses the data under another status.

    Returns:
        PixCreateError: The error, with ``error`` as its cause. What is not
        recognized is uncertain.
    """
    kind: type[PixCreateError] = PixCreateUncertainError
    status: int | None = None
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status in INVALID_STATUSES or (
            is_invalid is not None and is_invalid(error.response)
        ):
            kind = PixCreateInvalidError
        elif status in REJECTED_STATUSES:
            kind = PixCreateRejectedError
    elif isinstance(error, NOT_SENT_ERRORS):
        kind = PixCreateUnavailableError
    failure = kind.build(provider, reference, upstream_status=status)
    failure.__cause__ = error
    return failure


def _worth_repeating(error: Exception, policy: RetryPolicy) -> bool:
    """Tell whether ``HTTPClient`` would have repeated this attempt.

    Args:
        error (Exception): What the attempt raised.
        policy (RetryPolicy): The policy of the configured client.

    Returns:
        bool: The same answer its own retry loop gives.
    """
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in policy.retry_statuses
    if isinstance(error, httpx.ReadTimeout):
        return policy.retry_on_read_timeout
    return isinstance(
        error,
        (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError),
    )


async def create_classified[BodyT](
    build: Callable[[], BodyT],
    send: Callable[[BodyT], Awaitable[PixCharge]],
    *,
    provider: str,
    reference: str,
    policy: RetryPolicy,
    is_invalid: Callable[[httpx.Response], bool] | None = None,
) -> PixCharge:
    """Create a charge, repeating as ``policy`` says, and classify a failure.

    Args:
        build (Callable[[], BodyT]): Builds the body, before anything is
            sent.
        send (Callable[[BodyT], Awaitable[PixCharge]]): One create, sent once
            and idempotent on the reference.
        provider (str): The adapter's ``provider_name``.
        reference (str): The charge's reference.
        policy (RetryPolicy): The policy of the configured client.
        is_invalid (Callable[[httpx.Response], bool] | None): Recognizes an
            answer that refuses the data under another status.

    Returns:
        PixCharge: The created charge.

    Raises:
        PixCreateInvalidError: If the body cannot be built.
        PixCreateError: The first uncertain failure when there was one,
            whatever came after it; otherwise the last failure.
    """
    try:
        body = build()
    except ValueError as error:
        raise PixCreateInvalidError.build(provider, reference) from error
    uncertain: PixCreateUncertainError | None = None
    attempt = 1
    while True:
        try:
            return await send(body)
        except Exception as error:
            failure = _classify(
                error, provider=provider, reference=reference, is_invalid=is_invalid
            )
            repeat = attempt < policy.max_attempts and _worth_repeating(error, policy)
        if uncertain is None and isinstance(failure, PixCreateUncertainError):
            uncertain = failure
        if not repeat:
            raise uncertain or failure
        await asyncio.sleep(policy.sleep_for(attempt))
        attempt += 1
