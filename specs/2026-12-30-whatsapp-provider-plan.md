# WhatsApp provider contract Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One async `WhatsAppProvider` contract with Evolution, zap-api and Cloud API adapters, a fake, and a bilingual recipe, shipped in `tempest-integrations` 0.5.0.

**Architecture:** Same shape as `PixProvider`: `messaging/whatsapp/base.py` holds enums, schemas and the `Protocol`; `messaging/whatsapp/adapters/` holds one hand-written adapter per provider over `tempest_common.http.HTTPClient`; `testing/whatsapp.py` holds the fake and webhook builders. `errors.py` becomes a package so the new error family fits under the 1000-line guard.

**Tech Stack:** Python ≥3.12, httpx, pydantic v2 (`tempest_common.schemas.BaseSchema`), `tempest_common.http.HTTPClient`, pytest + pytest-asyncio, mypy strict, ruff, mkdocs-material + mkdocs-static-i18n.

**Spec:** `specs/2026-12-30-whatsapp-provider-design.md` (read it first; this plan does not repeat its rationale).

## Global Constraints

- No import of `tempest_fastapi_sdk`, `fastapi`, `starlette`, `sqlalchemy` anywhere under `tempest_integrations/` (`tests/test_no_framework_import_guard.py`).
- No new runtime dependency; nothing added to `[project.dependencies]` or extras.
- English docstrings, Google style, on every public and private function, method and class; no inline comments except machine markers.
- Double quotes; every parameter, return and variable annotated; no bare `Any` on a public parameter or return.
- Explicit re-export: `from x import Y as Y` **and** `__all__` (`tests/test_reexport_guard.py`).
- Lazy `__init__`: `__getattr__` only under `if not TYPE_CHECKING:`, every `__all__` name imported under `TYPE_CHECKING` (`tests/test_lazy_init_guard.py`).
- Every hand-written `.py` ≤ 1000 lines (`tests/test_file_size_guard.py`).
- Errors are built with `XError.build(...)` → `make_error(cls, details=...)`; attributes read from `details` in `__init__`.
- Generated files (`messaging/zap/client.py`, `messaging/zap/schemas.py`) are not edited.
- `pyproject.toml` version stays `0.4.0` on the branch; only `CHANGELOG.md` gets `[0.5.0]`.
- Docs: every page as `x.md` (PT-BR) + `x.en.md`; code blocks in docs are executed and `mypy --strict` checked (`tests/test_docs_examples_guard.py`).
- Commit messages: conventional prefix, PT-BR description (repository history), no AI attribution.
- Gate for every task: `make check` green (lint + format check + mypy + tests).

## Review Focus

1. Webhook verified with an empty or blank secret → every body refused with `WhatsAppWebhookSignatureError` (Task 3 contract suite, per adapter).
2. A send whose transport times out makes exactly one request and raises `WhatsAppSendError` with `upstream_status is None` (Task 3 contract suite, per adapter).
3. Evolution `@lid` sender without `senderPn` → `[]`; with `senderPn` → that number (Task 4).
4. Cloud media URL on a non-Meta host or plain `http` → `WhatsAppMediaUnavailableError`, and no request to that host (Task 6).
5. zap `202` with `"id": null` → `WhatsAppSendResult(message_id="")` (Task 5).

---

### Task 1: Split `errors.py` into a package and add the WhatsApp error family

**Files:**
- Delete: `tempest_integrations/errors.py`
- Create: `tempest_integrations/errors/__init__.py`, `errors/_common.py` (`integration_disabled`), `errors/_payment.py` (`PixRefund*`, `PixCreate*`, `PayoutRejectedError`), `errors/_upstream.py` (`UpstreamError`, `GoogleDrive*`, `Apify*`, `LinkedIn*`, `GooglePlacesError`, `GmapsScraperJobError`), `errors/_whatsapp.py`
- Modify: `CLAUDE.md` (the line naming `tempest_integrations/errors.py` → `tempest_integrations/errors/`)
- Test: `tests/test_errors_package.py`, `tests/integrations/messaging/whatsapp/test_errors.py` (create `tests/integrations/messaging/whatsapp/__init__.py`)

**Interfaces:**
- Produces (all importable from `tempest_integrations.errors`):
  - `WhatsAppError(TempestError)`: `status_code=502`, `code="WHATSAPP_ERROR"`; attrs `provider: str`, `account: str`.
  - `WhatsAppSendError(WhatsAppError)`: `code="WHATSAPP_SEND_FAILED"`; attrs `upstream_status: int | None`, `provider_code: str`, `reason: str`. `build(cls, *, provider: str, account: str, upstream_status: int | None, provider_code: str = "", reason: str = "") -> Self`.
  - `WhatsAppOutsideWindowError(WhatsAppSendError)`: `code="WHATSAPP_OUTSIDE_WINDOW"`; same `build`.
  - `WhatsAppRequestError(WhatsAppError)`: `code="WHATSAPP_REQUEST_FAILED"`; attrs `upstream_status: int | None`, `reason: str`. `build(cls, *, provider: str, account: str, upstream_status: int | None, reason: str = "") -> Self`.
  - `WhatsAppUnsupportedError(WhatsAppError)`: `status_code=501`, `code="WHATSAPP_UNSUPPORTED"`; attr `capability: str`. `build(cls, *, provider: str, account: str, capability: str) -> Self`.
  - `WhatsAppInvalidRecipientError(WhatsAppError)`: `status_code=400`, `code="WHATSAPP_INVALID_RECIPIENT"`; attr `to: str`. `build(cls, *, provider: str, account: str, to: str) -> Self`.
  - `WhatsAppWebhookSignatureError(WhatsAppError)`: `status_code=401`, `code="WHATSAPP_WEBHOOK_SIGNATURE"`. `build(cls, *, provider: str, account: str) -> Self`. Details never contain a secret or header value.
  - `WhatsAppMediaUnavailableError(WhatsAppError)`: `status_code=404`, `code="WHATSAPP_MEDIA_UNAVAILABLE"`; attr `message_id: str`. `build(cls, *, provider: str, account: str, message_id: str) -> Self`.

- [ ] **Step 1: Write the failing tests**

`tests/test_errors_package.py`: snapshot the 0.4.0 `__all__` as a literal tuple `PUBLIC_0_4_0` (copy it from the current `errors.py` before deleting it) and assert every name resolves from `tempest_integrations.errors` and appears in its `__all__`; assert `tempest_integrations.errors` is a package (`hasattr(module, "__path__")`).

`tests/integrations/messaging/whatsapp/test_errors.py`:

```python
def test_send_error_keeps_upstream_status_apart_from_status_code() -> None:
    error = WhatsAppSendError.build(provider="zap", account="vendas", upstream_status=503, reason="down")
    assert error.status_code == 502
    assert error.upstream_status == 503
    assert error.details["upstream_status"] == 503

def test_outside_window_is_a_send_error() -> None:
    error = WhatsAppOutsideWindowError.build(provider="cloud_api", account="123", upstream_status=400, provider_code="131047")
    assert isinstance(error, WhatsAppSendError)
    assert error.code == "WHATSAPP_OUTSIDE_WINDOW"

@pytest.mark.parametrize(("error", "status"), [...])  # one row per class above with its status_code
def test_each_error_answers_its_own_status(error: WhatsAppError, status: int) -> None: ...

def test_signature_error_details_hold_no_secret() -> None:
    error = WhatsAppWebhookSignatureError.build(provider="evolution", account="loja")
    assert set(error.details) == {"provider", "account"}
```

- [ ] **Step 2: Run** `uv run pytest tests/test_errors_package.py tests/integrations/messaging/whatsapp/test_errors.py -q` — expected: FAIL (`ImportError` for the WhatsApp names).
- [ ] **Step 3: Move** each class/function verbatim into its domain module, write `errors/__init__.py` re-exporting every name (`as` form + literal `__all__`, the old names plus the eight new ones), and write `errors/_whatsapp.py` from the Interfaces block, following `PixCreateError` (`errors/_payment.py`) for the `build` / `__init__` pattern.
- [ ] **Step 4: Run** `make check` — expected: all green, including `docs/reference/errors.md` unchanged.
- [ ] **Step 5: Commit** `git commit -m "ref: errors vira pacote por domínio e ganha a família de erros do WhatsApp"`

---

### Task 2: Contract module, shared helpers and lazy wiring

**Files:**
- Create: `tempest_integrations/_schema.py` (move `_EnumSafeSchema` here as `EnumSafeSchema`), `tempest_integrations/_http.py` (move `single_attempt` here)
- Modify: `tempest_integrations/payment/base.py` and `payment/adapters/_pix_create.py` (import from the new modules; delete the moved definitions)
- Create: `tempest_integrations/messaging/whatsapp/__init__.py`, `messaging/whatsapp/base.py`, `messaging/whatsapp/_common.py`, `messaging/whatsapp/adapters/__init__.py` (lazy, empty `__all__` for now)
- Modify: `tempest_integrations/messaging/__init__.py` (import `whatsapp` eagerly, add to `__all__`, one docstring bullet without a schema/operation count)
- Test: `tests/integrations/messaging/whatsapp/test_base.py`, `tests/integrations/messaging/whatsapp/test_common.py`

**Interfaces:**
- Produces in `messaging/whatsapp/base.py` exactly the enums, schemas and `WhatsAppProvider` Protocol in the spec section "Contract", with:
  - `WhatsAppInboundMessage`, `WhatsAppSendResult`, `WhatsAppConnectionStatus`, `WhatsAppLocation` on `EnumSafeSchema`; `provider` fields typed `str`.
  - `WhatsAppInboundMessage.text: RawTextField = ""` (`tempest_common.fields.RawTextField`); `raw: dict[str, object] = Field(default_factory=dict)`.
  - `WhatsAppLocation.latitude: float = Field(ge=-90, le=90)`, `longitude: float = Field(ge=-180, le=180)`.
  - `WhatsAppMedia(BaseSchema)` with `model_config` adding `ser_json_bytes="base64"`, `val_json_bytes="base64"`.
- Produces in `messaging/whatsapp/_common.py`:
  - `normalize_recipient(to: str, *, provider: str, account: str) -> str` — digits only; raises `WhatsAppInvalidRecipientError` when no digit remains.
  - `header_value(headers: Mapping[str, str], name: str) -> str | None` — case-insensitive lookup.
  - `secret_matches(given: str | None, expected: str) -> bool` — False when `expected.strip()` is empty or `given` is None; otherwise `hmac.compare_digest` on UTF-8 bytes.
  - `require_capability(provider: WhatsAppProvider, capability: WhatsAppCapabilityEnum) -> None` — raises `WhatsAppUnsupportedError`.
  - `ALL_CAPABILITIES: frozenset[WhatsAppCapabilityEnum]`.
- Produces in `_http.py`: `single_attempt(http: HTTPClient) -> HTTPClient` (unchanged body).

- [ ] **Step 1: Write the failing tests**

```python
def test_inbound_text_keeps_surrounding_whitespace() -> None:
    message = WhatsAppInboundMessage(provider="zap", account="a", message_id="m", sender="5586", type=WhatsAppMessageTypeEnum.TEXT, text="  oi  ")
    assert message.text == "  oi  "
    assert message.type is WhatsAppMessageTypeEnum.TEXT

def test_media_round_trips_bytes_through_json() -> None:
    media = WhatsAppMedia(content=b"\xff\xd8\xff\x00", mimetype="image/jpeg")
    assert WhatsAppMedia.model_validate_json(media.model_dump_json()).content == b"\xff\xd8\xff\x00"

def test_location_out_of_range_is_rejected() -> None:
    with pytest.raises(ValidationError):
        WhatsAppLocation(latitude=91, longitude=0)

@pytest.mark.parametrize("to", ["", "   ", "+-()"])
def test_recipient_without_digits_is_refused(to: str) -> None:
    with pytest.raises(WhatsAppInvalidRecipientError):
        normalize_recipient(to, provider="fake", account="a")

def test_recipient_keeps_only_digits() -> None:
    assert normalize_recipient("+55 (86) 99999-0001", provider="fake", account="a") == "5586999990001"

def test_header_lookup_ignores_case() -> None:
    assert header_value({"x-webhook-token": "t"}, "X-Webhook-Token") == "t"

@pytest.mark.parametrize("expected", ["", "   "])
def test_blank_secret_matches_nothing(expected: str) -> None:
    assert secret_matches(expected, expected) is False

def test_non_ascii_secret_compares_without_raising() -> None:
    assert secret_matches("ção", "ção") is True

def test_importing_whatsapp_does_not_load_zap_schemas() -> None:
    ...  # subprocess: import tempest_integrations.messaging.whatsapp; assert "tempest_integrations.messaging.zap.schemas" not in sys.modules
```

- [ ] **Step 2: Run** `uv run pytest tests/integrations/messaging/whatsapp -q` — expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement** the modules above; move `_EnumSafeSchema` / `single_attempt` and update their two call sites.
- [ ] **Step 4: Run** `make check` — expected: green, including `tests/integrations/test_lazy_imports.py` and the lazy-init guard.
- [ ] **Step 5: Commit** `git commit -m "feat: contrato WhatsAppProvider com schemas e helpers comuns"`

---

### Task 3: `FakeWhatsAppProvider`, builders and the contract suite

**Files:**
- Create: `tempest_integrations/testing/whatsapp.py`
- Modify: `tempest_integrations/testing/__init__.py` (`_EXPORTS`, `TYPE_CHECKING` imports, `__all__`)
- Create: `tests/integrations/messaging/whatsapp/_harness.py`, `tests/integrations/messaging/whatsapp/test_contract.py`, `tests/integrations/messaging/whatsapp/test_fake.py`

**Interfaces:**
- Consumes: Task 2 contract and helpers; Task 1 errors.
- Produces in `testing/whatsapp.py`:
  - `FAKE_WEBHOOK_TOKEN_HEADER: str = "x-fake-token"`.
  - `FakeSentMessage` (frozen dataclass): `kind: str` (`"text" | "image" | "location"`), `to: str`, `text: str`, `image: WhatsAppMedia | None`, `location: WhatsAppLocation | None`, `idempotency_key: str | None`, `message_id: str`.
  - `FakeWhatsAppProvider(*, account: str = "fake", capabilities: frozenset[WhatsAppCapabilityEnum] = ALL_CAPABILITIES, media: Mapping[str, WhatsAppMedia] | None = None, webhook_token: str = "fake-token", connected: bool = True)`; `provider_name = "fake"`; attribute `sent: list[FakeSentMessage]`; ids `"fake-1"`, `"fake-2"`…; a repeated `idempotency_key` returns the first result and records nothing.
  - `make_whatsapp_inbound(*, sender: str = "5586999990001", text: str = "oi", type: WhatsAppMessageTypeEnum = TEXT, account: str = "fake", message_id: str = "in-1", location: WhatsAppLocation | None = None) -> bytes` — the JSON body the fake's `parse_webhook` reads.
- Produces in `tests/.../_harness.py` (test-only):
  - `Harness` dataclass: `provider: WhatsAppProvider`, `requests: list[httpx.Request]`, `sign: Callable[[bytes], dict[str, str]]` (headers that authenticate a body), `inbound_text_body: bytes` (a valid webhook body carrying one text `"oi"` from `5586999990001`).
  - `HarnessFactory = Callable[[Callable[[httpx.Request], httpx.Response], str], Harness]` — `(handler, secret) -> Harness`.
  - `HARNESSES: dict[str, HarnessFactory]` — Task 3 registers `"fake"`; Tasks 4, 5, 6 add `"evolution"`, `"zap"`, `"cloud_api"`.

- [ ] **Step 1: Write the failing tests** — `test_contract.py`, every test parametrized over `HARNESSES`:

```python
async def test_send_text_returns_result_bound_to_account(name: str) -> None: ...  # result.provider == harness.provider.provider_name, result.account == harness.provider.account
async def test_invalid_recipient_makes_no_request(name: str) -> None: ...         # to="" → WhatsAppInvalidRecipientError, harness.requests == []
async def test_timeout_on_send_is_not_retried(name: str) -> None: ...             # handler raises httpx.ReadTimeout → WhatsAppSendError(upstream_status=None), len(requests) == 1 (fake: skip)
async def test_unreadable_success_body_is_send_error(name: str) -> None: ...      # 200 with content b"<html>" → WhatsAppSendError, never a raw ValueError (fake: skip)
async def test_server_error_on_send_is_not_retried(name: str) -> None: ...        # 503 → WhatsAppSendError(upstream_status=503), len(requests) == 1 (fake: skip)
@pytest.mark.parametrize("secret", ["", "   "])
def test_blank_secret_refuses_signed_body(name: str, secret: str) -> None: ...    # WhatsAppWebhookSignatureError
def test_missing_signature_is_refused(name: str) -> None: ...
def test_signed_text_body_parses_to_one_text_message(name: str) -> None: ...      # [m], m.sender == "5586999990001", m.text == "oi", m.type is TEXT
def test_signature_header_name_is_case_insensitive(name: str) -> None: ...        # lowercase and titlecase keys both accepted
async def test_missing_capability_raises_before_any_request(name: str) -> None: ... # for each capability absent from provider.capabilities
```

`test_fake.py`: idempotency (same key twice → one `sent` entry, same id); `download_media` for an unknown id → `WhatsAppMediaUnavailableError`; `get_status().connected` follows the constructor flag.

- [ ] **Step 2: Run** `uv run pytest tests/integrations/messaging/whatsapp -q` — expected: FAIL (`ImportError: FakeWhatsAppProvider`).
- [ ] **Step 3: Implement** `testing/whatsapp.py` and the harness with the `"fake"` entry.
- [ ] **Step 4: Run** `make check` — expected: green.
- [ ] **Step 5: Commit** `git commit -m "feat: FakeWhatsAppProvider e a suíte de contrato dos providers"`

---

### Task 4: `EvolutionWhatsAppProvider`

**Files:**
- Create: `tempest_integrations/messaging/whatsapp/adapters/evolution.py`, `adapters/_evolution_parse.py`
- Modify: `adapters/__init__.py`, `messaging/whatsapp/__init__.py` (lazy exports), `testing/whatsapp.py` (+ `make_evolution_webhook`), `testing/__init__.py`
- Modify: `tests/.../_harness.py` (register `"evolution"`)
- Test: `tests/integrations/messaging/whatsapp/test_evolution.py`

**Interfaces:**
- Consumes: Tasks 1–3; `single_attempt` from `tempest_integrations._http`.
- Produces:
  - `EVOLUTION_TOKEN_HEADER: str = "X-Webhook-Token"`.
  - `EvolutionWhatsAppProvider(http: HTTPClient, *, instance: str, webhook_token: str)`; `provider_name = "evolution"`, `account = instance`, `capabilities = ALL_CAPABILITIES`. `http` carries the `apikey` header (the consumer sets it).
  - `parse_evolution_payload(payload: Mapping[str, object]) -> list[WhatsAppInboundMessage]` (in `_evolution_parse.py`, private module, used by the adapter and its tests).
  - `make_evolution_webhook(*, sender_jid: str = "5586999990001@s.whatsapp.net", message: Mapping[str, object] | None = None, instance: str = "main", message_id: str = "EV1", from_me: bool = False, sender_pn: str | None = None, event: str = "messages.upsert") -> bytes` in `testing/whatsapp.py`.

Sends (`send_*`) go through `single_attempt(http)`; reads (status, media) through `http`. `httpx.HTTPError`, `CircuitOpenError` (`tempest_common.http.client`) and unparseable 2xx bodies become `WhatsAppSendError` on sends and `WhatsAppRequestError` on reads.

Request shapes (Evolution API v2): `POST /message/sendText/{instance}` `{"number", "text"}`; `POST /message/sendLocation/{instance}` `{"number", "name", "address", "latitude", "longitude"}`; `POST /message/sendMedia/{instance}` `{"number", "mediatype": "image", "mimetype", "caption", "media": <base64>, "fileName"}`; result id from `key.id`. Media: `POST /chat/getBase64FromMediaMessage/{instance}` `{"message": {"key": {"id": message_id}}, "convertToMp4": false}`, reply `base64`, `mimetype`, `fileName`. Status: `GET /instance/connectionState/{instance}`, `connected = instance.state == "open"` (accept the state at top level or under `instance`).

Parsing (per spec): only `event == "messages.upsert"`; unwrap `ephemeralMessage`, `viewOnceMessage`, `viewOnceMessageV2`, `documentWithCaptionMessage` (`.message`); ignore `fromMe`, `@g.us`, `@broadcast`, `@newsletter`; `@lid` → take `key.senderPn` then `key.remoteJidAlt` (strip `@s.whatsapp.net`), else drop; ignore list → `reactionMessage`, `protocolMessage`, `senderKeyDistributionMessage` (alone). Type map: `conversation`/`extendedTextMessage` → TEXT; `imageMessage` (caption) / `videoMessage` (caption) / `audioMessage` / `stickerMessage` / `documentMessage` (`fileName` → `text` and `file_name`, `mimetype`) ; `locationMessage` (`degreesLatitude`, `degreesLongitude`, `name`, `address`; missing coordinate → drop); `buttonsResponseMessage.selectedButtonId` / `listResponseMessage.singleSelectReply.selectedRowId` / `templateButtonReplyMessage.selectedId` → REPLY with `reply_id`; anything else → UNKNOWN. `sender_name` from `pushName`; `timestamp` from `messageTimestamp` (epoch seconds) when present.

- [ ] **Step 1: Verify the `@lid` field names** against Evolution 2.3.7 source (read `src/api/integrations/channel/whatsapp/whatsapp.baileys.service.ts` at that tag on GitHub for where `senderPn` / `remoteJidAlt` are set). Record the finding in the module docstring. If neither name exists at 2.3.7, keep both lookups and say so in the docstring.
- [ ] **Step 2: Write the failing tests** (`test_evolution.py`), at least:

```python
def test_lid_without_sender_pn_is_dropped() -> None:            # Review Focus 3
def test_lid_with_sender_pn_uses_the_phone_number() -> None:    # sender == "5586999990001"
@pytest.mark.parametrize("jid", ["123@g.us", "status@broadcast", "1@newsletter"])
def test_non_contact_chats_yield_nothing(jid: str) -> None:
def test_own_message_yields_nothing() -> None:
def test_reaction_yields_nothing() -> None:
def test_ephemeral_wrapper_is_unwrapped() -> None:
def test_location_without_latitude_is_dropped() -> None:
def test_list_reply_becomes_reply_with_row_id() -> None:
def test_unknown_message_kind_is_kept_as_unknown_with_raw() -> None:
async def test_send_image_posts_base64_media(...) -> None:     # path, body["media"] == base64 of bytes, body["mimetype"]
async def test_download_media_empty_base64_is_unavailable() -> None:
@pytest.mark.parametrize("status", [400, 404])
async def test_download_media_missing_message_is_unavailable(status: int) -> None:
async def test_status_500_raises_request_error() -> None:
async def test_status_open_is_connected() -> None:
```

- [ ] **Step 3: Run** `uv run pytest tests/integrations/messaging/whatsapp -q` — expected: FAIL.
- [ ] **Step 4: Implement**; register `"evolution"` in `HARNESSES` (secret = `webhook_token`, `sign` returns `{"X-Webhook-Token": secret}`).
- [ ] **Step 5: Run** `make check` — expected: green, contract suite now runs for `fake` and `evolution`.
- [ ] **Step 6: Commit** `git commit -m "feat: provider de WhatsApp sobre a Evolution API"`

---

### Task 5: `ZapWhatsAppProvider`

**Files:**
- Create: `tempest_integrations/messaging/whatsapp/adapters/zap.py`
- Modify: `adapters/__init__.py`, `messaging/whatsapp/__init__.py`, `tests/.../_harness.py` (register `"zap"`)
- Test: `tests/integrations/messaging/whatsapp/test_zap.py`

**Interfaces:**
- Consumes: `ZapClient`, `SendTextRequest`, `SendImageBase64Request`, `verify_signature`, `parse_delivery`, `ZAP_WEBHOOK_SIGNATURE_HEADER` from `tempest_integrations.messaging.zap`; `make_zap_inbound`, `sign_zap_webhook` from `tempest_integrations.testing`.
- Produces: `ZapWhatsAppProvider(client: ZapClient, *, account: str, webhook_secret: str)`; `provider_name = "zap"`; `capabilities = ALL_CAPABILITIES - {SEND_LOCATION, RECEIVE_LOCATION}`.

Rules: send without `idempotency_key` goes through a `ZapClient` built over `single_attempt(client._client)`; with a key, through `client` as given. Image: `SendImageBase64Request(to=..., data=f"data:{mimetype or 'image/jpeg'};base64,{...}", caption=...)`. Result: `message_id = accepted.id or ""`. Media: `GET /message/{quoted id}/media` on `client._client`, refusing `""`, `"."`, `".."` like the generated `_path_param`; 404 → `WhatsAppMediaUnavailableError`; other non-2xx → `WhatsAppRequestError`; `mimetype` from the `Content-Type` header without parameters. Status: `get_session_status()` → `connected` from the response's connected flag (read the `SessionStatusResponse` field names in `messaging/zap/schemas.py`), `state` = its status string. Webhook: `verify_signature(body, header_value(headers, ZAP_WEBHOOK_SIGNATURE_HEADER), secret)` (blank secret already refused there), then `parse_delivery`; emit one message only when `delivery.inbound` is set, `chat_key` is set, and `chat_type` is `None` or the direct-chat value of `ZapChatTypeEnum`; `media_type` maps to IMAGE/VIDEO/AUDIO/DOCUMENT/STICKER, no media and text → TEXT; `account = inbound.session or self.account`; `event is None` → `[]` with `logger.warning`.

- [ ] **Step 1: Write the failing tests**, at least:

```python
async def test_null_id_from_gateway_is_empty_message_id() -> None:     # Review Focus 5: 202 {"id": None, "status": None, "deduped": False}
async def test_send_with_idempotency_key_forwards_header() -> None:
async def test_image_goes_as_data_url_with_mimetype() -> None:          # body["data"].startswith("data:image/png;base64,")
async def test_send_location_is_unsupported_without_request() -> None:
async def test_media_content_type_becomes_mimetype() -> None:           # "image/jpeg; charset=binary" → "image/jpeg"
async def test_media_404_is_unavailable() -> None:
def test_group_message_yields_nothing() -> None:
def test_message_without_chat_key_yields_nothing() -> None:
def test_status_callback_yields_nothing() -> None:
def test_invalid_delivery_yields_nothing() -> None:
```

- [ ] **Step 2: Run** the test file — expected: FAIL.
- [ ] **Step 3: Implement**; register `"zap"` in `HARNESSES` over a real `ZapClient(zap_http_client(..., transport=httpx.MockTransport(handler)))` (`FakeZapClient` lacks the needed methods).
- [ ] **Step 4: Run** `make check` — expected: green.
- [ ] **Step 5: Commit** `git commit -m "feat: provider de WhatsApp sobre o gateway zap"`

---

### Task 6: `CloudApiWhatsAppProvider`

**Files:**
- Create: `tempest_integrations/messaging/whatsapp/adapters/cloud_api.py`, `adapters/_cloud_api_parse.py`
- Modify: `adapters/__init__.py`, `messaging/whatsapp/__init__.py`, `testing/whatsapp.py` (+ builders), `testing/__init__.py`, `tests/.../_harness.py` (register `"cloud_api"`)
- Test: `tests/integrations/messaging/whatsapp/test_cloud_api.py`

**Interfaces:**
- Produces:
  - `DEFAULT_GRAPH_VERSION: str` — the current Graph API version, read from Meta's changelog (`https://developers.facebook.com/docs/graph-api/changelog`) at implementation time; the docstring states the date it was checked.
  - `CLOUD_API_BASE_URL: str = f"https://graph.facebook.com/{DEFAULT_GRAPH_VERSION}"`.
  - `CLOUD_API_SIGNATURE_HEADER: str = "X-Hub-Signature-256"`.
  - `CLOUD_API_OUTSIDE_WINDOW_CODES: frozenset[int] = frozenset({131047})`.
  - `META_MEDIA_HOST_SUFFIXES: tuple[str, ...] = (".fbcdn.net", ".facebook.com", ".fbsbx.com", ".whatsapp.net")`.
  - `CloudApiWhatsAppProvider(http: HTTPClient, *, phone_number_id: str, app_secret: str, verify_token: str)`; `provider_name = "cloud_api"`, `account = phone_number_id`, `capabilities = ALL_CAPABILITIES`; extra method `verify_subscription(self, params: Mapping[str, str]) -> str | None`.
  - `parse_cloud_api_payload(payload: Mapping[str, object]) -> list[WhatsAppInboundMessage]` (private module).
  - In `testing/whatsapp.py`: `make_cloud_api_webhook(*, message: Mapping[str, object] | None = None, phone_number_id: str = "1234567890", sender: str = "5586999990001", name: str = "Maria", statuses_only: bool = False) -> bytes`; `sign_cloud_api_webhook(body: bytes, app_secret: str) -> str` (`"sha256=" + hex`).

Rules: sends through `single_attempt(http)`, reads through `http`, with the same error mapping as Task 4. Send `POST /{phone_number_id}/messages` with `{"messaging_product": "whatsapp", "recipient_type": "individual", "to", "type", ...}`; image = `POST /{phone_number_id}/media` multipart (`files={"file": (file_name or "image.jpg", content, mimetype)}`, `data={"messaging_product": "whatsapp", "type": mimetype}`) → `id`, then send `{"type": "image", "image": {"id", "caption"}}`; location `{"type": "location", "location": {"latitude", "longitude", "name", "address"}}`; result id from `messages[0].id`. Graph error body `{"error": {"code", "message"}}`: code in `CLOUD_API_OUTSIDE_WINDOW_CODES` → `WhatsAppOutsideWindowError`, else `WhatsAppSendError` with `provider_code=str(code)`. Media: the parser stores the Graph media id in `raw["media_id"]`; `download_media` reads it (missing → `WhatsAppMediaUnavailableError`) and calls `GET /{media_id}` → `url`; the second GET only when `urlsplit(url).scheme == "https"` and the host ends with a suffix in `META_MEDIA_HOST_SUFFIXES`, else `WhatsAppMediaUnavailableError` with no request; 404 on either GET → unavailable. Status: `GET /{phone_number_id}` → `connected = response 2xx`, `state = body.get("status", "")` or `"ok"`. Webhook: HMAC-SHA256 of the raw body with `app_secret`, header `sha256=<hex>`, `secret_matches`; parse `entry[].changes[].value` where `field == "messages"`: `metadata.phone_number_id` → `account`, `contacts[0].profile.name` → `sender_name`, `messages[]` types `text.body`, `image`/`video`/`audio`/`sticker`/`document` (`id` → `raw["media_id"]`, `mime_type`, `caption`, `filename`), `location`, `interactive.button_reply.id` / `interactive.list_reply.id` / `button.payload` → REPLY; `reaction`, `system`, `unsupported`, `statuses` → ignored; anything else → UNKNOWN. `verify_subscription`: `hub.mode == "subscribe"` and `secret_matches(hub.verify_token, verify_token)` → `hub.challenge` (`None` unless all ASCII digits); else `WhatsAppWebhookSignatureError`.

- [ ] **Step 1: Check** `DEFAULT_GRAPH_VERSION` on Meta's changelog page; if unreachable, use the newest version documented in Meta's WhatsApp Cloud API "Get started" page and note it.
- [ ] **Step 2: Write the failing tests**, at least:

```python
async def test_media_url_on_foreign_host_is_refused_without_request() -> None:   # Review Focus 4: url "https://evil.example/x" → unavailable, 1 request only
async def test_media_url_over_http_is_refused() -> None:
async def test_media_second_get_404_is_unavailable() -> None:
async def test_outside_window_code_maps_to_its_error() -> None:                   # 400 {"error": {"code": 131047, ...}}
async def test_other_graph_error_is_send_error_with_code() -> None:
async def test_image_uploads_then_sends_media_id() -> None:                       # two requests, second body image.id == uploaded id
def test_statuses_only_payload_yields_nothing() -> None:
def test_reaction_yields_nothing() -> None:
def test_button_reply_becomes_reply() -> None:
def test_verify_subscription_returns_challenge() -> None:
def test_verify_subscription_wrong_token_is_refused() -> None:
def test_verify_subscription_blank_token_is_refused() -> None:
```

- [ ] **Step 3: Run** the test file — expected: FAIL.
- [ ] **Step 4: Implement**; register `"cloud_api"` in `HARNESSES`.
- [ ] **Step 5: Run** `make check` — expected: green; contract suite covers fake, evolution, zap, cloud_api.
- [ ] **Step 6: Commit** `git commit -m "feat: provider de WhatsApp sobre a Cloud API da Meta"`

---

### Task 7: Docs, README and CHANGELOG

**Files:**
- Create: `docs/recipes/whatsapp-providers.md`, `docs/recipes/whatsapp-providers.en.md`
- Modify: `mkdocs.yml` (both navs, label-sorted under Receitas/Recipes), `docs/reference/messaging.md` + `.en.md` (`::: tempest_integrations.messaging.whatsapp`, `.base`, `.adapters`), `docs/reference/testing.md` + `.en.md` (`::: tempest_integrations.testing.whatsapp`), `README.md` (provider table row + one line in the WhatsApp section), `CHANGELOG.md` (new `## [0.5.0] — <release date>` entry right below `## [Unreleased]` — `make release` refuses to run without a `## [<VERSION>]` heading — with Added — the contract, three adapters, fake and builders, recipe; Changed — `tempest_integrations.errors` is a package, same import path; the `_EnumSafeSchema`/`single_attempt` move is internal and not listed), `docs/index.md` + `.en.md` if they list modules
- Test: existing docs guards

**Interfaces:**
- Consumes: every public name from Tasks 1–6.

Recipe sections (PT-BR; `.en.md` mirrors): the contract through `FakeWhatsAppProvider`; building each adapter from settings (one function `build(name: str) -> WhatsAppProvider`); a webhook endpoint sketch with no framework import (a function taking `body: bytes, headers: dict[str, str]`), routing two numbers by `message.account`; capability check with the location fallback written as consumer code (maps link text); Cloud API `verify_subscription` handshake; the 24h window and `WhatsAppOutsideWindowError`; Evolution's `DATABASE_SAVE_DATA_NEW_MESSAGE=true` for media; `sender` digits as delivered (ninth digit is the consumer's job); a recap. Every code block runs offline (fake or `httpx.MockTransport`) and type-checks.

- [ ] **Step 1: Write** both recipe files and the doc edits.
- [ ] **Step 2: Run** `make check` and `uv run --group docs mkdocs build --strict` — expected: both green.
- [ ] **Step 3: Commit** `git commit -m "docs: receita de WhatsApp com vários provedores"`
