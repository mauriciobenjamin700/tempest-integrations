"""RevenueCat: in-app subscriptions from the App Store and Google Play.

.. code-block:: python

    from tempest_integrations.subscriptions.revenuecat import (
        normalize,
        parse_webhook,
        verify_authorization,
    )

    if verify_authorization(authorization_header, secret):
        snapshot = normalize(parse_webhook(body).event)

Five pieces, each written from RevenueCat's own documentation (the URL is in
every module docstring; nothing here was measured against a live account).
The router that records each event once lives in ``tempest-fastapi-sdk``, next
to its ``WebhookInbox``:

- **Webhook authentication** — :func:`verify_authorization` for the value typed
  in the dashboard, :func:`verify_signature` for HMAC signing. An empty secret
  refuses everything.
- **Typed models** of the webhook body and of the v1 customer info, with
  ``extra="allow"`` and ``subscriber_attributes`` kept out of ``model_dump``.
- **normalize** — one event in, one :class:`SubscriptionSnapshot` out,
  covering every documented event type and answering ``UNKNOWN`` for a new
  one instead of raising.
- **RevenueCatClient** — ``GET /v1/subscribers/{app_user_id}`` for
  reconciliation.
- **subscription_state** — that answer and an instant in, one
  :class:`SubscriptionState` out: active or not, until when, renewing or not.

What a state means for your product — which plan, how long a grace period
lasts, what a refund takes away — stays in your service.
"""

from __future__ import annotations

from tempest_integrations.subscriptions.revenuecat.client import (
    REVENUECAT_API_BASE_URL as REVENUECAT_API_BASE_URL,
)
from tempest_integrations.subscriptions.revenuecat.client import (
    RevenueCatClient as RevenueCatClient,
)
from tempest_integrations.subscriptions.revenuecat.client import (
    revenuecat_http_client as revenuecat_http_client,
)
from tempest_integrations.subscriptions.revenuecat.events import (
    RevenueCatEnvironmentEnum as RevenueCatEnvironmentEnum,
)
from tempest_integrations.subscriptions.revenuecat.events import (
    RevenueCatEventTypeEnum as RevenueCatEventTypeEnum,
)
from tempest_integrations.subscriptions.revenuecat.events import (
    RevenueCatPeriodTypeEnum as RevenueCatPeriodTypeEnum,
)
from tempest_integrations.subscriptions.revenuecat.events import (
    RevenueCatReasonEnum as RevenueCatReasonEnum,
)
from tempest_integrations.subscriptions.revenuecat.events import (
    RevenueCatStoreEnum as RevenueCatStoreEnum,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatCustomerInfo as RevenueCatCustomerInfo,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatEntitlement as RevenueCatEntitlement,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatEvent as RevenueCatEvent,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatExperiment as RevenueCatExperiment,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatSubscriber as RevenueCatSubscriber,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatSubscription as RevenueCatSubscription,
)
from tempest_integrations.subscriptions.revenuecat.schemas import (
    RevenueCatWebhook as RevenueCatWebhook,
)
from tempest_integrations.subscriptions.revenuecat.snapshot import (
    SubscriptionSnapshot as SubscriptionSnapshot,
)
from tempest_integrations.subscriptions.revenuecat.snapshot import (
    SubscriptionState as SubscriptionState,
)
from tempest_integrations.subscriptions.revenuecat.snapshot import (
    SubscriptionStatusEnum as SubscriptionStatusEnum,
)
from tempest_integrations.subscriptions.revenuecat.snapshot import (
    normalize as normalize,
)
from tempest_integrations.subscriptions.revenuecat.snapshot import (
    subscription_state as subscription_state,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    DEFAULT_SIGNATURE_TOLERANCE_SECONDS as DEFAULT_SIGNATURE_TOLERANCE_SECONDS,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    REVENUECAT_AUTHORIZATION_HEADER as REVENUECAT_AUTHORIZATION_HEADER,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    REVENUECAT_SIGNATURE_HEADER as REVENUECAT_SIGNATURE_HEADER,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    parse_signature_header as parse_signature_header,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    parse_webhook as parse_webhook,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    sign_payload as sign_payload,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    verify_authorization as verify_authorization,
)
from tempest_integrations.subscriptions.revenuecat.webhooks import (
    verify_signature as verify_signature,
)

__all__: list[str] = [
    "DEFAULT_SIGNATURE_TOLERANCE_SECONDS",
    "REVENUECAT_API_BASE_URL",
    "REVENUECAT_AUTHORIZATION_HEADER",
    "REVENUECAT_SIGNATURE_HEADER",
    "RevenueCatClient",
    "RevenueCatCustomerInfo",
    "RevenueCatEntitlement",
    "RevenueCatEnvironmentEnum",
    "RevenueCatEvent",
    "RevenueCatEventTypeEnum",
    "RevenueCatExperiment",
    "RevenueCatPeriodTypeEnum",
    "RevenueCatReasonEnum",
    "RevenueCatStoreEnum",
    "RevenueCatSubscriber",
    "RevenueCatSubscription",
    "RevenueCatWebhook",
    "SubscriptionSnapshot",
    "SubscriptionState",
    "SubscriptionStatusEnum",
    "normalize",
    "parse_signature_header",
    "parse_webhook",
    "revenuecat_http_client",
    "sign_payload",
    "subscription_state",
    "verify_authorization",
    "verify_signature",
]
