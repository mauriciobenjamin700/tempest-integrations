"""Guard: a generated module names the ``make`` target that rewrites it.

The generator signs what it writes with the command of the CLI it ships in.
This repository has no such command, so a header left as it came sends the
reader to a ``tempest openapi-client`` that writes another project's files.

Blind spot: whether running the target gives the file back. The drift test
beside each integration answers that.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT: Path = Path(__file__).resolve().parent.parent

GENERATED_MARKER: str = "Do not edit by hand"
"""What every generated module says in its docstring."""

_TARGET_RE: re.Pattern[str] = re.compile(r"`make ([a-z-]+)`")


def header(path: Path) -> str:
    """Read a module's docstring.

    Args:
        path (Path): The module.

    Returns:
        str: The docstring, empty when there is none.
    """
    return ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""


GENERATED: list[str] = [
    path.relative_to(ROOT).as_posix()
    for path in sorted((ROOT / "tempest_integrations").rglob("*.py"))
    if GENERATED_MARKER in header(path)
]


def script_of(target: str) -> Path | None:
    """Find the script a ``make`` target runs.

    Args:
        target (str): The target name.

    Returns:
        Path | None: The script, or ``None`` when the Makefile has no such
        target or the target runs none.
    """
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    recipe = re.search(
        rf"^{re.escape(target)}:[^\n]*\n\tuv run python (scripts/\S+\.py)$",
        makefile,
        re.M,
    )
    return ROOT / recipe.group(1) if recipe else None


def test_the_scan_is_not_vacuous() -> None:
    """Two OpenAPI clients, the zap pair and Stripe's events."""
    assert len(GENERATED) == 10, GENERATED


@pytest.mark.parametrize("module", GENERATED)
def test_the_header_names_the_target_that_writes_the_file(module: str) -> None:
    """The target exists, and its script writes into the module's directory."""
    named = _TARGET_RE.findall(header(ROOT / module))
    assert len(named) == 1, f"{module} names {named or 'no make target'}"
    script = script_of(named[0])
    assert script is not None, f"the Makefile has no {named[0]} that runs a script"
    directory = " / ".join(f'"{part}"' for part in Path(module).parent.parts)
    assert directory in script.read_text(encoding="utf-8"), (
        f"{module} names {named[0]}, and {script.name} does not write there"
    )


@pytest.mark.parametrize("module", GENERATED)
def test_the_text_does_not_call_another_package_the_sdk(module: str) -> None:
    """``tempest-fastapi-sdk`` calls itself "the SDK"; here nobody is."""
    assert "the SDK's" not in (ROOT / module).read_text(encoding="utf-8")
