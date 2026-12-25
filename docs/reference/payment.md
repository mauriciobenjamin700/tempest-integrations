---
description: "Referência de API de tempest_integrations.payment, gerada das docstrings."
---

# tempest_integrations.payment

Gerada das docstrings (em inglês). Voltar ao [índice da referência](../reference.md).

## Os schemas gerados

Os schemas da OpenPix e do Mercado Pago são gerados do documento OpenAPI de cada
provedor. Eles não entram um a um nesta página: na versão 0.1.0,
`payment.openpix.schemas.__all__` tem 686 nomes e
`payment.mercado_pago.schemas.__all__`, 305. Importe pelo provedor:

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
