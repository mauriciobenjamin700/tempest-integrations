"""The Mercado Pago webhook core: verify before the event is parsed."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from tempest_integrations.payment.mercado_pago import (
    MERCADO_PAGO_DATA_ID_QUERY,
    MERCADO_PAGO_REQUEST_ID_HEADER,
    MERCADO_PAGO_SIGNATURE_HEADER,
    MercadoPagoEventEnum,
    MercadoPagoWebhookEvent,
    parse_event,
    sign_manifest,
    verify_signature,
)

Route = Callable[[httpx.Request], httpx.Response]
"""A route a service writes, driven through ``httpx.MockTransport``."""

SECRET: str = "mp-webhook-secret"
DATA_ID: str = "123456789"
REQUEST_ID: str = "bb56a2f1-6aae-46ac-982e-9dcd3581d08e"
STALE_TIMESTAMP: str = "1742505638"
BODY: bytes = json.dumps(
    {
        "action": "payment.updated",
        "type": "payment",
        "data": {"id": DATA_ID},
    }
).encode()


def _signature(
    *,
    data_id: str = DATA_ID,
    request_id: str = REQUEST_ID,
    timestamp: str | None = None,
    secret: str = SECRET,
) -> str:
    """Build the ``x-signature`` value Mercado Pago would send.

    Args:
        data_id (str): The ``data.id`` the signature covers.
        request_id (str): The ``x-request-id`` the signature covers.
        timestamp (str | None): The ``ts`` component. ``None`` signs the
            current second, which is what a live delivery carries and what
            the default replay window accepts.
        secret (str): The secret to sign with.

    Returns:
        str: A ``ts=...,v1=...`` header value.
    """
    if timestamp is None:
        timestamp = str(int(time.time()))
    digest = sign_manifest(
        secret=secret, data_id=data_id, request_id=request_id, timestamp=timestamp
    )
    return f"ts={timestamp},v1={digest}"


class TestReceivingRoute:
    """End to end through a route that records every verified event."""

    def _app(
        self, secret: str = SECRET, **options: Any
    ) -> tuple[Route, list[MercadoPagoWebhookEvent]]:
        """Build a route that verifies, parses and records each notification.

        Args:
            secret (str): The configured webhook secret.
            **options (Any): Forwarded to ``verify_signature``.

        Returns:
            tuple[Route, list[MercadoPagoWebhookEvent]]: The route and the
            list it appends each verified event to.
        """
        calls: list[MercadoPagoWebhookEvent] = []

        def receive(request: httpx.Request) -> httpx.Response:
            """Verify, then record and echo the notification."""
            data_id = request.url.params.get(MERCADO_PAGO_DATA_ID_QUERY, "")
            if not verify_signature(
                secret=secret,
                signature_header=request.headers.get(MERCADO_PAGO_SIGNATURE_HEADER, ""),
                data_id=data_id,
                request_id=request.headers.get(MERCADO_PAGO_REQUEST_ID_HEADER, ""),
                **options,
            ):
                return httpx.Response(401)
            event = parse_event(
                request.content,
                data_id=data_id,
                query_type=request.url.params.get("type"),
            )
            calls.append(event)
            return httpx.Response(
                200,
                json={
                    "data_id": event.data_id,
                    "topic": event.topic,
                    "event": event.event,
                },
            )

        return receive, calls

    def _stale(self, app: Route) -> Any:
        """Deliver a correctly signed notification with a months-old ``ts``.

        Args:
            app (Route): The application under test.

        Returns:
            Any: The ``httpx`` response.
        """
        return self._post(
            app,
            headers={
                MERCADO_PAGO_SIGNATURE_HEADER: _signature(timestamp=STALE_TIMESTAMP),
                MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
            },
        )

    def _post(
        self,
        app: Route,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        body: bytes = BODY,
    ) -> Any:
        """Deliver one notification to the app.

        Args:
            app (Route): The application under test.
            params (dict[str, str] | None): Query string; defaults to the
                ``data.id`` and ``type`` Mercado Pago appends.
            headers (dict[str, str] | None): Headers; defaults to a valid
                signature and request id.
            body (bytes): Raw body.

        Returns:
            Any: The ``httpx`` response.
        """
        client = httpx.Client(
            transport=httpx.MockTransport(app), base_url="http://service"
        )
        return client.post(
            "/webhooks/mercado-pago",
            params=(
                params
                if params is not None
                else {MERCADO_PAGO_DATA_ID_QUERY: DATA_ID, "type": "payment"}
            ),
            headers=(
                headers
                if headers is not None
                else {
                    MERCADO_PAGO_SIGNATURE_HEADER: _signature(),
                    MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
                }
            ),
            content=body,
        )

    def test_valid_delivery_returns_the_event(self) -> None:
        """A signed delivery reaches the handler with the parsed event."""
        app, calls = self._app()

        response = self._post(app)

        assert response.status_code == 200
        assert response.json() == {
            "data_id": DATA_ID,
            "topic": "payment",
            "event": "payment",
        }
        assert len(calls) == 1
        event = calls[0]
        assert event.event is MercadoPagoEventEnum.PAYMENT
        assert event.payload["action"] == "payment.updated"
        assert event.body == BODY

    def test_a_live_orders_delivery_verifies_and_keeps_its_id(self) -> None:
        """A delivery shaped as the live ones, through the route.

        ``data.id`` arrives uppercase, the provider signs it lowercase. The
        digest is written out with :mod:`hmac`, not with ``sign_manifest``,
        so the expected value does not come from the code under test.
        """
        app, calls = self._app()
        order_id = "ORD01M7B5HWREYRJCAPJ61QTF1SRW"
        timestamp = str(int(time.time()))
        manifest = f"id:{order_id.lower()};request-id:{REQUEST_ID};ts:{timestamp};"
        digest = hmac.new(
            SECRET.encode("utf-8"), manifest.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        response = self._post(
            app,
            params={MERCADO_PAGO_DATA_ID_QUERY: order_id, "type": "order"},
            headers={
                MERCADO_PAGO_SIGNATURE_HEADER: f"ts={timestamp},v1={digest}",
                MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
            },
            body=json.dumps(
                {"action": "order.canceled", "type": "order", "data": {"id": order_id}}
            ).encode(),
        )

        assert response.status_code == 200
        assert calls[0].data_id == order_id
        assert calls[0].event is MercadoPagoEventEnum.ORDER

    def test_wrong_secret_is_401_and_handler_never_runs(self) -> None:
        """A signature from another secret is refused before the handler."""
        app, calls = self._app()

        response = self._post(
            app,
            headers={
                MERCADO_PAGO_SIGNATURE_HEADER: _signature(secret="other"),
                MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
            },
        )

        assert response.status_code == 401
        assert calls == []

    def test_tampered_data_id_is_401(self) -> None:
        """Pointing a valid signature at another resource does not verify."""
        app, calls = self._app()

        response = self._post(
            app, params={MERCADO_PAGO_DATA_ID_QUERY: "999", "type": "payment"}
        )

        assert response.status_code == 401
        assert calls == []

    def test_missing_signature_header_is_401(self) -> None:
        """An unsigned POST is not authenticated."""
        app, calls = self._app()

        response = self._post(app, headers={MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID})

        assert response.status_code == 401
        assert calls == []

    def test_missing_request_id_header_is_401(self) -> None:
        """Dropping a header the signature covered changes the manifest."""
        app, calls = self._app()

        response = self._post(
            app, headers={MERCADO_PAGO_SIGNATURE_HEADER: _signature()}
        )

        assert response.status_code == 401
        assert calls == []

    def test_missing_data_id_query_is_401(self) -> None:
        """Dropping the query parameter the signature covered is refused."""
        app, calls = self._app()

        response = self._post(app, params={"type": "payment"})

        assert response.status_code == 401
        assert calls == []

    def test_data_id_is_read_from_the_query_not_the_body(self) -> None:
        """The signed ``data.id`` is the query's, even when the body differs."""
        app, calls = self._app()
        body = json.dumps({"type": "payment", "data": {"id": "from-body"}}).encode()

        response = self._post(app, body=body)

        assert response.status_code == 200
        assert calls[0].data_id == DATA_ID

    def test_delivery_signed_without_data_id_verifies(self) -> None:
        """The manifest omits an absent ``data.id``, and so does the check."""
        app, calls = self._app()

        response = self._post(
            app,
            params={"type": "payment"},
            headers={
                MERCADO_PAGO_SIGNATURE_HEADER: _signature(data_id=""),
                MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
            },
        )

        assert response.status_code == 200
        assert calls[0].data_id == ""

    def test_empty_secret_refuses_everything(self) -> None:
        """No configured secret is not an open endpoint."""
        app, _ = self._app(secret="")

        response = self._post(
            app,
            headers={
                MERCADO_PAGO_SIGNATURE_HEADER: _signature(secret=""),
                MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
            },
        )

        assert response.status_code == 401

    def test_tolerance_rejects_a_stale_delivery(self) -> None:
        """With a window set, a replayed old ``ts`` is refused."""
        app, calls = self._app(tolerance_seconds=300.0)

        response = self._stale(app)

        assert response.status_code == 401
        assert calls == []

    def test_default_window_rejects_a_stale_delivery(self) -> None:
        """Without ``tolerance_seconds``, a replayed old ``ts`` is refused.

        Before the default window, this delivery reached the handler: the
        signature was valid, and nothing checked the timestamp it covers.
        """
        app, calls = self._app()

        response = self._stale(app)

        assert response.status_code == 401
        assert calls == []

    def test_none_window_accepts_a_stale_delivery(self) -> None:
        """``tolerance_seconds=None`` keeps the upstream behaviour."""
        app, calls = self._app(tolerance_seconds=None)

        response = self._stale(app)

        assert response.status_code == 200
        assert len(calls) == 1

    def test_tolerance_accepts_a_fresh_delivery(self) -> None:
        """With a window set, a current ``ts`` verifies."""
        app, calls = self._app(tolerance_seconds=300.0)
        fresh = str(int(time.time()))

        response = self._post(
            app,
            headers={
                MERCADO_PAGO_SIGNATURE_HEADER: _signature(timestamp=fresh),
                MERCADO_PAGO_REQUEST_ID_HEADER: REQUEST_ID,
            },
        )

        assert response.status_code == 200
        assert len(calls) == 1

    @pytest.mark.parametrize(
        ("body", "params", "topic", "event"),
        [
            (b"not json", {"type": "payment"}, "payment", MercadoPagoEventEnum.PAYMENT),
            (
                json.dumps({"type": "brand_new_topic"}).encode(),
                {},
                "brand_new_topic",
                MercadoPagoEventEnum.UNKNOWN,
            ),
            (b"{}", {}, "", None),
        ],
    )
    def test_topic_resolution(
        self,
        body: bytes,
        params: dict[str, str],
        topic: str,
        event: MercadoPagoEventEnum | None,
    ) -> None:
        """A verified delivery is never dropped over its body or topic.

        Args:
            body (bytes): Raw body delivered.
            params (dict[str, str]): Query besides ``data.id``.
            topic (str): Expected ``topic``.
            event (MercadoPagoEventEnum | None): Expected ``event``.
        """
        app, calls = self._app()

        response = self._post(
            app, params={MERCADO_PAGO_DATA_ID_QUERY: DATA_ID, **params}, body=body
        )

        assert response.status_code == 200
        assert calls[0].topic == topic
        assert calls[0].event is event
        assert calls[0].body == body
