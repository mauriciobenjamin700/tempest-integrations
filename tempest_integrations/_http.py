"""HTTP client adjustments shared by the adapters of this package."""

from __future__ import annotations

import copy
import dataclasses

from tempest_common.http import HTTPClient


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
