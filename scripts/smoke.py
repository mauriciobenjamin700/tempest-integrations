"""Smoke test of an installed wheel, run by ``make smoke`` in a clean venv.

Run it with ``python -I`` from the venv the wheel went into, so the checkout
is not on ``sys.path`` and every import resolves from the installed copy.

Checks, in order: FastAPI, Starlette, SQLAlchemy and Alembic are refused at
import and none of them is installed; ``import tempest_integrations`` loads no
submodule; every module imports, or raises an ``ImportError`` that names the
extra it needs; every lazy name resolves; a payment fake answers.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import pkgutil
import sys
from collections.abc import Sequence
from types import ModuleType

BLOCKED: frozenset[str] = frozenset({"fastapi", "starlette", "sqlalchemy", "alembic"})
"""Top-level packages refused at import and required to be absent."""

MIN_MODULES: int = 77
"""Fewest modules the wheel must carry (the 0.1.0 count without extras, measured)."""

EXTRAS: dict[str, str] = {"tempest_geo": "places", "websockets": "zap-ws"}
"""Packages a module imports at the top, by the extra that installs them."""


class Refuse(importlib.abc.MetaPathFinder):
    """Meta-path finder that refuses every :data:`BLOCKED` package."""

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: ModuleType | None = None,
    ) -> importlib.machinery.ModuleSpec | None:
        """Refuse a blocked package, let anything else through.

        Args:
            fullname (str): Dotted name being imported.
            path (Sequence[str] | None): Parent package path.
            target (ModuleType | None): Module being reloaded.

        Returns:
            importlib.machinery.ModuleSpec | None: Always ``None`` for
            packages that are not blocked.

        Raises:
            ImportError: When ``fullname`` is under a blocked package.
        """
        if fullname.split(".", 1)[0] in BLOCKED:
            raise ImportError(f"blocked framework import: {fullname}")
        return None


def main() -> None:
    """Run every check and print the version.

    Raises:
        AssertionError: When a check fails.
    """
    assert all(importlib.util.find_spec(name) is None for name in BLOCKED), (
        "a framework is installed with the base wheel"
    )
    sys.meta_path.insert(0, Refuse())

    import tempest_integrations

    loaded = [name for name in sys.modules if name.startswith("tempest_integrations.")]
    assert loaded == [], f"the root import loaded {loaded}"

    modules = [
        info.name
        for info in pkgutil.walk_packages(
            tempest_integrations.__path__, prefix="tempest_integrations."
        )
    ]
    skipped: list[str] = []
    for name in modules:
        try:
            importlib.import_module(name)
        except ImportError as error:
            cause = error.__cause__
            absent = cause.name if isinstance(cause, ModuleNotFoundError) else None
            if absent not in EXTRAS:
                raise
            hint = f"pip install tempest-integrations[{EXTRAS[absent]}]"
            assert hint in str(error), f"{name} does not name the extra: {error}"
            skipped.append(name)
    assert len(modules) >= MIN_MODULES, modules
    missing = [
        name
        for name in tempest_integrations.__all__
        if f"tempest_integrations.{name}" not in skipped
        and not hasattr(tempest_integrations, name)
    ]
    assert missing == [], missing

    from tempest_integrations.testing import FakePixProvider

    assert FakePixProvider(provider_name="sandbox").provider_name == "sandbox"
    leaked = sorted(BLOCKED & {name.split(".", 1)[0] for name in sys.modules})
    assert leaked == [], f"framework imported: {leaked}"
    print("Smoke OK (base) · version =", tempest_integrations.__version__)
    print("Needs an extra:", ", ".join(skipped) or "none")


if __name__ == "__main__":
    main()
