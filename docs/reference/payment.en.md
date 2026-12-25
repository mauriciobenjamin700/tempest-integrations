---
description: "API reference of tempest_integrations.payment, generated from the docstrings."
---

# tempest_integrations.payment

Generated from the docstrings. Back to the [reference index](../reference.md).

## The generated schemas

The OpenPix and Mercado Pago schemas are generated from each provider's OpenAPI
document. They are not listed one by one on this page: in version 0.1.0,
`payment.openpix.schemas.__all__` has 686 names and
`payment.mercado_pago.schemas.__all__` has 305. Import them from the provider:

```python
from tempest_integrations.payment.openpix import ChargePayload

print(ChargePayload.__name__)  # ChargePayload
```

## `tempest_integrations.payment.base`

::: tempest_integrations.payment.base

## `tempest_integrations.payment.routing`

::: tempest_integrations.payment.routing

## `tempest_integrations.payment.settlement`

::: tempest_integrations.payment.settlement

## `tempest_integrations.payment.adapters.mercado_pago`

::: tempest_integrations.payment.adapters.mercado_pago

## `tempest_integrations.payment.adapters.openpix`

::: tempest_integrations.payment.adapters.openpix

## `tempest_integrations.payment.mercado_pago.client`

::: tempest_integrations.payment.mercado_pago.client

## `tempest_integrations.payment.mercado_pago.environment`

::: tempest_integrations.payment.mercado_pago.environment

## `tempest_integrations.payment.mercado_pago.events`

::: tempest_integrations.payment.mercado_pago.events

## `tempest_integrations.payment.mercado_pago.money`

::: tempest_integrations.payment.mercado_pago.money

## `tempest_integrations.payment.mercado_pago.webhooks`

::: tempest_integrations.payment.mercado_pago.webhooks

## `tempest_integrations.payment.openpix.client`

::: tempest_integrations.payment.openpix.client

## `tempest_integrations.payment.openpix.environment`

::: tempest_integrations.payment.openpix.environment

## `tempest_integrations.payment.openpix.events`

::: tempest_integrations.payment.openpix.events

## `tempest_integrations.payment.openpix.money`

::: tempest_integrations.payment.openpix.money

## `tempest_integrations.payment.openpix.webhooks`

::: tempest_integrations.payment.openpix.webhooks

## `tempest_integrations.payment.stripe.client`

::: tempest_integrations.payment.stripe.client

## `tempest_integrations.payment.stripe.environment`

::: tempest_integrations.payment.stripe.environment

## `tempest_integrations.payment.stripe.events`

::: tempest_integrations.payment.stripe.events

## `tempest_integrations.payment.stripe.money`

::: tempest_integrations.payment.stripe.money

## `tempest_integrations.payment.stripe.schemas`

::: tempest_integrations.payment.stripe.schemas

## `tempest_integrations.payment.stripe.webhooks`

::: tempest_integrations.payment.stripe.webhooks

## `tempest_integrations.payment.mercado_pago.webhooks.MercadoPagoWebhookEvent`

::: tempest_integrations.payment.mercado_pago.webhooks.MercadoPagoWebhookEvent
    options:
      show_root_heading: false

## `tempest_integrations.payment.openpix.webhooks.OpenPixWebhookEvent`

::: tempest_integrations.payment.openpix.webhooks.OpenPixWebhookEvent
    options:
      show_root_heading: false
