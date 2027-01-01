"""Regression tests ensuring integration clients avoid eager heavy imports."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT: Path = Path(__file__).resolve().parents[2]

LIGHTWEIGHT_CLIENT_MODULES: tuple[str, ...] = (
    "tempest_integrations.scraping.apify.client",
    "tempest_integrations.subscriptions.revenuecat.client",
    "tempest_integrations.places.google_places.client",
    "tempest_integrations.places.gmaps_scraper.client",
    "tempest_integrations.social.instagram.client",
    "tempest_integrations.social.linkedin.client",
    "tempest_integrations.storage.google_drive.client",
    "tempest_integrations.payment.stripe.client",
    "tempest_integrations.payment.openpix.client",
    "tempest_integrations.payment.mercado_pago.client",
    "tempest_integrations.payment.base",
    "tempest_integrations.identity.keycloak.client",
    "tempest_integrations.messaging.zap.client",
    "tempest_integrations.messaging.zap_ws.stream",
)


@pytest.mark.parametrize("module_name", LIGHTWEIGHT_CLIENT_MODULES)
def test_client_import_does_not_load_fastapi_or_sqlalchemy(module_name: str) -> None:
    """Importing a client must leave fastapi and sqlalchemy out of sys.modules."""
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(REPO_ROOT)!r}); "
        f"import {module_name}; "
        "assert 'fastapi' not in sys.modules, 'fastapi loaded eagerly'; "
        "assert 'sqlalchemy' not in sys.modules, 'sqlalchemy loaded eagerly'"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"Importing {module_name} failed or loaded heavy deps:\n"
        f"STDOUT: {result.stdout}\nSTDERR: {result.stderr}"
    )
