---
description: "Um contrato de Pix para OpenPix e Mercado Pago: PixProvider, adapters, rollout entre provedores, baixa conferida, estorno e FakePixProvider."
---

# Pix com vários provedores

OpenPix e Mercado Pago nomeiam estados, valores e identificadores de jeitos diferentes. Se o serviço lê esses nomes, trocar de provedor reescreve o serviço. O contrato `PixProvider` evita isso.

## O contrato

`FakePixProvider` implementa o contrato em memória. É o menor jeito de vê-lo:

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest, PixProvider
from tempest_integrations.testing import FakePixProvider


async def open_charge(provider: PixProvider) -> None:
    """Open one charge at whichever provider is given."""
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1042")
    )
    print(charge.provider, charge.status)  # fake pending
    print(charge.provider_charge_id)  # fake-1


asyncio.run(open_charge(FakePixProvider()))
```

`open_charge` recebe `PixProvider`, não uma classe concreta. É isso que o torna portável.

`PixProvider` é um `Protocol`: um atributo (`provider_name`) e quatro métodos (`create_pix_charge`, `get_pix_charge`, `cancel_pix_charge`, `parse_webhook`). Nada é herdado.

- Entra `PixChargeRequest`: `amount_cents` (`int`), `reference` (seu identificador), `description`, `expires_in`, `payer`.
- Sai `PixCharge`: `provider_charge_id` (guarde-o), `status` (`PaymentStatusEnum`), `provider_status` (cru), `br_code`, `raw`.

O QR vem em `qr_code_image_url` (OpenPix) ou `qr_code_base64` (Mercado Pago). Leia o que existir.

## Os adapters

A escolha do provedor fica num lugar só:

```python
from tempest_common.http import HTTPClient
from tempest_integrations.payment import PixProvider
from tempest_integrations.payment.adapters import (
    MercadoPagoPixProvider,
    OpenPixPixProvider,
)
from tempest_integrations.payment.mercado_pago import DEFAULT_BASE_URL
from tempest_integrations.payment.openpix import OpenPixClient, OpenPixEnvironmentEnum


def build(name: str, credential: str) -> PixProvider:
    """Build the configured provider."""
    if name == "openpix":
        http = HTTPClient(
            base_url=OpenPixEnvironmentEnum.SANDBOX.base_url,
            default_headers={"Authorization": credential},
        )
        return OpenPixPixProvider(OpenPixClient(http))
    http = HTTPClient(
        base_url=DEFAULT_BASE_URL,
        default_headers={"Authorization": f"Bearer {credential}"},
    )
    return MercadoPagoPixProvider(http)


print(build("openpix", "<AppID>").provider_name)  # openpix
print(build("mercado_pago", "<access token>").provider_name)  # mercado_pago
```

Os dois adapters enviam a `reference` como chave de idempotência da criação. Os detalhes de cada um estão em [OpenPix](openpix.md) e [Mercado Pago](mercado-pago.md).

!!! note "O cancelamento na OpenPix devolve pouco"
    A OpenPix responde o cancelamento só com id e status. O `PixCharge` volta com
    `reference` vazia e `amount_cents` zero. Guarde esses dados do seu lado.

## Trocar de provedor aos poucos

`PixProviderRouter` manda uma porcentagem das cobranças **novas** para o candidato:

```python
import asyncio

from tempest_integrations.payment import PixChargeRequest
from tempest_integrations.payment.routing import PixProviderRouter
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    old = FakePixProvider(provider_name="old")
    new = FakePixProvider(provider_name="new")
    router = PixProviderRouter(
        [old, new], primary="old", candidate="new", candidate_percent=30
    )
    for reference in ("order-1", "order-11"):
        charge = await router.create_pix_charge(
            PixChargeRequest(amount_cents=1990, reference=reference)
        )
        print(reference, router.bucket(reference), charge.provider)

    router.candidate_percent = 0
    stored = new.charges["new-1"]
    read = await router.get_pix_charge(stored.provider, stored.provider_charge_id)
    print(read.provider, read.reference)


asyncio.run(main())
```

```text
order-1 96 old
order-11 19 new
new order-11
```

A escolha vem de um hash SHA-256 da `reference`: o mesmo pedido cai sempre no mesmo lado. O número é a fatia, de 0 a 99; abaixo de `candidate_percent`, vai para o candidato.

Leitura, cancelamento e estorno seguem o **provedor gravado** na cobrança, não a porcentagem. Por isso `candidate_percent=0` para as cobranças novas e ainda lê as antigas. Grave `provider` junto com `provider_charge_id`, e mantenha o provedor registrado enquanto houver cobrança aberta.

## Tentar outro provedor quando um falha

Com `fallbacks`, a cobrança que falha no provedor escolhido vai para o próximo da lista. Isso só acontece quando a falha prova que nada foi criado, porque duas cobranças abertas para o mesmo pedido podem ser pagas:

```python
import asyncio

from tempest_integrations.errors import (
    PixCreateUnavailableError,
    PixCreateUncertainError,
)
from tempest_integrations.payment import PixChargeRequest, PixProviderRouter
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    first = FakePixProvider(provider_name="mercado_pago")
    second = FakePixProvider(provider_name="openpix")
    router = PixProviderRouter(
        [first, second], primary="mercado_pago", fallbacks=["openpix"]
    )

    first.fail_next(PixCreateUnavailableError.build("mercado_pago", "order-1"))
    charge = await router.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1")
    )
    print(charge.provider)  # openpix

    request = PixChargeRequest(amount_cents=1990, reference="order-2")
    first.fail_after_next_create(TimeoutError())
    try:
        await router.create_pix_charge(request)
    except PixCreateUncertainError as error:
        print(error.provider, error.reference)  # mercado_pago order-2
        same = router.provider_for(error.provider)
        found = await same.create_pix_charge(request)
        print(found.provider_charge_id)  # mercado_pago-1


asyncio.run(main())
```

No `order-2` a cobrança nasceu e a resposta se perdeu. O router não tenta o próximo. Repita a criação **no mesmo provedor**, com o mesmo pedido: a `reference` faz ele devolver a cobrança que existe.

| Falha | Erro | O router |
| --- | --- | --- |
| Sem conexão: `ConnectError`, `ConnectTimeout`, `PoolTimeout`, `ProxyError`, circuito aberto | `PixCreateUnavailableError` | tenta o próximo |
| 401, 402, 403, 404, 405, 406, 410, 411, 414, 415, 431 | `PixCreateRejectedError` | tenta o próximo |
| 400, 413, 422; `reference` já usada com outros dados no Mercado Pago | `PixCreateInvalidError` | para: o dado está errado |
| `ReadTimeout`, conexão cortada depois do envio, 3xx, 408, 409, 423, 425, 429, 5xx, resposta ilegível, qualquer outra exceção | `PixCreateUncertainError` | para: a cobrança pode existir |

- Se todos falham sem criar nada, sobe `PixCreateExhaustedError`. Em `failures` está o erro de cada provedor, e o `__cause__` de cada um é a exceção original.
- As novas tentativas do `HTTPClient` continuam valendo em cada provedor. Uma tentativa incerta deixa a criação toda incerta.
- O fallback vem depois da escolha por porcentagem. O provedor já tentado é pulado.
- Sem `fallbacks`, sobe a exceção original do provedor, como antes.
- Um provedor seu entra no fallback se o `create_pix_charge` dele levantar esses erros. Qualquer outra exceção conta como incerta.

`fallback_on_uncertain=True` tenta o próximo também na falha incerta. O cliente pode ficar com duas cobranças pagáveis. A que volta traz em `maybe_open_at` os provedores onde pode haver outra. Para fechá-la, repita a criação naquele provedor e cancele a cobrança que ele devolver.

!!! warning "Grave a cobrança antes de tudo"
    Chamar o router de novo para a mesma `reference` recomeça no provedor escolhido. Se a primeira chamada criou no fallback, a segunda pode abrir outra cobrança.

## Baixa: confira antes de liberar

Um webhook é um aviso. Quem autoriza liberar o pedido é o provedor respondendo agora:

```python
import asyncio

from tempest_integrations.payment import PaymentStatusEnum, PixChargeRequest
from tempest_integrations.payment.settlement import confirm_pix_payment
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    provider = FakePixProvider()
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1042")
    )
    charge_id = charge.provider_charge_id

    before = await confirm_pix_payment(
        provider, charge_id, reference="order-1042", amount_cents=1990
    )
    print(before.outcome, before.paid)  # not_paid False

    provider.advance(charge_id, PaymentStatusEnum.PAID)
    after = await confirm_pix_payment(
        provider, charge_id, reference="order-1042", amount_cents=1990
    )
    print(after.outcome, after.paid)  # paid True

    other = await confirm_pix_payment(
        provider, charge_id, reference="order-1042", amount_cents=2990
    )
    print(other.outcome)  # amount_mismatch


asyncio.run(main())
```

`confirm_pix_payment` relê a cobrança e confere, nesta ordem, referência, estado e valor. Passe o `charge_id` que **você** gravou, não o que veio na entrega.

Se `get_pix_charge` levantar, a exceção sobe. Sem resposta não é "não pago".

A função não grava nada. Marcar o pedido como liberado uma única vez é trabalho do seu banco.

## Estorno

Os dois adapters e o dublê também são `PixRefundProvider`:

```python
import asyncio

from tempest_integrations.errors import PixRefundExceedsBalanceError
from tempest_integrations.payment import PaymentStatusEnum, PixChargeRequest
from tempest_integrations.testing import FakePixProvider


async def main() -> None:
    """Run the example."""
    provider = FakePixProvider()
    charge = await provider.create_pix_charge(
        PixChargeRequest(amount_cents=1990, reference="order-1042")
    )
    charge_id = charge.provider_charge_id
    provider.advance(charge_id, PaymentStatusEnum.PAID)

    provider.fail_after_next_refund(TimeoutError())
    try:
        await provider.refund_pix_charge(charge_id, 500, refund_reference="ticket-7")
    except TimeoutError:
        print("lost answer")  # lost answer

    retried = await provider.refund_pix_charge(
        charge_id, 500, refund_reference="ticket-7"
    )
    print(retried.status, retried.refunded_cents)  # completed 500

    try:
        await provider.refund_pix_charge(charge_id, 5000, refund_reference="ticket-8")
    except PixRefundExceedsBalanceError as error:
        print(error.code)  # PIX_REFUND_EXCEEDS_BALANCE


asyncio.run(main())
```

- `refund_reference` é a chave de idempotência: repetir devolve o estorno que já existe.
- `amount_cents=None` estorna o que resta.
- Mais do que resta levanta `PixRefundExceedsBalanceError`. A mesma referência com outro valor levanta `PixRefundReferenceConflictError`.

O router de FastAPI, os modelos de pedido e a tabela são assunto do serviço: veja o [SDK](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/pix-protocol/).

## Recapitulando

- O serviço depende de `PixProvider`; o adapter é escolhido num lugar só.
- `PixProviderRouter` migra por porcentagem e lê onde a cobrança nasceu.
- `fallbacks` tenta outro provedor só quando nada foi criado no anterior.
- `confirm_pix_payment` antes de liberar qualquer pedido.
- `FakePixProvider` testa o fluxo sem rede.
