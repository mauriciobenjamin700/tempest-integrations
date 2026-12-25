"""The simulated Orders API keeps its orders in SQLite across restarts.

A restart is a new simulator built over the same file; the subprocess test
stops a real ``tempest mercado-pago fake-api --state-file`` and starts
another one, which is what a ``docker compose restart`` does.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from tempest_integrations.testing.mercado_pago import (
    FakeMercadoPagoOrdersAPI,
    SqliteOrdersStateStore,
)

SERVER_START_TIMEOUT: float = 20.0
"""Seconds a ``fake-api`` subprocess has to start answering."""


def pix_body(reference: str = "pedido-1") -> dict[str, Any]:
    """Build a Pix create body like the adapter sends.

    Args:
        reference (str): The ``external_reference``.

    Returns:
        dict[str, Any]: The body.
    """
    return {
        "type": "online",
        "processing_mode": "automatic",
        "total_amount": "19.90",
        "external_reference": reference,
        "payer": {"email": "comprador@example.com"},
        "transactions": {
            "payments": [
                {
                    "amount": "19.90",
                    "payment_method": {"id": "pix", "type": "bank_transfer"},
                }
            ]
        },
    }


class TestStore:
    """:class:`SqliteOrdersStateStore` on its own."""

    def test_a_missing_file_loads_nothing(self, tmp_path: Path) -> None:
        """No file yet: ``load`` is ``None`` and creates nothing."""
        store = SqliteOrdersStateStore(tmp_path / "state.sqlite")

        assert store.load() is None
        assert not store.path.exists()

    def test_save_then_load_is_the_same_snapshot(self, tmp_path: Path) -> None:
        """Orders, replies, instance and counter come back equal, in order."""
        api = FakeMercadoPagoOrdersAPI()
        with httpx.Client(transport=api.transport()) as client:
            for key in ("a", "b"):
                client.post(
                    "https://api/v1/orders",
                    json=pix_body(),
                    headers={"X-Idempotency-Key": key},
                )
        store = SqliteOrdersStateStore(tmp_path / "nested" / "state.sqlite")

        store.save(api.snapshot())
        loaded = store.load()

        assert loaded == api.snapshot()
        assert loaded is not None
        assert list(loaded.orders) == api.order_ids
