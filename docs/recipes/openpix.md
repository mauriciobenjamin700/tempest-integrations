---
description: "Cobre Pix pela OpenPix (Woovi) sem framework: cliente gerado, criação de cobrança, verificação da assinatura do webhook e leitura do evento."
---

# OpenPix

A OpenPix (Woovi) é um provedor de Pix. O pacote traz o cliente completo da API dela, gerado do documento OpenAPI, e a verificação do webhook.

A verificação da assinatura usa `cryptography`, que vem no extra `openpix`:

```bash
uv add "tempest-integrations[openpix]"
```

## Criar uma cobrança

O `OpenPixClient` recebe um `HTTPClient` já configurado: a URL do ambiente e o AppID no header `Authorization`.

O exemplo usa `httpx.MockTransport` no lugar da rede. Para chamar a OpenPix de verdade, remova o `transport`.

```python
import asyncio

import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.payment.openpix import (
    ChargePayload,
    OpenPixClient,
    OpenPixEnvironmentEnum,
)


def answer(request: httpx.Request) -> httpx.Response:
    """Play the provider for one request."""
    print(request.method, request.url.path)  # POST /api/v1/charge
    print(request.url.params["return_existing"])  # true
    return httpx.Response(
        200,
        json={
            "charge": {
                "correlationID": "order-1042",
                "value": 1990,
                "status": "ACTIVE",
                "brCode": "000201-example",
            }
        },
    )


async def main() -> None:
    """Run the example."""
    async with HTTPClient(
        base_url=OpenPixEnvironmentEnum.SANDBOX.base_url,
        default_headers={"Authorization": "<AppID>"},
        transport=httpx.MockTransport(answer),
    ) as http:
        client = OpenPixClient(http)
        created = await client.create_charge(
            body=ChargePayload(correlation_id="order-1042", value=1990),
            return_existing=True,
        )
    assert created.charge is not None
    print(created.charge.status, created.charge.value)  # ACTIVE 1990
    print(created.charge.br_code)  # 000201-example


asyncio.run(main())
```

- `value` é em **centavos**, num `int`.
- `correlation_id` é o seu identificador da cobrança.
- `return_existing=True` manda `?return_existing=true`. A especificação descreve o parâmetro como o que torna a criação idempotente por `correlationID`. O pacote testa o request que sai; a repetição contra o sandbox não foi medida.

`OpenPixEnvironmentEnum` tem `SANDBOX` e `PRODUCTION`. São domínios diferentes, por isso vivem num enum.

## Dinheiro

```python
from decimal import Decimal

from tempest_integrations.payment.openpix import (
    cents_to_reais,
    reais_to_cents,
    to_cents,
)

print(reais_to_cents("19.90"))  # 1990
print(cents_to_reais(1990) == Decimal("19.90"))  # True
print(to_cents(1990.0))  # 1990
```

`to_cents` estreita um valor que **já** está em centavos, e recusa fração. `reais_to_cents` converte reais.

## Verificar o webhook

A OpenPix assina o **corpo cru** com RSA e manda a assinatura em base64 no header `x-webhook-signature` (`OPENPIX_WEBHOOK_SIGNATURE_HEADER`). Sem argumento, `webhook_verifier()` usa a chave pública que a OpenPix publica.

Para rodar aqui sem a chave privada deles, o exemplo gera um par próprio e passa `public_key_pem`:

```python
import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from tempest_integrations.payment.openpix import parse_event, webhook_verifier

private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public_pem: bytes = private_key.public_key().public_bytes(
    serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo,
)
body: bytes = (
    b'{"event": "OPENPIX:CHARGE_COMPLETED",'
    b' "charge": {"correlationID": "order-1042", "value": 1990,'
    b' "status": "COMPLETED"}}'
)
signature: str = base64.b64encode(
    private_key.sign(body, padding.PKCS1v15(), hashes.SHA256())
).decode()

verifier = webhook_verifier(public_key_pem=public_pem)
print(verifier.verify(body, signature))  # True
print(verifier.verify(body + b" ", signature))  # False
print(verifier.verify(body, None))  # False

delivery = parse_event(body)
print(delivery.event_name)  # OPENPIX:CHARGE_COMPLETED
print(delivery.payload["charge"]["correlationID"])  # order-1042
```

Verifique sempre os bytes recebidos. Reserializar o JSON muda os bytes e a assinatura deixa de bater. Header ausente (`None`, o que `headers.get` devolve) é `False`.

`parse_event` só decodifica: chame-o **depois** de `verify`. Um nome de evento desconhecido não falha. Ele fica em `event_name`, e `event` vem `None`.

!!! warning "A assinatura não autoriza liberar o pedido"
    A chave publicada pela OpenPix é RSA-1024, e a assinatura não carrega horário.
    Antes de liberar, releia a cobrança com `confirm_pix_payment`, em [Pix com vários provedores](pix-providers.md).

## Ler o evento

Para não espalhar os nomes da OpenPix pelo serviço, traduza o evento para o contrato comum:

```python
import httpx
from tempest_common.http import HTTPClient
from tempest_integrations.payment.adapters import OpenPixPixProvider
from tempest_integrations.payment.openpix import OpenPixClient, parse_event

body: bytes = (
    b'{"event": "OPENPIX:CHARGE_COMPLETED",'
    b' "charge": {"correlationID": "order-1042", "value": 1990,'
    b' "status": "COMPLETED"}}'
)
provider = OpenPixPixProvider(
    OpenPixClient(
        HTTPClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    )
)
event = provider.parse_webhook(parse_event(body))

print(event.type)  # charge_paid
assert event.charge is not None
print(event.charge.status, event.charge.amount_cents)  # paid 1990
print(event.charge.reference)  # order-1042
```

`parse_webhook` recusa um `dict` cru: ele só aceita o que `parse_event` devolveu.

Uma liquidação com `pix.value` abaixo do valor da cobrança vira `unknown`, no evento e na cobrança.

A rota HTTP do webhook não faz parte deste pacote. O router e a `Depends` de FastAPI estão na [receita do `tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/openpix/).

## De onde vem o cliente

`client.py` e `schemas.py` são gerados de `vendor/openpix-openapi.json`. A origem é a constante `SPEC_URL` de `scripts/regen_openpix.py`: `https://api.woovi.com/api/openapi.json`. Na versão 0.1.0 são 125 operações.

```bash
make openpix-fetch
make openpix-regen
```

`openpix-fetch` baixa o documento e regenera. `openpix-regen` regenera sem rede. `make openpix-diff` compara o documento guardado com o publicado.

## Recapitulando

- `OpenPixClient` sobre um `HTTPClient` com o AppID; valores em centavos.
- Verifique o corpo cru antes de `parse_event`.
- `OpenPixPixProvider.parse_webhook` traduz o evento para o contrato comum.
- Releia a cobrança antes de liberar o pedido.
