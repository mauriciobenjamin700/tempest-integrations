# Changelog

Todas as mudanças relevantes deste pacote. O formato segue o
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o versionamento,
o [SemVer](https://semver.org/lang/pt-BR/).

## [Unreleased]

## [0.7.0] — 2027-01-01

### Adicionado

- `social.instagram` (#5): publica foto, Reel, carrossel e Story numa conta
  profissional. `InstagramClient` espera o Instagram processar a mídia e, se o
  prazo acabar, devolve o `container_id` para retomar. `InstagramOAuthClient` faz
  o Instagram Login e renova o token de 60 dias; o token e o segredo do app, que
  esses endpoints exigem na URL, saem mascarados no log do `httpx`
  (`tests/integrations/social/test_instagram.py`).
- `errors`: `InstagramApiError` e as subclasses `Unauthorized`, `Forbidden`,
  `RateLimit` e `MediaProcessing`, sem o texto da Meta, que pode citar o token.
- `testing`: `FakeInstagramClient` e `PublishedInstagramMedia`.

### Corrigido

- `payment.base._EnumSafeSchema` volta a existir. A 0.5.0 mudou o nome de lugar
  sem apelido, e o `tempest-fastapi-sdk` até a 1.21.0 o importa: com a 0.5.0 ou a
  0.6.0 instalada, `import tempest_fastapi_sdk.integrations.payment` falhava com
  `ImportError` (`tests/test_sdk_private_names_guard.py`).

## [0.6.0] — 2026-12-30

### Adicionado

- `messaging.zap`: **localização**. `ZapClient.send_location` com
  `SendLocationRequest` manda um ponto no mapa; `MessageLocation` chega em
  `ZapInboundMessage.location`, no histórico e nas mensagens de grupo, e
  `ZapOutboundKindEnum.LOCATION` nomeia o envio nos estados.
- `messaging.zap_ws`: `location` na mensagem do stream, `None` num gateway
  anterior ao campo.
- `messaging.whatsapp`: `ZapWhatsAppProvider`, o contrato `WhatsAppProvider`
  sobre a zap-api, com todas as `capabilities`. É o único adapter em que a
  `idempotency_key` vale.
- `testing`: `FakeZapClient.send_location`, `ZapSentLocation` e o argumento
  `location` de `make_zap_inbound`.

## [0.5.0] — 2026-12-30

### Adicionado

- `messaging.whatsapp`: contrato `WhatsAppProvider` para um número de WhatsApp,
  com os schemas `WhatsAppInboundMessage`, `WhatsAppMedia`, `WhatsAppLocation`,
  `WhatsAppSendResult` e `WhatsAppConnectionStatus`, e `capabilities` para o
  que cada provedor faz.
- `messaging.whatsapp.adapters`: `EvolutionWhatsAppProvider` (Evolution API) e
  `CloudApiWhatsAppProvider` (Cloud API da Meta, com `verify_subscription` para
  o handshake do webhook).
- No contrato, o destinatário só aceita dígitos, `+`, `-`, parênteses e
  espaços: um JID (`...@g.us`, `...@lid`) ou texto com letras levanta
  `WhatsAppInvalidRecipientError`. Um tipo de mensagem não reconhecido, o
  `unsupported` da Cloud API incluído, chega como `UNKNOWN`.
- Os erros `WhatsAppError`, `WhatsAppSendError`, `WhatsAppOutsideWindowError`,
  `WhatsAppRequestError`, `WhatsAppUnsupportedError`,
  `WhatsAppInvalidRecipientError`, `WhatsAppWebhookSignatureError` e
  `WhatsAppMediaUnavailableError`.
- `testing.whatsapp`: `FakeWhatsAppProvider`, `FakeSentMessage`,
  `make_whatsapp_inbound`, `make_evolution_webhook`, `make_cloud_api_webhook` e
  `sign_cloud_api_webhook`.
- Receita "WhatsApp com vários provedores".

### Alterado

- `tempest_integrations.errors` passa a ser um pacote; o caminho de import não
  muda.
- Os helpers privados `payment.base._EnumSafeSchema` e
  `payment.adapters._pix_create.single_attempt` mudaram de lugar (internos, sem
  alias).

## [0.4.0] — 2026-12-26

### Adicionado

- `messaging.zap`: envio para **grupo** (`chat`, o JID `...@g.us`), publicação
  no **status** (`send_status`) e **prévia de link** (`link_preview` no
  `SendTextRequest` e no `SendStatusRequest`). O `to` das requisições de envio
  deixa de ser obrigatório: mande `to` ou `chat`
  (mauriciobenjamin700/tempest-fastapi-sdk#816).
- `messaging.zap`: leitura de grupos com `list_groups`, `get_group`,
  `list_group_messages`, `list_group_senders`, `list_group_changes` e
  `request_group_history`.
- `ZapInboundMessage` ganha `session`, `chat_type`, `participant` e
  `participant_number`, com `ZapChatTypeEnum`. Os quatro são `None` num gateway
  que ainda não os envia. `ZapOutboundKindEnum` ganha `STATUS`.
- `messaging.zap_ws`: os mesmos quatro campos e o `push_name` no payload de
  `ServerMessageFrame`, opcionais pelo mesmo motivo.
- `FakeZapClient.send_status`, `FakeZapClient.statuses` e `ZapSentStatus`. O
  `make_zap_inbound` aceita os campos de grupo.

### Alterado

- `FakeZapClient.send_text` responde `400` quando o corpo traz `to` e `chat`, ou
  nenhum dos dois, como o gateway. `ZapSentText.to` guarda o que foi usado.

### Corrigido

- `KycValidationResult.NONE` e `KycValidationRiskLevel.NONE_2`, em
  `payment.openpix`, saem: valiam a string `"None"`, que a API não envia. O
  `null` que a especificação lista entre os valores deixa o campo anulável.

## [0.3.0] — 2026-12-25

### Adicionado

- `identity.keycloak`: `KeycloakAdminClient`, cliente administrativo do
  Keycloak. Cria, lê e apaga contas, sincroniza roles de realm, altera
  atributos sem perder os outros e envia o e-mail de ações obrigatórias.
  `provisioned_user` apaga a conta quando o bloco falha ou é cancelado
  (mauriciobenjamin700/tempest-fastapi-sdk#1280).
- Os erros `KeycloakError`, `KeycloakUnavailableError`, `KeycloakRefusedError`,
  `KeycloakNotFoundError`, `KeycloakConflictError`, `KeycloakAuthError` e
  `KeycloakAttributesIgnoredError`, em `identity.keycloak`. `maybe_applied` diz
  se uma escrita sem resposta pode ter valido.
- `FakeKeycloakServer` e `KeycloakActionsEmail` em `testing`: um realm em
  memória por baixo do cliente real.

## [0.2.0] — 2026-12-25

### Adicionado

- `subscription_state` e `SubscriptionState` em `subscriptions.revenuecat`:
  reduzem a resposta de `get_subscriber` ao estado da assinatura num instante,
  com carência, reembolso, teste grátis e sandbox
  (mauriciobenjamin700/tempest-fastapi-sdk#1194).
- `PixProviderRouter(fallbacks=[...])`: tenta o próximo provedor quando a falha
  prova que nenhuma cobrança foi criada. Na falha ambígua levanta
  `PixCreateUncertainError`; `fallback_on_uncertain=True` segue adiante e
  preenche `PixCharge.maybe_open_at`
  (mauriciobenjamin700/tempest-fastapi-sdk#1205).
- `create_pix_charge_classified` nos adapters de Pix da OpenPix e do Mercado
  Pago, com os erros `PixCreateInvalidError`, `PixCreateRejectedError`,
  `PixCreateUnavailableError` e `PixCreateUncertainError`. O
  `create_pix_charge` levanta o que já levantava.
- `FakePixProvider.fail_after_next_create`: a cobrança nasce e a resposta se
  perde.

## [0.1.1] — 2026-12-25

### Corrigido

- O erro do `ZapStream` para uma mensagem que não é JSON é também um
  `json.JSONDecodeError`, como era no `tempest-fastapi-sdk`: quem captura essa
  classe volta a pegá-lo. Continua sendo `ZapStreamFrameError`.

## [0.1.0] — 2026-12-24

### Adicionado

- Clientes de `tempest_fastapi_sdk.integrations`, sem framework web: OpenPix,
  Mercado Pago, Stripe, zap (HTTP e WebSocket), RevenueCat, Google Places,
  gmaps-scraper, Apify, LinkedIn e Google Drive
  (mauriciobenjamin700/tempest-fastapi-sdk#1237).
- `parse_event` em `payment.openpix` e `payment.mercado_pago`, e
  `parse_delivery` em `messaging.zap`: leem o corpo já verificado de um
  webhook, sem depender do `Depends` do FastAPI.
- `verify_signature` em `messaging.zap`: confere o header `x-zap-signature`,
  exige o prefixo `sha256=` e recusa tudo com o segredo vazio.
- `OpenPixSignatureVerifier` em `payment.openpix` e `ZapSignatureVerifier` em
  `messaging.zap`: os tipos que o `webhook_verifier` de cada um devolve. O
  `verify` deles aceita `None` como assinatura.
- `verify_authorization`, `verify_signature` e `parse_webhook` em
  `subscriptions.revenuecat`: autenticam e leem o webhook do RevenueCat.
- `tempest_integrations.testing`: dublês de cinco clientes (`FakeZapClient`,
  `FakeRevenueCatClient`, `FakeApifyClient`, `FakeLinkedInClient` e
  `FakeGmapsScraperClient`), dos contratos de pagamento (`FakePixProvider`,
  `FakeCardProvider` e `FakePayoutProvider`) e da Orders API do Mercado Pago
  (`FakeMercadoPagoOrdersAPI`).
- Erros próprios, sobre `TempestError`, em `tempest_integrations.errors`.

### Corrigido

- O CNPJ com letras chega inteiro ao Mercado Pago, com o tipo `CNPJ`. O pedido
  levava só os dígitos dele, e com três letras saía como CPF
  (mauriciobenjamin700/tempest-fastapi-sdk#1258).
- `payment.openpix.decode_public_key` recusa com `ValueError` a chave copiada
  pela metade. Só com a linha `BEGIN` conferida, o serviço subia e recusava
  toda entrega legítima.
- O type-checker acusa um nome que não existe em `messaging.zap`,
  `payment.adapters`, `payment.mercado_pago`, `payment.openpix`,
  `payment.stripe` e `testing`. O `__getattr__` que carrega os nomes sob
  demanda ficava à vista dele, e `from tempest_integrations.payment.stripe
  import StrpeClient` passava no `mypy --strict`.
- Sem o extra, `places`, `messaging.zap_ws` e `FakeGmapsScraperClient`
  levantam `ImportError` com o comando que o instala, como `openpix` e
  `google-drive` já faziam.
- `payment.mercado_pago`, `messaging.zap_ws` e `testing.mercado_pago` resolvem
  como atributo depois de `import tempest_integrations`, como os outros
  subpacotes. Davam `AttributeError` a quem não os tinha importado.
- `GoogleDriveSettingsProtocol` aceita settings `frozen` no type-checker: uma
  dataclass, uma classe do pydantic-settings ou o `GoogleDriveSettings` do SDK.

### Segurança

- Todo verificador de webhook responde `False`, sem levantar exceção, ao que
  não é uma entrega válida (`tests/integrations/test_webhook_refusals.py`):
  - segredo em branco, e não só o vazio: um arquivo de segredo que só tem a
    quebra de linha não vira chave;
  - timestamp que relógio nenhum alcança, do que não cabe num float ao que
    passa do limite de dígitos do `int`;
  - byte acima de `0x7f` em qualquer posição de qualquer header lido, seja como
    surrogate (aiohttp), seja em latin-1 (Starlette);
  - header ausente: `None`, o que `headers.get` devolve, é aceito na assinatura
    dos verificadores e dos `parse_signature_header`, e é recusa.
- JSON aninhado além do que o `json` lê (perto de 10 mil níveis no Python 3.12)
  tem o resultado de um corpo que não é JSON, e não `RecursionError`: evento
  vazio em `parse_event` (OpenPix, Mercado Pago e Stripe) e em `parse_delivery`
  (zap), `InvalidInputError` em `parse_webhook` (RevenueCat). As células JSON
  do CSV do gmaps-scraper seguem a mesma regra: a linha entra sem o campo.

### Diferente do SDK

- `social.linkedin.linkedin_http_client` manda cada requisição uma vez só. O
  padrão do `tempest-fastapi-sdk` repete até 3 vezes, e um `publish_post` cuja
  resposta se perde publica de novo. Para repetir, passe `retry_policy=`; um
  `HTTPClient` montado à mão fica com a política dele.
- `messaging.zap_ws.ZapStream` levanta `ZapStreamFrameError` para uma mensagem
  que não é JSON, com a mensagem em `payload`, e a conexão continua aberta. No
  SDK saía `json.JSONDecodeError`.
