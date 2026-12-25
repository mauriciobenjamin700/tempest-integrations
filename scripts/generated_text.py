"""What this repository changes in the text the generator writes.

The generator comes with ``tempest-fastapi-sdk`` and writes for a service that
runs its CLI, so its output names a command that does not exist here and calls
that package "the SDK". Every ``regen_*.py`` that calls it passes each module
through this file. The drift tests compare the result, so the change is never
made by hand.
"""

from __future__ import annotations

SIGNATURES: tuple[str, ...] = (
    "rerun `tempest openapi-client` to refresh.",
    "rerun the generator to refresh.",
)
"""How the OpenAPI and the AsyncAPI emitters tell the reader to refresh."""

THE_SDK: str = "the SDK's ``BaseStrEnum``"
"""How the OpenAPI emitter names the enum base, which here is another package's."""


def edit(source: str, edits: tuple[tuple[str, str], ...]) -> str:
    """Apply text replacements, refusing one that no longer applies.

    Args:
        source (str): The module as the generator wrote it.
        edits (tuple[tuple[str, str], ...]): Pairs of old and new text.

    Returns:
        str: The module with every replacement made.

    Raises:
        ValueError: When an old text does not occur exactly once, which means
            the generator changed what it writes.
    """
    for old, new in edits:
        if source.count(old) != 1:
            raise ValueError(
                f"the generator wrote {source.count(old)} times, not once: {old!r}"
            )
        source = source.replace(old, new)
    return source


def adopt(source: str, target: str) -> str:
    """Make a generated module describe this repository.

    The header names the ``make`` target that rewrites the module, and
    :data:`THE_SDK`, where the module says it, becomes ``tempest-common``'s.

    Args:
        source (str): The module as the generator wrote it.
        target (str): The target, such as ``openpix-regen``.

    Returns:
        str: The module, changed in its docstrings only.

    Raises:
        ValueError: When the header carries none of :data:`SIGNATURES`, which
            means the generator changed how it signs.
    """
    for signature in SIGNATURES:
        if signature in source:
            signed = edit(source, ((signature, f"run `make {target}` to refresh."),))
            return signed.replace(THE_SDK, "``tempest-common``'s ``BaseStrEnum``")
    raise ValueError("the generator signed the module in an unknown way")
