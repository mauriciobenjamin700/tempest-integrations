# PROVENANCE.md — de onde vem cada documento vendorizado

Cada arquivo deste diretório é a fonte de onde código publicado é gerado, ou de
onde um valor escrito à mão foi copiado. Nenhum entra na wheel. "De onde ele
veio" é parte do contrato, e é o que este arquivo registra.

**Regra:** todo refresh de um arquivo de `vendor/` atualiza a linha
correspondente aqui **no mesmo commit** — URL, data, sha256, contagens. O
`tests/test_vendor_provenance_guard.py` compara o inventário com os arquivos,
as contagens com os documentos e os caminhos citados com o repositório.

As medições daqui são anteriores à 0.1.0 e foram feitas no
`tempest-fastapi-sdk`, de onde este código veio.

## Por que o hash existe

Os overlays (`scripts/openpix_overlay.py`, `scripts/mercadopago_overlay.py`)
partem de uma promessa: o documento vendorizado continua byte a byte o que o
provedor publica, e tudo que a gente sabe que ele erra vive fora dele. Isso
torna o refresh um diff só do que **eles** mudaram.

Sem o digest, nada sustenta a promessa. Medido em 2026-08-28, antes de ele
existir: o documento da OpenPix estava atrás do publicado por uma minor inteira
de OpenAPI (3.0.3 contra 3.1.0), 24 operações e 45 campos que a Woovi já tinha
retipado, e nenhum teste acusava. Hoje, editar um documento à mão quebra a
suíte. Evidência completa em [`openpix-evidence.md`](openpix-evidence.md).

## Inventário

| Arquivo | Origem | Obtido em | sha256 (12) | Bytes |
| --- | --- | --- | --- | --- |
| `openpix-openapi.json` | `https://api.woovi.com/api/openapi.json` | 2026-08-28 | `9b14fb33627f` | 1.318.389 |
| `mercadopago-openapi.yaml` | `https://raw.githubusercontent.com/mercadopago/openapi/main/spec3.yaml` | 2026-08-30 | `893ec14bfd91` | 260.935 |
| `stripe-api-facts.yaml` | extraído de `https://raw.githubusercontent.com/stripe/openapi/master/openapi/spec3.yaml` | 2026-08-16 | `171c35ef4e09` | 7.965 |
| `revenuecat-webhooks.md` | `https://www.revenuecat.com/docs/integrations/webhooks.md` | 2026-10-15 | `6afa1311aae8` | 12.570 |
| `revenuecat-webhook-event-types.md` | `https://www.revenuecat.com/docs/integrations/webhooks/event-types-and-fields.md` | 2026-10-15 | `e34cfe97441a` | 50.707 |
| `revenuecat-webhook-sample-events.md` | `https://www.revenuecat.com/docs/integrations/webhooks/sample-events.md` | 2026-10-15 | `4c08ea30c7a1` | 27.741 |
| `zap-openapi.yaml` | documento do gateway zap-api, commit `035ca77` | 2026-12-30 | `7ebac762210d` | 113.820 |
| `zap-asyncapi.yaml` | `/asyncapi.json` do mesmo gateway | 2026-12-30 | `e1d742aa7dda` | 8.530 |

A data da Stripe é a do commit que trouxe o arquivo: a hora do download não foi
registrada. Os dois documentos do zap foram gerados do código do gateway
(`buildOpenApiDocument()` e `buildAsyncApiDocument()`), sem subir o serviço.

## `openpix-openapi.json`

| Campo | Valor |
| --- | --- |
| `openapi` | `3.1.0` |
| `info.title` | `Woovi` |
| `info.version` | `1.0.0` (a Woovi nunca bumpa este campo — não serve para datar) |
| Operações | 125 |
| Schemas em `components` | 153 |
| sha256 | `9b14fb33627f68424fd220298019703b897233c5b301c44b81cd4f0a3f83eb5e` |
| Gera | `tempest_integrations/payment/openpix/{schemas,client}.py` |
| Refresh | `make openpix-fetch` (rede, regrava e regenera) · `make openpix-regen` (offline) · `make openpix-diff` (relatório contra o publicado) |

Guardado **como o provedor serve**: JSON, sem reformatação. Reserializar para
YAML faria o digest descrever o nosso formatador em vez dos bytes deles, e a
afirmação "byte a byte" voltaria a ser inverificável.

**Origem.** A URL acima foi localizada em 2026-08-28 no botão "Download
OpenAPI specification" da página Redoc que a Woovi publica em
<https://developers.woovi.com/en/api-redoc>. As duas páginas de
documentação que o usuário enxerga —
<https://developers.woovi.com/api> e o API Explorer em
<https://developers.woovi.com/en/docs/apis/api-explorer> — renderizam esse
mesmo documento. Não são fonte comparável por scraping: são SPA, e o texto
que sai delas por leitura de HTML diverge dos caminhos reais (a leitura
automática devolveu `/api/v1/pixKey`, `/api/v1/subscription` e
`/api/v1/pixQrCode`, que não existem no documento; os reais são
`/api/v1/pix-keys`, `/api/v1/subscriptions` e `/api/v1/qrcode-static`).
**Compare sempre contra o `openapi.json`, nunca contra a página.**

A resposta não traz `Last-Modified` nem `ETag`, então a data de obtenção e
o digest são toda a procedência que existe — por isso os dois ficam
registrados aqui e em `SPEC_SHA256`, no `scripts/regen_openpix.py`.

A origem recusa o `User-Agent` default do urllib: medido 2026-08-28,
`Python-urllib/3.11` recebe `HTTP 403` e a mesma URL sob curl recebe `200`.
`fetch_spec` manda um `User-Agent` próprio por causa disso.

## `mercadopago-openapi.yaml`

| Campo | Valor |
| --- | --- |
| `openapi` | `3.1.0` |
| `info.title` | `MercadoPago API` |
| `info.version` | `1.0.0` |
| `servers` | `https://api.mercadopago.com` (Production) |
| Paths | 109 |
| Operações | 143 |
| Schemas em `components` | 99 |
| sha256 | `893ec14bfd912dd377626fa0b4a4e9896afc2fbfb8f67fd6293502d39d0f6d46` |
| Gera | `tempest_integrations/payment/mercado_pago/{schemas,client}.py` |
| Overlay | 2 caminhos corrigidos, 7 operações acrescentadas, 3 removidas por não terem rota e 15 removidas por descontinuação do provedor |
| Marcadas na docstring | 23 sem segunda fonte e 4 que a API não roteia |
| Refresh | `make mercadopago-fetch` (rede, rebaixa do provedor) · `make mercadopago-regen` (offline) · `make mercadopago-diff` (rede, compara com o SDK oficial) |
| Autoridade em conflito | `mercadopago` 3.5.0 (PyPI), fixado em `OFFICIAL_SDK_CALLS` |

As 15 descontinuadas são as 8 da Payments API (`/v1/payments`), que o provedor
trocou pela API de Orders, e 7 de QR presencial que o documento marca como
`deprecated`. O overlay vive em `scripts/mercadopago_overlay.py`.

`github.com/mercadopago/openapi` (Apache-2.0, público, criado 2026-05-20) é o
repositório de especificação do próprio provedor. O arquivo vendorizado é o
`spec3.yaml` da raiz, byte a byte. Medido em 2026-08-30:

```text
vendorizado        260935 bytes  sha256 893ec14bfd912dd3…
commit 73bc0e49    260935 bytes  sha256 893ec14bfd912dd3…
main (2026-08-30)  260935 bytes  sha256 893ec14bfd912dd3…
```

O repositório publica outras variantes. Medido no mesmo commit:

| Arquivo | Bytes | Paths | Operações |
| --- | --- | --- | --- |
| `spec3.yaml` (vendorizado) | 260.935 | 109 | 143 |
| `spec3.reference.yaml` | 423.740 | 108 | 142 |
| `spec3.sdk.yaml` | 243.874 | 108 | 142 |

A raiz é a vendorizada por ser o superconjunto — a operação a mais é
`PUT /checkout/preferences/{id}/expire` — e por ser a que o README deles
descreve como *"fully self-contained"*.

Rebaixar responde "o documento mudou?", mas **não** responde "toda operação
existe?": o documento omite sete operações que o SDK oficial do provedor chama,
e traz rotas que a API não roteia. Por isso há uma segunda opinião:

```bash
make mercadopago-diff
```

O alvo baixa o sdist do `mercadopago` no PyPI, extrai as URLs com `ast`, relata
a diferença nas duas direções e cruza o resultado com a anotação
`x-mp-sdk-coverage` do `spec3.sdk.yaml`. Evidência, sondas e o que ficou
**sem** correção: [`mercadopago-evidence.md`](mercadopago-evidence.md).

**O que continua aberto:**

- As 23 operações sem segunda fonte (seções 8.2 e 9.8 da evidência).
- A forma da resposta das cinco operações de `/v1/advanced_payments` que
  devolvem `dict[str, Any]`. As credenciais usadas recebem `403` antes do
  roteamento (seções 9.7 e 10.1).

## `stripe-api-facts.yaml`

Não é uma especificação: é o **extrato** que `scripts/regen_stripe.py`
produz da spec da Stripe — versão da API fixada, base URL e a lista de
tipos de evento. O documento inteiro não é guardado, porque só esses três fatos
são usados.

| Campo | Valor |
| --- | --- |
| `api_version` | `2026-07-29.dahlia` |
| sha256 | `171c35ef4e09e7ad88694aeb1bc298db02f3dc4678c2391124a1f53e1a856200` |
| Gera | `tempest_integrations/payment/stripe/events.py` |
| Refresh | `make stripe-fetch` (rede) e depois `make stripe-regen` |

O digest é do extrato, não dos bytes que a Stripe serve.

## `revenuecat-*.md`

Três páginas da documentação de webhooks do RevenueCat, na versão Markdown
que o próprio site serve ao acrescentar `.md` à URL (o `llms.txt` deles
anuncia esse formato). Guardadas como servidas, sem reformatação. Não geram
código: são a fonte dos valores escritos à mão em
`tempest_integrations/subscriptions/revenuecat/events.py`, e
`tests/integrations/subscriptions/revenuecat/test_vendored_docs.py` fixa o
sha256 de cada uma, compara `RevenueCatEventTypeEnum` e
`RevenueCatReasonEnum` com as listas da página e parseia os 20 exemplos de
`sample-events`.

Por que não há OpenAPI aqui: o documento que a referência v1 linka
(`https://www.revenuecat.com/docs/redocusaurus/openapi-v1.yaml`, baixado em
2026-10-15, 4.157 bytes) declara `paths: {}` — nenhuma operação para gerar.

Refresh: `curl -sL <url> -o vendor/<arquivo>` para cada linha do inventário,
atualizar a tabela e o `PINNED_SHA256` do teste, e consertar o que falhar.

## `zap-openapi.yaml`

| Campo | Valor |
| --- | --- |
| `openapi` | `3.0.0` |
| `info.title` | `zap-api` |
| `info.version` | `1.0.0` |
| Operações | 35 |
| Schemas em `components` | 38 |
| sha256 | `7ebac762210d416428c17aebc88c049069dc95c78adede76370000b2ce5ff229` |
| Gera | `tempest_integrations/messaging/zap/{schemas,client}.py` |
| Refresh | `make zap-fetch` (gateway rodando) · `make zap-regen` (offline) |

A zap-api é o gateway de WhatsApp da casa, e não há URL pública para o
documento dela: ele sai de um gateway rodando, por padrão em
`http://127.0.0.1:3000/openapi.json`. `ZAP_OPENAPI_URL` troca o endereço. Por
isso **o arquivo vendorizado é a autoridade**: quem está de fora não tem como
rebaixá-lo.

O gateway serve JSON, e o `scripts/regen_zap.py` guarda em YAML para o refresh
mostrar um diff legível. O digest é do YAML que o script escreveu, não da
resposta do gateway.

## `zap-asyncapi.yaml`

| Campo | Valor |
| --- | --- |
| `asyncapi` | `3.0.0` |
| `info.title` | `zap-api WebSocket` |
| `info.version` | `1.0.0` |
| sha256 | `e1d742aa7dda65fbbe9c2faeadec7b023df4545df942c26e0510a28501c48e8f` |
| Gera | `tempest_integrations/messaging/zap_ws/{schemas,stream}.py` |
| Refresh | `make zap-ws-fetch` (gateway rodando) · `make zap-ws-regen` (offline) |

A metade do gateway que o OpenAPI não descreve: a conexão WebSocket. Vem do
mesmo gateway, por padrão em `http://127.0.0.1:3000/asyncapi.json`, e
`ZAP_ASYNCAPI_URL` troca o endereço. Vale o mesmo do documento anterior sobre
autoridade e digest.
