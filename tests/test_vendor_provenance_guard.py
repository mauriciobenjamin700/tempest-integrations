"""Guard: ``vendor/PROVENANCE.md`` describes the files that are in ``vendor/``.

The generated modules come from those documents, so the file records where each
was obtained, its digest and what is made of it. It was written for
``tempest-fastapi-sdk`` and went on describing that repository: paths that do
not exist here, a test that had been renamed, an overlay count without the
operations removed as deprecated, and no row for the two zap documents. Nothing
failed, and a hand edit to ``stripe-api-facts.yaml`` passed the whole suite.

Blind spot: the prose around the tables, and the date a document was obtained,
are left to review.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT: Path = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import mercadopago_overlay  # noqa: E402

VENDOR: Path = ROOT / "vendor"
PROVENANCE: str = (VENDOR / "PROVENANCE.md").read_text(encoding="utf-8")

VERBS: frozenset[str] = frozenset(
    {"delete", "get", "head", "options", "patch", "post", "put"}
)
"""The keys of an OpenAPI path item that are operations."""

_ROW_RE: re.Pattern[str] = re.compile(
    r"^\| `(?P<name>[\w.-]+)` \|.*\| `(?P<sha>[0-9a-f]{12})` \| (?P<size>[\d.]+) \|$",
    re.MULTILINE,
)
"""One line of the inventory: file, origin, date, digest and size."""

_PATH_RE: re.Pattern[str] = re.compile(
    r"`((?:docs|scripts|tempest_\w+|tests|vendor)/[\w./{},-]+(?:::\w+)*)`"
)
"""A path in code font, with the braces and the test id it may carry."""


def documents(vendor: Path) -> set[str]:
    """List the vendored documents, without what is written about them.

    Args:
        vendor (Path): The ``vendor/`` directory.

    Returns:
        set[str]: File names.
    """
    return {
        file.name
        for file in vendor.iterdir()
        if file.name != "PROVENANCE.md" and not file.name.endswith("-evidence.md")
    }


def inventory(text: str) -> dict[str, tuple[str, int]]:
    """Read the inventory table.

    Args:
        text (str): Content of ``PROVENANCE.md``.

    Returns:
        dict[str, tuple[str, int]]: Digest prefix and size, by file name.
    """
    return {
        row["name"]: (row["sha"], int(row["size"].replace(".", "")))
        for row in _ROW_RE.finditer(text)
    }


def fields(text: str, name: str) -> dict[str, str]:
    """Read the field table of one document's section.

    Args:
        text (str): Content of ``PROVENANCE.md``.
        name (str): The file the section is about.

    Returns:
        dict[str, str]: Value by field, empty when there is no section.
    """
    _, _, rest = text.partition(f"\n## `{name}`\n")
    section = rest.partition("\n## ")[0]
    return dict(re.findall(r"^\| ([^|]+) \| (.+) \|$", section, re.MULTILINE))


def missing_paths(text: str, root: Path) -> list[str]:
    """List the paths the text names and the repository does not have.

    Args:
        text (str): Content of ``PROVENANCE.md``.
        root (Path): Repository root.

    Returns:
        list[str]: Paths and test ids that lead nowhere, sorted.
    """
    missing: set[str] = set()
    for cited in _PATH_RE.findall(text):
        path, *node = cited.split("::")
        pieces = [part.split(",") for part in re.split(r"[{}]", path)]
        for file in ("".join(choice) for choice in itertools.product(*pieces)):
            if not (root / file).exists():
                missing.add(file)
            elif node:
                source = (root / file).read_text(encoding="utf-8")
                if not all(re.search(rf"\b(?:class|def) {n}\b", source) for n in node):
                    missing.add(cited)
    return sorted(missing)


def numbers(field: str) -> list[int]:
    """Read the counts of a field.

    Args:
        field (str): Such as ``2 paths fixed, 7 operations added``.

    Returns:
        list[int]: The numbers, in order.
    """
    return [int(found) for found in re.findall(r"\b\d+\b", field)]


class TestInventory:
    """One row per document, with the bytes that are on disk."""

    def test_every_document_has_a_row_and_a_row_has_a_document(self) -> None:
        """The two zap documents were generated from and not listed."""
        assert set(inventory(PROVENANCE)) == documents(VENDOR)

    @pytest.mark.parametrize("name", sorted(documents(VENDOR)))
    def test_the_row_carries_the_digest_and_the_size(self, name: str) -> None:
        """An edit by hand, or a refresh that forgot the row, stops here."""
        payload = (VENDOR / name).read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        assert inventory(PROVENANCE).get(name) == (digest[:12], len(payload))


class TestSections:
    """What each section states about its document."""

    @pytest.mark.parametrize(
        "name",
        ["mercadopago-openapi.yaml", "openpix-openapi.json", "zap-openapi.yaml"],
    )
    def test_the_counts_are_the_document_s(self, name: str) -> None:
        """Operations and component schemas, counted from the file."""
        text = (VENDOR / name).read_text(encoding="utf-8")
        document: dict[str, Any] = (
            json.loads(text) if name.endswith(".json") else yaml.safe_load(text)
        )
        operations = sum(
            verb in VERBS for item in document["paths"].values() for verb in item
        )
        stated = fields(PROVENANCE, name)
        assert stated.get("Operações") == str(operations)
        assert stated.get("Schemas em `components`") == str(
            len(document["components"]["schemas"])
        )

    def test_the_overlay_counts_are_what_the_overlay_does(self) -> None:
        """The fifteen deprecated operations were left out of the sum."""
        text = (VENDOR / "mercadopago-openapi.yaml").read_text(encoding="utf-8")
        _, report = mercadopago_overlay.apply(yaml.safe_load(text))
        stated = fields(PROVENANCE, "mercadopago-openapi.yaml")
        assert numbers(stated["Overlay"]) == [
            len(report.moved_paths),
            len(report.added_operations),
            len(report.removed_operations),
            len(report.deprecated_operations),
        ]
        assert numbers(stated["Marcadas na docstring"]) == [
            len(report.unverified_operations),
            len(report.unrouted_operations),
        ]


class TestPaths:
    """A path named here is a path of this repository."""

    def test_every_path_exists(self) -> None:
        """Files, brace alternatives and the ids of tests."""
        assert missing_paths(PROVENANCE, ROOT) == []

    def test_the_forms_it_had_are_reported(self) -> None:
        """The other repository's package, and a test that was renamed."""
        drift = "tests/integrations/payment/mercado_pago/test_generated_drift.py"
        text = (
            "`tempest_fastapi_sdk/integrations/payment/openpix/{schemas,client}.py`"
            f" and `{drift}::TestVendoredSpec::test_a_name_nobody_wrote`"
        )
        assert missing_paths(text, ROOT) == [
            "tempest_fastapi_sdk/integrations/payment/openpix/client.py",
            "tempest_fastapi_sdk/integrations/payment/openpix/schemas.py",
            f"{drift}::TestVendoredSpec::test_a_name_nobody_wrote",
        ]
