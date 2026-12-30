"""Builds each WhatsApp provider for the contract suite, over a fake transport."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from tempest_common.http import HTTPClient

from tempest_integrations.messaging.whatsapp import (
    CLOUD_API_BASE_URL,
    CLOUD_API_SIGNATURE_HEADER,
    EVOLUTION_TOKEN_HEADER,
    CloudApiWhatsAppProvider,
    EvolutionWhatsAppProvider,
    WhatsAppProvider,
    ZapWhatsAppProvider,
)
from tempest_integrations.messaging.zap import (
    ZAP_WEBHOOK_SIGNATURE_HEADER,
    zap_http_client,
)
from tempest_integrations.testing import (
    FAKE_WEBHOOK_TOKEN_HEADER,
    FakeWhatsAppProvider,
    make_cloud_api_webhook,
    make_evolution_webhook,
    make_whatsapp_inbound,
    make_zap_inbound,
    sign_cloud_api_webhook,
)


@dataclass
class Harness:
    """One provider and what the contract suite needs to drive it.

    Attributes:
        provider (WhatsAppProvider): The provider under test.
        requests (list[httpx.Request]): Every request it made, in order.
        sign (Callable[[bytes], dict[str, str]]): The headers that
            authenticate a webhook body with the harness secret.
        inbound_text_body (bytes): A webhook body carrying one text ``"oi"``
            from ``5586999990001``.
        send_ok (Callable[[], httpx.Response]): The provider's answer to a
            successful send.
        expected_first_id (str): The message id of the first successful send:
            the one ``send_ok`` carries, or the one the provider generates.
        signs_body (bool): Whether what ``sign`` returns depends on the body.
            ``False`` for a provider authenticated by a static token.
    """

    provider: WhatsAppProvider
    requests: list[httpx.Request]
    sign: Callable[[bytes], dict[str, str]]
    inbound_text_body: bytes
    send_ok: Callable[[], httpx.Response]
    expected_first_id: str = "out-1"
    signs_body: bool = True


HarnessFactory = Callable[[Callable[[httpx.Request], httpx.Response], str], Harness]
"""``(handler, secret) -> Harness``.

A factory has to wrap ``handler`` so that every outgoing request is appended to
``Harness.requests``; build both the provider and ``sign`` with a blank
``secret`` too, which the contract uses to check that such a provider refuses
every webhook; and make ``send_ok`` return the provider's successful send reply
carrying ``expected_first_id``.
"""


def _fake(handler: Callable[[httpx.Request], httpx.Response], secret: str) -> Harness:
    """Build the harness of :class:`FakeWhatsAppProvider`.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Ignored, the fake
            makes no request.
        secret (str): Its webhook token.

    Returns:
        Harness: The harness.
    """
    return Harness(
        provider=FakeWhatsAppProvider(webhook_token=secret),
        requests=[],
        sign=lambda body: {FAKE_WEBHOOK_TOKEN_HEADER: secret},
        inbound_text_body=make_whatsapp_inbound(),
        send_ok=lambda: httpx.Response(200),
        expected_first_id="fake-1",
        signs_body=False,
    )


def _evolution(
    handler: Callable[[httpx.Request], httpx.Response], secret: str
) -> Harness:
    """Build the harness of :class:`EvolutionWhatsAppProvider`.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Answers its
            requests.
        secret (str): Its webhook token.

    Returns:
        Harness: The harness.
    """
    requests: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        """Keep the request and let ``handler`` answer it.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: What ``handler`` answers.
        """
        requests.append(request)
        return handler(request)

    http = HTTPClient(
        base_url="http://evolution.test",
        default_headers={"apikey": "key"},
        transport=httpx.MockTransport(record),
    )
    return Harness(
        provider=EvolutionWhatsAppProvider(http, instance="main", webhook_token=secret),
        requests=requests,
        sign=lambda body: {EVOLUTION_TOKEN_HEADER: secret},
        inbound_text_body=make_evolution_webhook(),
        send_ok=lambda: httpx.Response(
            201,
            json={
                "key": {
                    "remoteJid": "5586999990001@s.whatsapp.net",
                    "fromMe": True,
                    "id": "out-1",
                },
                "status": "PENDING",
                "message": {"conversation": "oi"},
                "messageType": "conversation",
                "messageTimestamp": 1_780_000_000,
            },
        ),
        signs_body=False,
    )


def _cloud_api(
    handler: Callable[[httpx.Request], httpx.Response], secret: str
) -> Harness:
    """Build the harness of :class:`CloudApiWhatsAppProvider`.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Answers its
            requests.
        secret (str): Its app secret.

    Returns:
        Harness: The harness.
    """
    requests: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        """Keep the request and let ``handler`` answer it.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: What ``handler`` answers.
        """
        requests.append(request)
        return handler(request)

    http = HTTPClient(
        base_url=CLOUD_API_BASE_URL,
        default_headers={"Authorization": "Bearer token"},
        transport=httpx.MockTransport(record),
    )
    return Harness(
        provider=CloudApiWhatsAppProvider(
            http,
            phone_number_id="1234567890",
            app_secret=secret,
            verify_token="verify",
        ),
        requests=requests,
        sign=lambda body: {
            CLOUD_API_SIGNATURE_HEADER: sign_cloud_api_webhook(body, secret)
        },
        inbound_text_body=make_cloud_api_webhook(),
        send_ok=lambda: httpx.Response(
            200,
            json={
                "messaging_product": "whatsapp",
                "contacts": [{"input": "5586999990001", "wa_id": "5586999990001"}],
                "messages": [{"id": "out-1"}],
            },
        ),
    )


def _zap(handler: Callable[[httpx.Request], httpx.Response], secret: str) -> Harness:
    """Build the harness of :class:`ZapWhatsAppProvider`.

    ``sign`` computes the HMAC itself, because ``sign_zap_webhook`` refuses the
    blank secret the contract signs with.

    Args:
        handler (Callable[[httpx.Request], httpx.Response]): Answers its
            requests.
        secret (str): Its webhook secret.

    Returns:
        Harness: The harness.
    """
    requests: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        """Keep the request and let ``handler`` answer it.

        Args:
            request (httpx.Request): The request made.

        Returns:
            httpx.Response: What ``handler`` answers.
        """
        requests.append(request)
        return handler(request)

    def sign(body: bytes) -> dict[str, str]:
        """Sign a body as the gateway does.

        Args:
            body (bytes): The body.

        Returns:
            dict[str, str]: The signature header.
        """
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return {ZAP_WEBHOOK_SIGNATURE_HEADER: f"sha256={digest}"}

    http = zap_http_client(
        "http://zap.test", "key", transport=httpx.MockTransport(record)
    )
    return Harness(
        provider=ZapWhatsAppProvider(http, session="main", webhook_secret=secret),
        requests=requests,
        sign=sign,
        inbound_text_body=make_zap_inbound(
            from_="5586999990001@s.whatsapp.net", chat_key="5586999990001", text="oi"
        )
        .model_dump_json(by_alias=True)
        .encode(),
        send_ok=lambda: httpx.Response(
            202, json={"id": "out-1", "status": "queued", "deduped": False}
        ),
    )


HARNESSES: dict[str, HarnessFactory] = {
    "fake": _fake,
    "evolution": _evolution,
    "cloud_api": _cloud_api,
    "zap": _zap,
}
"""Provider name to the factory of its harness."""
