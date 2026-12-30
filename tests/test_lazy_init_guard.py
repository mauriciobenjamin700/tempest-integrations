"""Guard: the lazy packages resolve lazily, and the type-checker sees the names.

Three things drift silently: a subpackage added on disk and not to its parent
(``AttributeError`` at the consumer who reaches it as an attribute, and only
there, because an import of it works), a root that starts importing submodules
eagerly (every caller pays for schemas of providers it does not use;
``payment.openpix`` alone builds hundreds of Pydantic models), and a
module-level ``__getattr__`` the type-checker can see. That last one makes
``from tempest_integrations.payment.stripe import StrpeClient`` type-check: a
checker takes the hook as a promise that any name exists.
"""

from __future__ import annotations

import ast
import importlib
import json
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import tempest_integrations

PACKAGE: Path = Path(tempest_integrations.__path__[0])
"""Where the package is on disk."""


def visible_hooks(root: Path) -> list[str]:
    """List the module-level ``__getattr__`` a type-checker sees.

    A hook inside ``if not TYPE_CHECKING:`` is not a direct child of the
    module, and a checker skips that branch.

    Args:
        root (Path): Directory to scan.

    Returns:
        list[str]: ``<path>:<line>`` of each one, sorted.
    """
    return [
        f"{path.relative_to(root).as_posix()}:{node.lineno}"
        for path in sorted(root.rglob("*.py"))
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name == "__getattr__"
    ]


def lazy_packages() -> list[str]:
    """List the packages that resolve a name through ``__getattr__``.

    Returns:
        list[str]: Dotted names, sorted.
    """
    names: list[str] = [
        tempest_integrations.__name__,
        *(
            module.name
            for module in pkgutil.walk_packages(
                tempest_integrations.__path__, f"{tempest_integrations.__name__}."
            )
        ),
    ]
    return sorted(
        name for name in names if hasattr(importlib.import_module(name), "__getattr__")
    )


def subpackages() -> list[str]:
    """List every package below the root.

    Returns:
        list[str]: Paths from the root, such as ``payment.openpix``, sorted.
    """
    prefix: str = f"{tempest_integrations.__name__}."
    return sorted(
        module.name.removeprefix(prefix)
        for module in pkgutil.walk_packages(tempest_integrations.__path__, prefix)
        if module.ispkg
    )


def public_root_modules() -> list[str]:
    """List the modules directly under the root that are not private.

    Returns:
        list[str]: Names without a leading underscore, sorted.
    """
    return sorted(
        info.name
        for info in pkgutil.iter_modules(tempest_integrations.__path__)
        if not info.name.startswith("_")
    )


def loaded_after(statement: str) -> list[str]:
    """List the package's modules a statement leaves in ``sys.modules``.

    Args:
        statement (str): The import to run in a fresh interpreter.

    Returns:
        list[str]: Dotted names under ``tempest_integrations``, sorted.
    """
    code = (
        "import json, sys\n"
        f"{statement}\n"
        "print(json.dumps(sorted(m for m in sys.modules "
        "if m.startswith('tempest_integrations.'))))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    modules: list[str] = json.loads(completed.stdout)
    return modules


def mypy_output(directory: Path) -> list[str]:
    """Type-check the files of a consumer that has the package installed.

    Args:
        directory (Path): Where the consumer's modules are.

    Returns:
        list[str]: What ``mypy --strict`` reports, one line each.
    """
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--strict",
            "--no-error-summary",
            "--cache-dir",
            str(directory / "cache"),
            *sorted(path.name for path in directory.glob("*.py")),
        ],
        cwd=directory,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.stderr == ""
    return completed.stdout.splitlines()


def test_all_lists_every_submodule_on_disk() -> None:
    """``__all__`` is the version plus every public direct submodule."""
    on_disk = set(public_root_modules())
    assert set(tempest_integrations.__all__) == on_disk | {"__version__"}


def test_importing_the_package_loads_no_submodule() -> None:
    """A bare ``import tempest_integrations`` loads no module of the package."""
    assert loaded_after("import tempest_integrations") == []


@pytest.mark.parametrize("provider", ["openpix", "mercado_pago"])
def test_importing_a_provider_does_not_build_its_schemas(provider: str) -> None:
    """The generated models load on first use, not on import."""
    loaded = loaded_after(f"import tempest_integrations.payment.{provider}")
    assert f"tempest_integrations.payment.{provider}.schemas" not in loaded


def test_every_subpackage_is_an_attribute_of_its_parent() -> None:
    """``import tempest_integrations as t`` reaches all of them by dots.

    Each path starts from an interpreter where nothing of the package is
    loaded: importing a submodule anywhere sets it on the parent, which is how
    a missing one stays hidden from the rest of the suite.
    """
    code = (
        "import functools, importlib, json, sys\n"
        "unreachable = []\n"
        f"for path in {subpackages()!r}:\n"
        "    for name in [n for n in sys.modules"
        " if n.partition('.')[0] == 'tempest_integrations']:\n"
        "        del sys.modules[name]\n"
        "    root = importlib.import_module('tempest_integrations')\n"
        "    try:\n"
        "        functools.reduce(getattr, path.split('.'), root)\n"
        "    except AttributeError:\n"
        "        unreachable.append(path)\n"
        "print(json.dumps(unreachable))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert json.loads(completed.stdout) == []


@pytest.mark.parametrize(
    ("package", "lazy"),
    [("payment", "mercado_pago"), ("payment", "openpix"), ("messaging", "zap_ws")],
)
def test_the_parent_does_not_load_the_subpackage(package: str, lazy: str) -> None:
    """Reaching it by attribute is what loads it."""
    loaded = loaded_after(f"import tempest_integrations.{package}")
    assert f"tempest_integrations.{package}.{lazy}" not in loaded


def test_two_star_imports_do_not_fight_over_a_name() -> None:
    """No two modules directly under the root export the same name.

    ``payment`` lists ``mercado_pago``. If ``testing`` listed its own, the
    second star import would replace the provider with its fakes.
    """
    owners: dict[str, list[str]] = {}
    for root_name in public_root_modules():
        module = importlib.import_module(f"{tempest_integrations.__name__}.{root_name}")
        for name in module.__all__:
            owners.setdefault(name, []).append(root_name)
    assert {name: where for name, where in owners.items() if len(where) > 1} == {}


def test_an_unknown_name_raises_attribute_error() -> None:
    """A name that is not a submodule is an ``AttributeError``."""
    with pytest.raises(AttributeError):
        tempest_integrations.DoesNotExist  # noqa: B018


class TestTypeCheckerView:
    """What mypy reads out of a package whose names are resolved lazily."""

    def test_no_hook_is_visible_to_it(self) -> None:
        """Every ``__getattr__`` sits under ``if not TYPE_CHECKING:``."""
        assert visible_hooks(PACKAGE) == []

    def test_the_scan_fires_on_a_bare_hook_only(self, tmp_path: Path) -> None:
        """The bare form is caught, the guarded one is not."""
        hook: str = "def __getattr__(name: str) -> object:\n    raise AttributeError\n"
        (tmp_path / "bare.py").write_text(f"X = 1\n\n\n{hook}", encoding="utf-8")
        (tmp_path / "guarded.py").write_text(
            "if not TYPE_CHECKING:\n\n"
            + "".join(f"    {line}\n" for line in hook.splitlines()),
            encoding="utf-8",
        )
        assert visible_hooks(tmp_path) == ["bare.py:4"]

    def test_it_knows_every_subpackage_as_an_attribute(self, tmp_path: Path) -> None:
        """The attribute that works at run time is not an error to mypy."""
        (tmp_path / "consumer.py").write_text(
            "import tempest_integrations as t\n\n"
            + "".join(f"print(t.{path}.__name__)\n" for path in subpackages()),
            encoding="utf-8",
        )
        assert mypy_output(tmp_path) == []

    def test_it_knows_every_exported_name_and_no_other(self, tmp_path: Path) -> None:
        """One consumer imports all of ``__all__``, the other has a typo."""
        packages: list[str] = lazy_packages()
        assert "tempest_integrations.payment.openpix" in packages
        for index, package in enumerate(packages):
            exported: list[str] = importlib.import_module(package).__all__
            (tmp_path / f"exported_{index}.py").write_text(
                "".join(f"from {package} import {name}\n" for name in exported),
                encoding="utf-8",
            )
        (tmp_path / "typo.py").write_text(
            "".join(
                f"from {package} import DoesNotExist as typo_{index}\n"
                for index, package in enumerate(packages)
            ),
            encoding="utf-8",
        )
        assert mypy_output(tmp_path) == [
            f'typo.py:{line}: error: Module "{package}" has no attribute '
            '"DoesNotExist"  [attr-defined]'
            for line, package in enumerate(packages, start=1)
        ]
