"""Guard: what a docstring points at exists in this repository.

The code came from ``tempest-fastapi-sdk``, where some names a docstring links
to stayed (the routers, the FastAPI dependencies, the zap inbox). A link such
as ``:func:`~tempest_integrations.messaging.zap.make_zap_webhook_dependency```
then sends the reader to a name this package does not have, and nothing else
fails. Every dotted path in the sources, docstrings included, is imported here.

The same move left two more kinds of pointer behind, checked in the docstrings
of the package, the scripts and the tests: a file of that repository, and an
issue number of its tracker. A file has to exist, and an issue has to name the
repository it is in (``tempest-fastapi-sdk#238``), since a bare number reads as
one of this repository.

Blind spot: a role with a bare name (``:class:`ZapInbox```) carries no path to
resolve, so it is left to review. So is a version number: ``0.260.0`` says
nothing about whose it is.
"""

from __future__ import annotations

import ast
import importlib
import re
from collections.abc import Iterator
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent
PACKAGE: str = "tempest_integrations"

_PATH_RE: re.Pattern[str] = re.compile(rf"\b{PACKAGE}(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
_FILE_RE: re.Pattern[str] = re.compile(
    rf"(?<![\w/.-])(?:{PACKAGE}|docs|scripts|tests|vendor)/[\w./-]+"
    r"\.(?:json|md|py|toml|yaml|yml)\b"
)
"""A file of this repository, and not the tail of a longer path or URL."""

_ISSUE_RE: re.Pattern[str] = re.compile(r"(?<![\w./-])#\d{2,}\b")
"""An issue number with no repository before it."""


def dotted_paths(source: str) -> set[str]:
    """List the dotted paths of this package that a source names.

    Args:
        source (str): Text of a Python file.

    Returns:
        set[str]: Every path that starts with the package name.
    """
    return set(_PATH_RE.findall(source))


def resolves(path: str) -> bool:
    """Tell whether a dotted path is a module or an attribute of one.

    A Pydantic field and an annotated attribute without a default are not
    class attributes, so both are looked up by name in the declaration.

    Args:
        path (str): Dotted path, such as ``package.module.Class.method``.

    Returns:
        bool: Whether every segment exists.
    """
    parts: list[str] = path.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            found: object = importlib.import_module(".".join(parts[:cut]))
        except ModuleNotFoundError:
            continue
        for name in parts[cut:]:
            if hasattr(found, name):
                found = getattr(found, name)
                continue
            declared: dict[str, object] = {
                **getattr(found, "__annotations__", {}),
                **getattr(found, "model_fields", {}),
            }
            return name in declared
        return True
    return False


def docstrings(root: Path) -> Iterator[tuple[str, str]]:
    """Read every string statement of the repository's Python sources.

    That is each docstring, and each string written under a constant.

    Args:
        root (Path): Repository root.

    Yields:
        tuple[str, str]: ``path:line`` of the string, and its text.
    """
    for directory in (PACKAGE, "scripts", "tests"):
        for file in sorted((root / directory).rglob("*.py")):
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    yield f"{file.relative_to(root)}:{node.lineno}", node.value.value


class TestDocstringReferences:
    """The paths the package names, and the shape of a dead one."""

    def test_every_dotted_path_resolves(self) -> None:
        """No source of the package names a path that does not exist."""
        dead: dict[str, list[str]] = {}
        for file in sorted((ROOT / PACKAGE).rglob("*.py")):
            missing: list[str] = sorted(
                path
                for path in dotted_paths(file.read_text(encoding="utf-8"))
                if not resolves(path)
            )
            if missing:
                dead[str(file.relative_to(ROOT))] = missing
        assert dead == {}

    def test_a_name_that_stayed_in_the_sdk_is_caught(self) -> None:
        """The form that was in the sources is reported as dead."""
        source: str = (
            ":func:`~tempest_integrations.messaging.zap.make_zap_webhook_dependency`"
        )
        assert [path for path in dotted_paths(source) if not resolves(path)] == [
            "tempest_integrations.messaging.zap.make_zap_webhook_dependency"
        ]

    def test_every_cited_file_exists(self) -> None:
        """A path that only ``tempest-fastapi-sdk`` has is a dead end here."""
        absent = [
            f"{where}: {path}"
            for where, text in docstrings(ROOT)
            for path in _FILE_RE.findall(text)
            if not (ROOT / path).exists()
        ]
        assert absent == []

    def test_every_issue_names_its_repository(self) -> None:
        """A number alone would be an issue of this repository."""
        bare = [
            f"{where}: {number}"
            for where, text in docstrings(ROOT)
            for number in _ISSUE_RE.findall(text)
        ]
        assert bare == []

    def test_the_two_patterns_on_known_shapes(self) -> None:
        """The first half was in the sources; the second is not a reference."""
        assert _FILE_RE.findall("(``docs/recipes/mercado-pago-sandbox.md``)") == [
            "docs/recipes/mercado-pago-sandbox.md"
        ]
        assert _ISSUE_RE.findall("(issues #498 and #753)") == ["#498", "#753"]
        assert _FILE_RE.findall("https://www.revenuecat.com/docs/x/v1.yaml") == []
        assert _ISSUE_RE.findall("order#42, tempest-fastapi-sdk#238") == []
