"""Guard: no module of the package imports a web framework or an ORM.

``tempest-integrations`` exists so a Django project (or a script) can use the
provider clients without installing FastAPI or SQLAlchemy
(``tempest-fastapi-sdk#1237``). A single ``from fastapi import ...`` anywhere -- at
module level, or transitively through another package module or a
dependency -- puts them back on every consumer.

Each module is imported in a fresh interpreter whose ``sys.meta_path`` starts
with a finder that refuses :data:`BLOCKED`, so an installed copy in the dev
environment cannot hide the import. The proof that it fires runs the same
probe against a synthetic module that imports ``fastapi``.

The finder also records every attempt, so a module-level
``try: import fastapi / except ImportError`` -- which swallows the refusal --
still fails: the attempt alone is the defect.

Blind spot: an import inside a function body runs only when the function is
called; the probe imports modules, it does not call them. This package has
none: the routers, the ``Depends`` factories and the ORM models stayed in
``tempest-fastapi-sdk``.
"""

from __future__ import annotations

import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import tempest_integrations

ROOT: Path = Path(__file__).resolve().parent.parent

BLOCKED: tuple[str, ...] = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "alembic",
    "tempest_fastapi_sdk",
)
"""Top-level packages the probe refuses to import."""

PROBE: str = """
import importlib, importlib.abc, sys

BLOCKED = {blocked!r}

ATTEMPTS = []

class Refuse(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".", 1)[0] in BLOCKED:
            ATTEMPTS.append(name)
            raise ImportError(f"blocked framework import: {{name}}")
        return None

sys.meta_path.insert(0, Refuse())
importlib.import_module({module!r})
leaked = sorted(m for m in sys.modules if m.split(".", 1)[0] in BLOCKED)
assert not leaked, leaked
assert not ATTEMPTS, f"blocked framework import attempted: {{ATTEMPTS}}"
"""
"""Script run in the child interpreter; ``{module}`` is the one to import."""


def package_modules() -> list[str]:
    """List every module of the package, subpackages included.

    Returns:
        list[str]: Dotted names, sorted.
    """
    names: list[str] = ["tempest_integrations"]
    names.extend(
        info.name
        for info in pkgutil.walk_packages(
            tempest_integrations.__path__, prefix="tempest_integrations."
        )
    )
    return sorted(names)


def probe(
    module: str, *, extra_path: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Import ``module`` in a child interpreter with the frameworks blocked.

    Args:
        module (str): Dotted module name.
        extra_path (Path | None): Directory prepended to ``PYTHONPATH``.

    Returns:
        subprocess.CompletedProcess[str]: The finished child.
    """
    paths: list[str] = [str(ROOT)]
    if extra_path is not None:
        paths.insert(0, str(extra_path))
    return subprocess.run(
        [sys.executable, "-c", PROBE.format(blocked=BLOCKED, module=module)],
        env={"PYTHONPATH": ":".join(paths), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_walk_finds_every_subpackage() -> None:
    """The scan is not vacuous: every subpackage is in it."""
    modules = set(package_modules())
    for sub in (
        "errors",
        "messaging.zap.webhooks",
        "messaging.zap_ws.stream",
        "payment.adapters.mercado_pago",
        "payment.adapters.openpix",
        "payment.base",
        "payment.mercado_pago.client",
        "payment.openpix.schemas",
        "payment.stripe.client",
        "places.gmaps_scraper.client",
        "places.google_places.client",
        "scraping.apify.client",
        "social.instagram.client",
        "social.linkedin.client",
        "storage.google_drive.client",
        "subscriptions.revenuecat.client",
        "testing.mercado_pago.orders_api",
    ):
        assert f"tempest_integrations.{sub}" in modules


@pytest.mark.parametrize("module", package_modules())
def test_module_imports_without_frameworks(module: str) -> None:
    """Every module imports with FastAPI, Starlette, SQLAlchemy and Alembic refused."""
    result = probe(module)
    assert result.returncode == 0, result.stderr


def test_the_guard_fires_on_a_framework_import(tmp_path: Path) -> None:
    """A module that does ``from fastapi import FastAPI`` fails the probe."""
    (tmp_path / "offender.py").write_text(
        "from fastapi import FastAPI\n", encoding="utf-8"
    )
    result = probe("offender", extra_path=tmp_path)
    assert result.returncode != 0
    assert "blocked framework import: fastapi" in result.stderr


def test_the_guard_fires_on_a_swallowed_import(tmp_path: Path) -> None:
    """A module-level ``try`` around the import still fails the probe."""
    (tmp_path / "hedged.py").write_text(
        "try:\n    import fastapi\nexcept ImportError:\n    fastapi = None\n",
        encoding="utf-8",
    )
    result = probe("hedged", extra_path=tmp_path)
    assert result.returncode != 0
    assert "blocked framework import attempted: ['fastapi']" in result.stderr


def test_the_guard_fires_on_the_sdk_itself(tmp_path: Path) -> None:
    """``tempest-fastapi-sdk`` is a development tool, never a package import."""
    (tmp_path / "circular.py").write_text(
        "from tempest_fastapi_sdk.core.enums import BaseStrEnum\n", encoding="utf-8"
    )
    result = probe("circular", extra_path=tmp_path)
    assert result.returncode != 0
    assert "blocked framework import: tempest_fastapi_sdk" in result.stderr


def test_the_guard_fires_on_a_transitive_import(tmp_path: Path) -> None:
    """A module importing a module that imports SQLAlchemy fails too."""
    (tmp_path / "inner.py").write_text("import sqlalchemy.orm\n", encoding="utf-8")
    (tmp_path / "outer.py").write_text("import inner\n", encoding="utf-8")
    result = probe("outer", extra_path=tmp_path)
    assert result.returncode != 0
    assert "blocked framework import: sqlalchemy" in result.stderr
