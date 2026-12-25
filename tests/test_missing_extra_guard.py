"""Guard: a module that needs an extra says which one, and the extra delivers.

Without this, ``import tempest_integrations.places`` in a base install ends in
``No module named 'tempest_geo'``: a package the reader never asked for, under
a name PyPI spells differently, and no hint that an extra exists.

Every module of the package is imported in a fresh interpreter where the
packages that only an extra installs are refused. ``make smoke`` asks the same
question of the built wheel, in a venv where they are really absent.

Blind spot: an extra needed at call time rather than at import.
``openpix.webhook_verifier().verify`` and the service account of Google Drive
have their own tests.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT: Path = Path(__file__).resolve().parent.parent

OPTIONAL: dict[str, str] = {
    "cryptography": "cryptography",
    "jwt": "pyjwt",
    "tempest_geo": "tempest-geo",
    "websockets": "websockets",
}
"""What only an extra installs: import name to distribution name."""

NEEDS_AN_EXTRA: dict[str, str] = {
    "tempest_integrations.messaging.zap_ws": "zap-ws",
    "tempest_integrations.places": "places",
    "tempest_integrations.testing.gmaps_scraper": "places",
}
"""The modules, or packages, that do not import in a base install."""

_REFUSE: str = f"""
import functools, importlib, json, pkgutil, sys

class Refuse:
    def find_spec(self, name, path=None, target=None):
        root = name.partition(".")[0]
        if root in {sorted(OPTIONAL)!r}:
            raise ModuleNotFoundError(f"No module named {{root!r}}", name=root)

sys.meta_path.insert(0, Refuse())
import tempest_integrations

failures = {{}}
"""
"""Makes the interpreter one where no extra was installed."""

_IMPORT_EVERYTHING: str = """
pending = ["tempest_integrations"]
while pending:
    name = pending.pop()
    try:
        module = importlib.import_module(name)
    except ImportError as error:
        failures[name] = [type(error).__name__, str(error)]
        continue
    pending += [
        f"{name}.{info.name}" for info in pkgutil.iter_modules(
            getattr(module, "__path__", [])
        )
    ]
"""
"""Imports the package top down, and does not enter one that failed."""

_REACH_BY_ATTRIBUTE: str = """
for name in ("messaging.zap_ws", "places"):
    try:
        functools.reduce(getattr, name.split("."), tempest_integrations)
    except ImportError as error:
        failures[f"tempest_integrations.{name}"] = [type(error).__name__, str(error)]
"""
"""Reaches the two packages by dots, with no import statement of their own."""


def without_extras(body: str) -> dict[str, tuple[str, str]]:
    """Run code that fills ``failures`` where no optional package exists.

    Args:
        body (str): What to run after :data:`_REFUSE`.

    Returns:
        dict[str, tuple[str, str]]: Module to the name and the message of the
        exception it raised.
    """
    completed = subprocess.run(
        [sys.executable, "-c", f"{_REFUSE}{body}\nprint(json.dumps(failures))"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    raised: dict[str, list[str]] = json.loads(completed.stdout)
    return {name: (kind, message) for name, (kind, message) in raised.items()}


@pytest.fixture(scope="module")
def failures() -> dict[str, tuple[str, str]]:
    """Import every module without the optional packages.

    Returns:
        dict[str, tuple[str, str]]: Module to the name and the message of the
        exception it raised.
    """
    return without_extras(_IMPORT_EVERYTHING)


def test_only_the_known_modules_need_an_extra(
    failures: dict[str, tuple[str, str]],
) -> None:
    """A provider that starts to need one is added here, and to the docs."""
    assert sorted(failures) == sorted(NEEDS_AN_EXTRA)


@pytest.mark.parametrize("module", NEEDS_AN_EXTRA)
def test_the_error_names_the_extra(
    failures: dict[str, tuple[str, str]], module: str
) -> None:
    """The message carries the command, as the other two extras' messages do."""
    kind, message = failures[module]
    assert kind == "ImportError"
    assert (
        f"Install with `pip install tempest-integrations[{NEEDS_AN_EXTRA[module]}]`."
        in message
    )


def test_reaching_it_by_attribute_raises_the_same(
    failures: dict[str, tuple[str, str]],
) -> None:
    """``t.messaging.zap_ws`` names the extra, instead of denying the name."""
    reached = without_extras(_REACH_BY_ATTRIBUTE)
    assert reached == {
        name: failures[name]
        for name in (
            "tempest_integrations.messaging.zap_ws",
            "tempest_integrations.places",
        )
    }


def test_messaging_does_not_ask_for_it_on_its_own() -> None:
    """A star import and ``help()`` load what the module lists.

    With ``zap_ws`` in ``__all__`` or in ``__dir__``, both would end in an
    ``ImportError`` for whoever only uses ``zap``.
    """
    body = (
        "import pydoc\n"
        "scope = {}\n"
        "exec('from tempest_integrations.messaging import *', scope)\n"
        "assert scope['zap'].ZapClient\n"
        "assert pydoc.render_doc(tempest_integrations.messaging)\n"
    )
    assert without_extras(body) == {}


def test_the_extra_it_names_installs_what_is_missing(
    failures: dict[str, tuple[str, str]],
) -> None:
    """The message also names the package, and the extra declares it."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras: dict[str, list[str]] = project["project"]["optional-dependencies"]
    for module, (_, message) in failures.items():
        declared: set[str] = {
            re.split(r"[<>=!~\[ ]", requirement, maxsplit=1)[0]
            for requirement in extras[NEEDS_AN_EXTRA[module]]
        }
        assert [name for name in OPTIONAL.values() if name in message] == sorted(
            declared
        ), module
