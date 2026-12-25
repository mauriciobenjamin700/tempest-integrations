"""Guard: the counts a package docstring states are the ones the code has.

A refresh of a provider's document changes how many schemas and operations the
generated client carries. The drift tests pin the new numbers, and nothing
read the prose: one docstring of ``payment.mercado_pago`` said 305 schemas and
another said 332, with 305 on disk.

Each entry of :data:`CLAIMS` is the sentence of a module docstring that
carries the numbers, and what they count. Rewording the sentence fails too, so
the entry goes with it. A function's docstring carries no count at all: there
is one place to keep right.

Blind spot: a number that counts something else, the docs pages and
``vendor/``.
"""

from __future__ import annotations

import ast
import enum
import inspect
import re
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel

from tempest_integrations import messaging, payment
from tempest_integrations.messaging import zap
from tempest_integrations.payment import mercado_pago, openpix, stripe


def operations(client: type) -> int:
    """Count the operations of a generated client.

    Args:
        client (type): The client class.

    Returns:
        int: Its public coroutine methods.
    """
    return sum(
        inspect.iscoroutinefunction(member) and not name.startswith("_")
        for name, member in vars(client).items()
    )


def subclasses(module: ModuleType, base: type) -> int:
    """Count the exported classes that derive from ``base``.

    Args:
        module (ModuleType): A generated ``schemas`` module.
        base (type): The class to look for.

    Returns:
        int: How many names of ``__all__`` are such a class.
    """
    exported = [getattr(module, name) for name in module.__all__]
    return sum(isinstance(item, type) and issubclass(item, base) for item in exported)


MERCADO_PAGO: tuple[int, int] = (
    len(mercado_pago.schemas.__all__),
    operations(mercado_pago.MercadoPagoClient),
)
OPENPIX: tuple[int, int] = (
    len(openpix.schemas.__all__),
    operations(openpix.OpenPixClient),
)
OPENPIX_MODELS: int = subclasses(openpix.schemas, BaseModel)
OPENPIX_ENUMS: int = subclasses(openpix.schemas, enum.Enum)
ZAP: tuple[int, int] = (len(zap.schemas.__all__), operations(zap.ZapClient))

CLAIMS: dict[str, tuple[ModuleType, str, tuple[int, ...]]] = {
    "mercado_pago": (
        mercado_pago,
        r"the (\d+) Mercado Pago schemas and (\d+) operations",
        MERCADO_PAGO,
    ),
    "openpix": (
        openpix,
        r"all (\d+) OpenPix schema names and all (\d+) operations",
        OPENPIX,
    ),
    "openpix-kinds": (
        openpix,
        r"the (\d+) schema names \((\d+) models, (\d+) enums and (\d+) aliases\)",
        (
            OPENPIX[0],
            OPENPIX_MODELS,
            OPENPIX_ENUMS,
            OPENPIX[0] - OPENPIX_MODELS - OPENPIX_ENUMS,
        ),
    ),
    "openpix-models": (
        openpix,
        r"Building (\d+) Pydantic models",
        (OPENPIX_MODELS,),
    ),
    "openpix-events": (
        openpix,
        r"``OpenPixEventEnum`` \((\d+) webhook events\)",
        (len(openpix.OpenPixEventEnum),),
    ),
    "payment-openpix": (
        payment,
        r"(\d+) generated names and (\d+) operations",
        OPENPIX,
    ),
    "payment-mercado_pago": (
        payment,
        r"(\d+) schemas and (\d+) operations",
        MERCADO_PAGO,
    ),
    "payment-stripe": (
        payment,
        r"the (\d+) event types",
        (len(stripe.StripeEvent),),
    ),
    "messaging-zap": (messaging, r"(\d+) schemas, (\d+) operations", ZAP),
}
"""The sentences that state a count, and the count."""


@pytest.mark.parametrize("claim", CLAIMS)
def test_the_docstring_states_what_the_code_has(claim: str) -> None:
    """Whitespace is folded first: a sentence may wrap anywhere."""
    module, sentence, expected = CLAIMS[claim]
    prose = " ".join((module.__doc__ or "").split())
    stated = re.findall(sentence, prose)
    assert len(stated) == 1, f"{module.__name__} says it {len(stated)} times"
    numbers = stated[0] if isinstance(stated[0], tuple) else (stated[0],)
    assert tuple(int(number) for number in numbers) == expected


@pytest.mark.parametrize("module", [mercado_pago, openpix, stripe, zap])
def test_a_function_docstring_carries_no_count(module: ModuleType) -> None:
    """The second place that states a number is the one nobody updates."""
    assert module.__file__ is not None
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    counts = [
        found.group(0)
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        for found in re.finditer(
            r"\b\d+ (?:[\w-]+ ){0,2}(?:schema|operation|event)",
            " ".join((ast.get_docstring(node) or "").split()),
        )
    ]
    assert counts == []
