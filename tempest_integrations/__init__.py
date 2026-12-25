"""Ready-made clients for third-party services.

Everything under here talks to somebody else's API. The grouping is by
**what the third party does** (``payment``, ``messaging``, ``identity``,
``storage``, ``subscriptions``, and whatever follows), not by vendor name, so a service
that swaps providers changes one import segment instead of hunting through a
flat namespace.

Each integration is a subpackage. For OpenPix, Mercado Pago and zap, the
client and the schemas are generated from the provider's own document and
checked in, next to hand-written pieces for what the document leaves out. The
others are written by hand; in Stripe's, only the event types are generated.
Nothing here is imported by ``import tempest_integrations``; reach for the
provider you use.

.. code-block:: python

    from tempest_integrations.messaging.zap import ZapClient
    from tempest_integrations.payment.openpix import OpenPixClient
    from tempest_integrations.payment.stripe import StripeClient

No module imports FastAPI, Starlette or SQLAlchemy, so the package works from
Django or a plain script. The routers, ``Depends`` factories and ORM models
over these clients live in ``tempest-fastapi-sdk``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tempest_integrations import errors as errors
    from tempest_integrations import identity as identity
    from tempest_integrations import messaging as messaging
    from tempest_integrations import payment as payment
    from tempest_integrations import places as places
    from tempest_integrations import scraping as scraping
    from tempest_integrations import social as social
    from tempest_integrations import storage as storage
    from tempest_integrations import subscriptions as subscriptions
    from tempest_integrations import testing as testing

__version__: str = "0.3.0"
"""Version of the installed distribution, kept equal to ``pyproject.toml``."""

__all__: list[str] = [
    "__version__",
    "errors",
    "identity",
    "messaging",
    "payment",
    "places",
    "scraping",
    "social",
    "storage",
    "subscriptions",
    "testing",
]

if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        """Resolve a submodule on first access."""
        if name in __all__:
            from importlib import import_module

            module = import_module(f"{__name__}.{name}")
            globals()[name] = module
            return module
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """List the exported submodules."""
    return sorted({*globals(), *__all__})
