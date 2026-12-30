# WhatsApp provider contract — design

**Date:** 2026-12-30 · **Status:** reviewed (builder check folded in) · **Target release:** 0.5.0

## Intent

A service that talks over WhatsApp should switch provider by configuration,
not by rewriting its bot. Three providers are in play:

| Provider | What it is |
| --- | --- |
| **Evolution API** | Self-hosted Baileys server (unofficial WhatsApp Web protocol) |
| **zap-api** (tempest-zap) | The in-house gateway; already has a generated client in `messaging.zap` |
| **WhatsApp Cloud API** (Meta) | The official API, over `graph.facebook.com` |

The first consumer is a Django + Celery consumer (sync). It has its own
send-side abstraction, but its webhook only reads Evolution's payload and
authenticates with Evolution's token, so changing provider means rewriting the
entry path.

This follows the `PixProvider` precedent (`payment/base.py`,
`payment/adapters/`, `testing.FakePixProvider`): the contract knows no
provider; an adapter knows both.

## Goals

1. One async `Protocol`, `WhatsAppProvider`, covering what a 1:1 bot needs:
   send text, image and location; download the media of a received message;
   read the connection state; parse and authenticate the webhook into
   normalized inbound messages.
2. Three adapters, no new runtime dependency (all over `httpx` /
   `tempest_common.http.HTTPClient`):
   `EvolutionWhatsAppProvider`, `ZapWhatsAppProvider` (over the generated
   `ZapClient`), `CloudApiWhatsAppProvider`.
3. `FakeWhatsAppProvider` and inbound builders in `tempest_integrations.testing`.
4. Bilingual recipe (`docs/recipes/whatsapp-providers.md` + `.en.md`),
   README table row, CHANGELOG `[0.5.0]` entry. The version in
   `pyproject.toml` is **not** bumped on the branch: `make release` seds and
   commits it, and fails on a pre-bumped tree.

## Non-goals

- **Message templates** (Cloud API). Sending outside the 24-hour customer
  service window needs an approved template; that comes when a Meta account
  and approved templates exist. This release only *recognizes* the refusal
  (see `WhatsAppOutsideWindowError`).
- Groups, status/stories, reactions, typing, read receipts, delivery-status
  callbacks, interactive sends (buttons/lists). Inbound *replies* to
  interactive messages are parsed (Evolution and Cloud send them), sending
  them is not.
- A web route. Like the rest of the package there is no framework import:
  the consumer owns the HTTP endpoint and hands `body` + `headers` over.
- A sync API. The package is async; a sync consumer bridges
  (`asgiref.sync.async_to_sync`, `asyncio.run`).
- Instance/session administration (create instance, QR code, pairing).
  Evolution's and zap-api's admin flows stay in their own tools.

## Anti-goals (would fail even if it "works")

- An adapter that **silently degrades** a capability (location → text with a
  maps link). Degradation is a product decision; the adapter raises
  `WhatsAppUnsupportedError` and the consumer picks the fallback.
- **Accepting an unsigned webhook** because the secret is empty. Every
  adapter refuses everything when its secret is empty or blank, like
  `zap.verify_signature` already does.
- Leaking provider shapes into the consumer: no provider dict is needed to
  route a message. The raw payload still travels in `raw` for debugging.
- Returning a "success: false" result object for a failed send. The package
  raises (`XError.build(...)`); a send that returns has been accepted.

## Repository constraints that shape the design

- No `tempest_fastapi_sdk`, fastapi, starlette or sqlalchemy import (guard).
- Published package: English docstrings, flat layout, explicit re-export
  (`from x import Y as Y` + `__all__`), lazy `__init__` (guard), no public
  `Any` parameter/return (guards), every hand-written file ≤ 1000 lines
  (guard).
- Errors are built with `XError.build(...)` over `TempestError`.
  `tempest_integrations/errors.py` is at 879 lines: the new errors do not fit.
- Generated code (`messaging/zap/client.py`, `schemas.py`) is not edited.

## Approaches considered

| | Approach | Verdict |
| --- | --- | --- |
| A | **Contract + hand-written adapters over httpx** (PixProvider shape) | **Chosen.** No new dependency; same shape the package already teaches. |
| B | Cloud API through `pywa` (extra) | Rejected by the owner: `pywa` pins `httpx<1.0` on whoever installs the extra, for a thin layer (one POST, one HMAC, two GETs). |
| C | Contract in the consumer | Rejected by the owner: the contract is meant to be reused across services. |

## Design

### Layout

```text
tempest_integrations/
├── errors/                      # errors.py becomes a package (see "Errors")
│   ├── __init__.py              # re-exports every public error, same import path
│   ├── _base.py ... (split of today's errors.py by domain)
│   └── _whatsapp.py
└── messaging/
    └── whatsapp/
        ├── __init__.py          # lazy re-export of the contract and adapters
        ├── base.py              # enums, schemas, WhatsAppProvider Protocol
        └── adapters/
            ├── __init__.py
            ├── evolution.py     # EvolutionWhatsAppProvider
            ├── _evolution_parse.py
            ├── zap.py           # ZapWhatsAppProvider
            ├── cloud_api.py     # CloudApiWhatsAppProvider
            └── _cloud_api_parse.py
tempest_integrations/testing/whatsapp.py   # FakeWhatsAppProvider + builders
```

### One provider object per number (account)

Evolution addresses a number by **instance name**, zap-api by **API key**
(one key = one session), Cloud API by **`phone_number_id`**. Each adapter
instance is bound to one number and exposes it as `account`. A received
message carries the `account` that received it, read from the payload
(Evolution `instance`, zap `session`, Cloud `metadata.phone_number_id`), so a
consumer with two numbers keeps a
`dict[str, WhatsAppProvider]` keyed by account and routes with it.

`parse_webhook` does **not** filter by its own account: one webhook URL may
receive several numbers (one Evolution server, one Meta app). It returns
every message the body carries; the consumer routes by `message.account`.

### Contract (`messaging/whatsapp/base.py`)

```python
class WhatsAppProviderNameEnum(BaseStrEnum):
    EVOLUTION = "evolution"
    ZAP = "zap"
    CLOUD_API = "cloud_api"
    FAKE = "fake"

class WhatsAppCapabilityEnum(BaseStrEnum):
    SEND_TEXT = "send_text"
    SEND_IMAGE = "send_image"
    SEND_LOCATION = "send_location"
    RECEIVE_LOCATION = "receive_location"
    DOWNLOAD_MEDIA = "download_media"

class WhatsAppMessageTypeEnum(BaseStrEnum):
    TEXT, IMAGE, VIDEO, AUDIO, DOCUMENT, STICKER, LOCATION, REPLY, UNKNOWN

class WhatsAppLocation(BaseSchema):
    latitude: float          # validated to [-90, 90]
    longitude: float         # validated to [-180, 180]
    name: str = ""
    address: str = ""

class WhatsAppMedia(BaseSchema):
    # ser_json_bytes="base64", val_json_bytes="base64": a consumer that
    # serializes (Celery) must round-trip real image bytes; plain bytes make
    # model_dump_json raise.
    content: bytes
    mimetype: str = ""
    file_name: str = ""

class WhatsAppInboundMessage(BaseSchema):   # enum-safe like payment/base.py:106, so `type` stays an enum member
    provider: str            # WhatsAppProviderNameEnum value
    account: str             # the number that received it (see above)
    message_id: str          # provider id; the dedup key
    sender: str              # digits only, country code first, no "+"
    type: WhatsAppMessageTypeEnum
    text: RawTextField = ""  # text, caption, or document file name; NOT stripped
                             # (BaseSchema strips every str; ZapInboundMessage
                             # uses tempest_common.fields.RawTextField too)
    reply_id: str = ""       # id of the chosen button/list row (REPLY)
    location: WhatsAppLocation | None = None
    mimetype: str = ""
    file_name: str = ""
    sender_name: str = ""    # push name, when the provider sends it
    timestamp: datetime | None = None
    raw: dict[str, object] = {}   # the provider's own message object

class WhatsAppSendResult(BaseSchema):
    provider: str
    account: str
    message_id: str          # "" when the provider answers no id (zap without persistence)

class WhatsAppConnectionStatus(BaseSchema):
    provider: str
    account: str
    connected: bool
    state: str               # provider's own word ("open", "CONNECTED", ...)

class WhatsAppProvider(Protocol):
    provider_name: str
    account: str
    capabilities: frozenset[WhatsAppCapabilityEnum]

    async def send_text(self, to: str, text: str, *, idempotency_key: str | None = None) -> WhatsAppSendResult: ...
    async def send_image(self, to: str, image: WhatsAppMedia, *, caption: str = "", idempotency_key: str | None = None) -> WhatsAppSendResult: ...
    async def send_location(self, to: str, location: WhatsAppLocation, *, idempotency_key: str | None = None) -> WhatsAppSendResult: ...
    async def download_media(self, message: WhatsAppInboundMessage) -> WhatsAppMedia: ...
    async def get_status(self) -> WhatsAppConnectionStatus: ...
    def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> list[WhatsAppInboundMessage]: ...
```

Rules every adapter follows:

- **Sends make exactly one attempt.** `HTTPClient`'s default `RetryPolicy`
  retries POST on 429/5xx/timeouts, which duplicates a message on providers
  without an idempotency key. Every send goes through the single-attempt
  policy (`single_attempt()`, today in `payment/adapters/_pix_create.py`,
  moved to a shared private module). zap may retry only when an
  `idempotency_key` is given. Reads (`get_status`, media download) keep the
  default retries.
- **No raw transport error escapes.** `httpx.HTTPError`, `CircuitOpenError`
  and a 2xx with an unparseable body all become a `WhatsAppError` family
  member (send paths: `WhatsAppSendError`; status and media:
  `WhatsAppRequestError`). `HTTPClient` returns 4xx instead of raising, so
  every adapter checks the status itself.
- **Header lookup is case-insensitive** (`parse_webhook` may receive a plain
  `dict`), and secrets are compared as bytes with `hmac.compare_digest`
  (comparing non-ASCII `str` raises).

- `to` is normalized by the adapter (digits only); an empty `to`, a `to`
  with no digit, or one holding `@` or a letter (a JID is not a phone number)
  raises `WhatsAppInvalidRecipientError` before any request.
- `idempotency_key` is forwarded where the provider supports it (zap-api);
  ignored elsewhere, documented per adapter.
- A capability not in `capabilities` raises `WhatsAppUnsupportedError`
  **before** any request.
- `parse_webhook` verifies the signature first (raises
  `WhatsAppWebhookSignatureError`), then returns only **1:1 messages from a
  contact**: own messages (`fromMe`), groups, status broadcast, newsletters,
  delivery statuses and unknown events yield `[]`, never an error. So do the known noise
  types, by an explicit ignore list: reactions, protocol messages
  (delete/edit), Cloud `system` and `reaction`. A message type the adapter
  does not know at all yields one message with `type=UNKNOWN` and its `raw`,
  so the consumer can log it. A body that is
  not JSON after a valid signature yields `[]` (logged at warning).
- `download_media` on a message without media raises
  `WhatsAppMediaUnavailableError`; so does a provider answer that says the
  media is gone (Evolution 400/404 or empty base64; zap 404; Cloud 404 on
  either GET).
- **`sender` is the digits the provider delivered, unchanged.** The package
  does not add or remove the Brazilian ninth digit: reconciling identities
  across providers is the consumer's job (documented in the recipe).

### Adapters

**Evolution** — `EvolutionWhatsAppProvider(http: HTTPClient, *, instance: str, webhook_token: str)`.
Wire format of Evolution API v2: `POST /message/sendText|sendLocation|sendMedia/{instance}`
with `apikey` header, image as base64; media through
`POST /chat/getBase64FromMediaMessage/{instance}` (needs
`DATABASE_SAVE_DATA_NEW_MESSAGE=true` on the server, documented);
status from `GET /instance/connectionState/{instance}` (`connected` when
`state == "open"`). Webhook auth: header `X-Webhook-Token` compared with
`hmac.compare_digest` (Evolution has no body signature; the per-instance
webhook can send a header, the global one cannot — documented). Message
wrappers are unwrapped before typing (`ephemeralMessage`,
`viewOnceMessage`, `viewOnceMessageV2`, `documentWithCaptionMessage`).
**`@lid` senders:** the real number is taken from `key.senderPn` (or
`key.remoteJidAlt`) when present; without it the message is dropped and
logged, never passed through as if it were a phone number. The exact field
names are verified against Evolution 2.3.7 during implementation.
Capabilities: all.

**zap-api** — `ZapWhatsAppProvider(client: ZapClient, *, account: str, webhook_secret: str)`.
`account` is the session slug the key belongs to (the consumer knows it; the
gateway does not echo it on send). Send through `send_text` /
`send_image_base64`, the image as a `data:<mimetype>;base64,...` URL (the
request has no mimetype field); status through `get_session_status()`;
webhook through the existing `verify_signature` + `parse_delivery`, mapping
`ZapInboundMessage` (`chat_key` → `sender`, `session` → `account`,
`media_type` → type). A message is emitted only when `chat_key` is set and
`chat_type` is `None` (older gateway) or a direct chat; groups, broadcasts
and unmapped LIDs are dropped and logged; a delivery that fails validation
(`event is None`) yields `[]` with a warning. Media is fetched with a GET on
`/message/{id}/media` through the client's underlying `HTTPClient`
(`ZapClient._client`, an in-package private access, with the same
`_path_param` refusal of `""`, `.`, `..`), because the generated
`get_message_media` drops the `Content-Type` the mimetype comes from.
`FakeZapClient` lacks `send_image_base64` and `get_session_status`, so the
adapter's tests drive a real `ZapClient` over `httpx.MockTransport`. Capabilities: no `SEND_LOCATION`, no
`RECEIVE_LOCATION` — the gateway has neither today (see "Open dependency").

**Cloud API** — `CloudApiWhatsAppProvider(http: HTTPClient, *, phone_number_id: str, app_secret: str, verify_token: str)`.
`http` carries `Authorization: Bearer <token>` and base URL
`https://graph.facebook.com/<version>`; `DEFAULT_GRAPH_VERSION` is a named
constant whose value the implementer checks against Meta's changelog at
implementation time (measured, not remembered). Send:
`POST /{phone_number_id}/messages` (`messaging_product: "whatsapp"`), image
by first `POST /{phone_number_id}/media` (multipart) then sending the media
id; location as `type: "location"`. Media download: `GET /{media_id}` → `url`
→ `GET url` with the same bearer; the second GET only runs when `url` is
`https` on a Meta host (`*.fbcdn.net`, `*.facebook.com`,
`*.fbsbx.com`, `*.whatsapp.net`), since the bearer goes to whatever host Graph names. Status: `GET /{phone_number_id}?fields=status`
(`connected` when `status == "CONNECTED"`, `state` the raw `status`; when the
field is absent, `connected` and `state="ok"`). Webhook: `X-Hub-Signature-256: sha256=<hex>` HMAC of the raw body
with `app_secret`; parses `entry[].changes[].value.messages[]`
(`metadata.phone_number_id` → `account`, `contacts[].profile.name` →
`sender_name`), interactive `button_reply` / `list_reply` and `button` →
`REPLY`. Plus one method outside the Protocol:
`verify_subscription(params: Mapping[str, str]) -> str | None` for Meta's `GET`
handshake (`hub.mode == "subscribe"` and `hub.verify_token` matches →
returns `hub.challenge`, or `None` when it is not all ASCII digits; else `WhatsAppWebhookSignatureError`).
Error mapping: Graph error code `131047` (re-engagement, outside the 24h
window) → `WhatsAppOutsideWindowError`; other 4xx/5xx → `WhatsAppSendError`
with the Graph `code`/`message` in details. Capabilities: all.

### Errors

`tempest_integrations/errors.py` (879 lines) becomes a package
`tempest_integrations/errors/` split by domain, `__init__.py` re-exporting
every name so `from tempest_integrations.errors import X` keeps working
(**decision taken by the designer**; guarded by a test that imports every
name in the 0.4.0 `__all__`). Verified safe by the builder check: no
registry depends on the module, `docs/reference/errors.md`
(`::: tempest_integrations.errors`) renders re-exported classes, pickling is
unchanged; only `__module__` in tracebacks changes. `CLAUDE.md` is updated
where it names `errors.py`. New, in `errors/_whatsapp.py`:

| Error | Base | When | Details |
| --- | --- | --- | --- |
| `WhatsAppError` | `TempestError` | root of the family | `provider`, `account` |
| `WhatsAppSendError` | `WhatsAppError` | provider refused or failed a send | `+ upstream_status` (`None` on transport failure), `provider_code`, `reason` |
| `WhatsAppRequestError` | `WhatsAppError` | status or media read failed (auth, 5xx, network, circuit open) | `+ upstream_status`, `reason` |
| `WhatsAppOutsideWindowError` | `WhatsAppSendError` | Cloud API 24h window closed | as above |
| `WhatsAppUnsupportedError` | `WhatsAppError` | capability absent | `+ capability` |
| `WhatsAppInvalidRecipientError` | `WhatsAppError` | `to` has no digits, or holds `@`/letters | `+ to` |
| `WhatsAppWebhookSignatureError` | `WhatsAppError` | missing/wrong token, signature or verify token | — (never the secret) |
| `WhatsAppMediaUnavailableError` | `WhatsAppError` | no media, or provider has none any more | `+ message_id` |

`upstream_status` follows the `PixCreateError` precedent: the class's own
`status_code` is the HTTP status the consumer's web layer would answer
(502 for upstream failures, 400 for invalid recipient, 401 for signature,
404 for media unavailable, 501 for unsupported), never the provider's. Each
class sets `status_code` and `code`; attributes are read from `details` in
`__init__` and the error is built with `make_error`, as in `errors.py`.

### Testing support (`testing/whatsapp.py`)

- `FakeWhatsAppProvider(account="fake", capabilities=<all>, media={})`:
  records `sent` (a list of typed entries with kind, to, payload), returns
  incrementing ids, honors `idempotency_key` like `FakeZapClient`, raises
  `WhatsAppUnsupportedError` for absent capabilities, serves `download_media`
  from the `media` dict, and `parse_webhook` accepts JSON built by
  `make_whatsapp_inbound(...)` with a fixed token header.
- Builders for each real adapter's tests and for consumers' tests:
  `make_evolution_webhook(...)`, `make_cloud_api_webhook(...)`,
  `sign_cloud_api_webhook(body, app_secret)`; zap reuses
  `make_zap_inbound` / `sign_zap_webhook`.

### Tests

- Contract: one parametrized suite run against all three adapters (via
  `httpx.MockTransport`) and the fake — same inputs, same normalized
  outputs, same errors.
- Per adapter: request shape (path, headers, body) for each send; media
  download; status mapping; signature refusal (empty secret, missing
  header, wrong value, tampered body); every ignored event yields `[]`;
  unknown type yields `UNKNOWN`; Cloud error `131047` → outside-window error;
  zap `202` with null id → `message_id == ""`.
- Errors package: every 0.4.0 public name still importable from
  `tempest_integrations.errors`.
- Existing guards stay green (lazy init, re-export, public Any, file size,
  docs organization, docs examples).

### Docs

- `docs/recipes/whatsapp-providers.md` (PT-BR default) + `.en.md`: the
  contract via the fake; building each adapter from settings; a webhook
  route sketch for a generic framework (no import); routing two numbers by
  `account`; capability check and the location fallback as consumer code;
  the Cloud API 24h window note; Evolution's media persistence flag.
- `mkdocs.yml` nav entry in both languages, label-sorted under
  Receitas/Recipes; `docs/reference/messaging.md` and `testing.md` gain
  `:::` sections for the new modules (no guard catches their absence);
  README provider table; `messaging/__init__.py` docstring (without a second
  "N schemas, M operations" claim — `test_docstring_counts_guard`);
  CHANGELOG `[0.5.0]`. Recipe code blocks are executed and `mypy --strict`
  checked by the docs-examples guard.
- Lazy init: `messaging/__init__.py` imports `whatsapp` eagerly (like `zap`)
  and lists it in `__all__`; `whatsapp/__init__.py` and
  `adapters/__init__.py` resolve names through `__getattr__` under
  `if not TYPE_CHECKING:`, with every `__all__` name imported under
  `TYPE_CHECKING`, so importing `messaging.whatsapp` does not load the zap
  generated schemas. `testing/__init__.py` gains `_EXPORTS` entries.

## Review focus (inputs most likely to bite)

1. Webhook with an empty/blank secret configured → every body refused;
   headers in any case (`x-webhook-token`, `X-Hub-Signature-256`) accepted.
2. Evolution payload with `@g.us`, `status@broadcast`, `fromMe`, or `@lid`
   without `senderPn` → `[]`; `@lid` with `senderPn` → that number; Cloud
   payload carrying only `statuses` → `[]`; a reaction → `[]`.
3. Cloud media download where the first GET succeeds and the second 404s
   (URL expired) → `WhatsAppMediaUnavailableError`, not a raw httpx error.
4. `send_location` on zap → `WhatsAppUnsupportedError` with no request made.
5. zap `202` with `id: null` (gateway without persistence) → result with
   empty `message_id`, not a validation error.
6. A send that times out is **not** retried (one request in the mock
   transport), so the contact never gets the message twice.

## Open dependency outside this package

**zap-api has no location, in or out.** A bot that asks the contact to share a
location cannot work over it: the gateway drops incoming location messages and
cannot send a map pin. The contract already carries both (`RECEIVE_LOCATION`,
`SEND_LOCATION`); when `tempest-zap-api` adds them and `make zap-regen` picks
them up, only the zap adapter changes. Until then a consumer on zap must offer
a non-location path (typed address/city) or accept the gap. **This is the
owner's call.**

## First consumer (separate PR after the release)

Outline, not part of this release: the consumer builds a `WhatsAppProvider`
per number from its settings, keeps its local test implementations on the same
Protocol, routes the webhook by provider (plus the Cloud `GET` handshake),
bridges with `async_to_sync`, and maps `WhatsAppInboundMessage` to its own
schema. The location fallback (maps link) lives there.
