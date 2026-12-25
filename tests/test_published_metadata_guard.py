"""What gets published carries no agent instructions and no private detail.

``CLAUDE.md`` is written for whoever edits this repository, not for whoever
installs the package; the author's work e-mail does not belong in the metadata
of a public package; and an evidence file named the place where a sandbox
credential is kept.

Blind spot: the guard reads ``pyproject.toml`` and the text files, not the
built archive. ``uv build`` and ``tar tzf`` on the result answer that.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT: Path = Path(__file__).resolve().parent.parent

PRIVATE: re.Pattern[str] = re.compile(r"/home/\w+|/Users/\w+|~/\.(?:cache|config)\b")
"""A home directory, or where a machine keeps its configuration and cache."""

SKIPPED_DIRECTORIES: frozenset[str] = frozenset({"site", "dist"})
"""Build output."""

TEXT_SUFFIXES: frozenset[str] = frozenset(
    {"", ".json", ".md", ".py", ".toml", ".yaml", ".yml"}
)
"""What the repository keeps as text; the empty one is the ``Makefile``."""


def project_table() -> dict[str, Any]:
    """Load ``pyproject.toml``.

    Returns:
        dict[str, Any]: The parsed file.
    """
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def private_mentions(root: Path) -> list[str]:
    """List the lines that carry a detail of one machine.

    This file is left out: it spells the patterns it looks for.

    Args:
        root (Path): Repository root.

    Returns:
        list[str]: ``<path>:<line>`` of every hit, sorted.
    """
    found: list[str] = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if parts[0] in SKIPPED_DIRECTORIES or any(p.startswith(".") for p in parts):
            continue
        if path.suffix not in TEXT_SUFFIXES or not path.is_file():
            continue
        if path == Path(__file__).resolve():
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        found.extend(
            f"{path.relative_to(root).as_posix()}:{number}"
            for number, line in enumerate(lines, start=1)
            if PRIVATE.search(line)
        )
    return found


class TestPublishedMetadata:
    """The distributions carry the package, and nothing private."""

    def test_agent_instructions_stay_out_of_both_distributions(self) -> None:
        """The sdist takes every file of the repository unless told not to."""
        targets = project_table()["tool"]["hatch"]["build"]["targets"]
        assert "CLAUDE.md" in targets["sdist"]["exclude"]
        assert "**/CLAUDE.md" in targets["wheel"]["exclude"]

    def test_the_author_is_a_name_without_an_email(self) -> None:
        """PyPI prints ``Author-email`` on the page of the package."""
        authors: list[dict[str, str]] = project_table()["project"]["authors"]
        assert [sorted(author) for author in authors] == [["name"]]


class TestPrivateMentions:
    """No path of the maintainer's machine in the repository."""

    def test_the_repository_has_none(self) -> None:
        """Every tracked text file is read, the tests included."""
        assert private_mentions(ROOT) == []

    @pytest.mark.parametrize("name", ["CLAUDE.md", "vendor/notes.yaml", "Makefile"])
    def test_fires_on_a_home_path_and_on_a_machine_directory(
        self, tmp_path: Path, name: str
    ) -> None:
        """The three forms, in the kinds of file where they have appeared."""
        page: Path = tmp_path / name
        page.parent.mkdir(exist_ok=True)
        page.write_text(
            "see /home/someone/work\nread it from ~/.config/tool/x.env\nfine\n"
            "the script is in ~/.cache/tool/probe.py\n",
            encoding="utf-8",
        )
        assert private_mentions(tmp_path) == [f"{name}:{n}" for n in (1, 2, 4)]
