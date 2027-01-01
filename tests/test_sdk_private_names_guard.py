"""Private names the published ``tempest-fastapi-sdk`` versions still import.

The SDK accepts any later version of this package, so dropping one of these
breaks an installed SDK on its next ``pip install``. It happened in 0.5.0 with
``_EnumSafeSchema``. The list comes from the imports of the SDK's 1.x tags.
"""

from __future__ import annotations

from importlib import import_module

import pytest

SDK_PRIVATE_IMPORTS: tuple[tuple[str, str], ...] = (
    ("payment.adapters._mercado_pago_mapping", "_cents"),
    ("payment.adapters._mercado_pago_mapping", "_payer"),
    ("payment.adapters.mercado_pago", "_cents"),
    ("payment.adapters.mercado_pago", "_payer"),
    ("payment.base", "_EnumSafeSchema"),
    ("payment.base", "_refund_reference"),
    ("subscriptions.revenuecat.webhooks", "_without_bearer"),
    ("testing._control", "_Steerable"),
    ("testing.mercado_pago._orders_api_values", "_iso"),
)
"""Module under ``tempest_integrations`` and the name the SDK takes from it."""


@pytest.mark.parametrize(("module", "name"), SDK_PRIVATE_IMPORTS)
def test_the_published_sdk_still_finds_the_name(module: str, name: str) -> None:
    """Every name resolves where the SDK looks for it."""
    assert hasattr(import_module(f"tempest_integrations.{module}"), name)
