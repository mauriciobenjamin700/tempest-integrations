"""Stand-ins for the third parties a service talks to.

Every fake here implements one of this package's provider seams and talks to
nobody: no credential, no sandbox account, no network. ``FakeZapClient`` is
the partial one: it implements ``send_text``, ``send_status`` and
``get_message_media``. Two uses, one object: run the app locally without
signing up for anything, and assert on a flow in a test without a hand-written
mock.

What separates these from a mock is that they are **steerable**. A mock
answers the call you set up; these hold state and let you move it: mark a Pix
charge paid, make the next send fail with the error the real client raises.

Resolution is lazy: a fake imports its seam's module, so eager imports here
would load every provider into a process that asked for one of them.

Example:
    >>> from tempest_integrations.testing import FakePixProvider
    >>> provider = FakePixProvider()
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tempest_integrations.testing import mercado_pago as mercado_pago
    from tempest_integrations.testing.apify import ApifyActorCall as ApifyActorCall
    from tempest_integrations.testing.apify import FakeApifyClient as FakeApifyClient
    from tempest_integrations.testing.gmaps_scraper import (
        FakeGmapsScraperClient as FakeGmapsScraperClient,
    )
    from tempest_integrations.testing.keycloak import (
        FakeKeycloakServer as FakeKeycloakServer,
    )
    from tempest_integrations.testing.keycloak import (
        KeycloakActionsEmail as KeycloakActionsEmail,
    )
    from tempest_integrations.testing.linkedin import (
        FakeLinkedInClient as FakeLinkedInClient,
    )
    from tempest_integrations.testing.linkedin import (
        PublishedLinkedInPost as PublishedLinkedInPost,
    )
    from tempest_integrations.testing.linkedin import (
        UploadedLinkedInImage as UploadedLinkedInImage,
    )
    from tempest_integrations.testing.mercado_pago import (
        FakeMercadoPagoOrdersAPI as FakeMercadoPagoOrdersAPI,
    )
    from tempest_integrations.testing.mercado_pago import (
        MercadoPagoDelivery as MercadoPagoDelivery,
    )
    from tempest_integrations.testing.mercado_pago import (
        build_mercado_pago_delivery as build_mercado_pago_delivery,
    )
    from tempest_integrations.testing.payment import (
        FakeCardProvider as FakeCardProvider,
    )
    from tempest_integrations.testing.payment import (
        FakePayoutProvider as FakePayoutProvider,
    )
    from tempest_integrations.testing.payment import FakePixProvider as FakePixProvider
    from tempest_integrations.testing.subscriptions import (
        FakeRevenueCatClient as FakeRevenueCatClient,
    )
    from tempest_integrations.testing.zap import FakeZapClient as FakeZapClient
    from tempest_integrations.testing.zap import ZapSentStatus as ZapSentStatus
    from tempest_integrations.testing.zap import ZapSentText as ZapSentText
    from tempest_integrations.testing.zap import make_zap_inbound as make_zap_inbound
    from tempest_integrations.testing.zap import make_zap_status as make_zap_status
    from tempest_integrations.testing.zap import sign_zap_webhook as sign_zap_webhook

_EXPORTS: dict[str, str] = {
    "ApifyActorCall": "apify",
    "FakeApifyClient": "apify",
    "FakeCardProvider": "payment",
    "FakeGmapsScraperClient": "gmaps_scraper",
    "FakeKeycloakServer": "keycloak",
    "FakeLinkedInClient": "linkedin",
    "FakeMercadoPagoOrdersAPI": "mercado_pago",
    "FakePayoutProvider": "payment",
    "FakePixProvider": "payment",
    "FakeRevenueCatClient": "subscriptions",
    "FakeZapClient": "zap",
    "KeycloakActionsEmail": "keycloak",
    "MercadoPagoDelivery": "mercado_pago",
    "PublishedLinkedInPost": "linkedin",
    "UploadedLinkedInImage": "linkedin",
    "ZapSentStatus": "zap",
    "ZapSentText": "zap",
    "build_mercado_pago_delivery": "mercado_pago",
    "make_zap_inbound": "zap",
    "make_zap_status": "zap",
    "sign_zap_webhook": "zap",
}
"""Public name to the fake module that defines it."""


if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        """Resolve a fake, or a module of fakes, on first access.

        Args:
            name (str): The attribute being looked up.

        Returns:
            Any: The requested fake or module.

        Raises:
            AttributeError: When this package has no such name.
        """
        from importlib import import_module

        module_name = _EXPORTS.get(name)
        if module_name is None:
            if name in set(_EXPORTS.values()):
                return import_module(f"{__name__}.{name}")
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        return getattr(import_module(f"{__name__}.{module_name}"), name)


def __dir__() -> list[str]:
    """List what this package exports.

    Returns:
        list[str]: Every fake name, sorted.
    """
    return sorted(_EXPORTS)


__all__: list[str] = [
    "ApifyActorCall",
    "FakeApifyClient",
    "FakeCardProvider",
    "FakeGmapsScraperClient",
    "FakeKeycloakServer",
    "FakeLinkedInClient",
    "FakeMercadoPagoOrdersAPI",
    "FakePayoutProvider",
    "FakePixProvider",
    "FakeRevenueCatClient",
    "FakeZapClient",
    "KeycloakActionsEmail",
    "MercadoPagoDelivery",
    "PublishedLinkedInPost",
    "UploadedLinkedInImage",
    "ZapSentStatus",
    "ZapSentText",
    "build_mercado_pago_delivery",
    "make_zap_inbound",
    "make_zap_status",
    "sign_zap_webhook",
]
