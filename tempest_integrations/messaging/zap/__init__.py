"""zap-api — the in-house WhatsApp gateway.

Everything below ``client`` and ``schemas`` is generated from
``vendor/zap-openapi.yaml`` by ``scripts/regen_zap.py`` and checked in.
Editing either file by hand is caught by
``tests/integrations/messaging/zap/test_generated_drift.py``.

.. code-block:: python

    from tempest_common.http import HTTPClient
    from tempest_integrations.messaging.zap import (
        AcceptedResponseStatus,
        SendTextRequest,
        ZapClient,
    )

    http: HTTPClient = HTTPClient(
        base_url="http://127.0.0.1:3000",
        default_headers={"x-api-key": "<your key>"},
    )
    client: ZapClient = ZapClient(http)
    accepted = await client.send_text(
        body=SendTextRequest(to="5511999999999", text="oi"),
        idempotency_key="4f1c…",
    )
    assert accepted.status == AcceptedResponseStatus.QUEUED

Two things the generated surface does not say, each measured against the
document this package was generated from.

**A send is asynchronous.** ``send_text`` and its siblings answer ``202``
with :class:`AcceptedResponse` — the row that was enqueued, not a delivery.
``status`` walks ``queued → sending → sent → delivered → read`` (or
``failed``), and those transitions arrive on the gateway's webhook — the
same URL that receives incoming messages.

**Retries need the idempotency key.** Because the send is asynchronous, a
lost ``202`` leaves the caller unable to tell whether the message was
enqueued. Pass a fresh ``idempotency_key`` per message and reuse it when
retrying that same message: the second call answers with the original row
and ``deduped=True`` instead of sending twice. The key is scoped to the
consumer and stays claimed while the row exists, so reusing an old key for
a *new* message answers ``deduped=True`` and sends nothing.

Authentication is the ``x-api-key`` header, and only that header. Set it
once as a default on the ``HTTPClient``; ``idempotency_key`` does not
authenticate anything.

**The webhook is the hand-written half.** The specification describes it
in prose and declares no ``webhooks`` block and no ``callbacks``, so
nothing can be generated; ``webhooks.py`` is ported from the gateway's code
instead. :func:`verify_signature` checks the HMAC over the raw body, and
:func:`parse_delivery` reads a verified body into a
:class:`ZapWebhookDelivery`, already parsed into :class:`ZapInboundMessage`
or :class:`ZapStatusCallback` by ``event``:

.. code-block:: python

    from tempest_integrations.messaging.zap import (
        ZAP_WEBHOOK_SIGNATURE_HEADER,
        parse_delivery,
        verify_signature,
    )

    signature = headers.get(ZAP_WEBHOOK_SIGNATURE_HEADER)
    if not verify_signature(body, signature, secret):
        ...  # answer 401
    delivery = parse_delivery(body)
    if delivery.inbound is not None:
        ...  # a message arrived

:func:`parse_delivery` verifies nothing. Answer ``2xx`` to every delivery the
signature accepts, an event this version does not model included: on any other
status the gateway sends the same bytes again. Status notifications can arrive
out of order and more than once; apply one only when
:func:`is_forward_transition` says it advances the stored state.
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tempest_integrations.messaging.zap.client import *  # noqa: F403
    from tempest_integrations.messaging.zap.http_client import (
        ZAP_API_KEY_HEADER as ZAP_API_KEY_HEADER,
    )
    from tempest_integrations.messaging.zap.http_client import (
        zap_http_client as zap_http_client,
    )
    from tempest_integrations.messaging.zap.schemas import *  # noqa: F403
    from tempest_integrations.messaging.zap.webhooks import (
        ZAP_INBOUND_EVENT as ZAP_INBOUND_EVENT,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZAP_WEBHOOK_SIGNATURE_HEADER as ZAP_WEBHOOK_SIGNATURE_HEADER,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZAP_WEBHOOK_SIGNATURE_PREFIX as ZAP_WEBHOOK_SIGNATURE_PREFIX,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapChatTypeEnum as ZapChatTypeEnum,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapInboundMediaTypeEnum as ZapInboundMediaTypeEnum,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapInboundMessage as ZapInboundMessage,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapJidServerEnum as ZapJidServerEnum,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapOutboundKindEnum as ZapOutboundKindEnum,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapSignatureVerifier as ZapSignatureVerifier,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapStatusCallback as ZapStatusCallback,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapWebhookDelivery as ZapWebhookDelivery,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        ZapWebhookEventEnum as ZapWebhookEventEnum,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        is_forward_transition as is_forward_transition,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        parse_delivery as parse_delivery,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        verify_signature as verify_signature,
    )
    from tempest_integrations.messaging.zap.webhooks import (
        webhook_verifier as webhook_verifier,
    )

_HAND_WRITTEN: dict[str, str] = {
    "ZAP_API_KEY_HEADER": "http_client",
    "ZAP_INBOUND_EVENT": "webhooks",
    "ZAP_WEBHOOK_SIGNATURE_HEADER": "webhooks",
    "ZAP_WEBHOOK_SIGNATURE_PREFIX": "webhooks",
    "ZapChatTypeEnum": "webhooks",
    "ZapInboundMediaTypeEnum": "webhooks",
    "ZapInboundMessage": "webhooks",
    "ZapJidServerEnum": "webhooks",
    "ZapOutboundKindEnum": "webhooks",
    "ZapSignatureVerifier": "webhooks",
    "ZapStatusCallback": "webhooks",
    "ZapWebhookDelivery": "webhooks",
    "ZapWebhookEventEnum": "webhooks",
    "is_forward_transition": "webhooks",
    "parse_delivery": "webhooks",
    "verify_signature": "webhooks",
    "webhook_verifier": "webhooks",
    "zap_http_client": "http_client",
}
"""Names this package defines itself, mapped to the submodule that has them.

``scripts/regen_zap.py`` reads the keys of this mapping to compute the
``__all__`` the generated modules have to be published with.
"""

_HAND_WRITTEN_MODULES: tuple[str, ...] = tuple(dict.fromkeys(_HAND_WRITTEN.values()))
"""Submodules holding every name in :data:`_HAND_WRITTEN`, deduplicated.

Derived from the mapping rather than written out, so a submodule added to
:data:`_HAND_WRITTEN` is reachable as an attribute of the package without a
second edit.
"""

_GENERATED_MODULES: tuple[str, ...] = ("schemas", "client")
"""Submodules holding the generated code, in dependency order."""


def _generated_names() -> dict[str, str]:
    """Map every generated name to the submodule that defines it.

    Returns:
        dict[str, str]: ``{name: submodule}``, built by importing the
        generated modules. Called only from :func:`__getattr__` and
        :func:`__dir__`, so importing this package does not trigger it.

    Imports go through :func:`importlib.import_module` rather than
    ``from . import schemas``. The ``from`` form asks the **package** for
    the attribute, which lands back in :func:`__getattr__`, which calls
    this — unbounded recursion, and the traceback blames the last frame
    rather than the loop.
    """
    from importlib import import_module

    mapping: dict[str, str] = {}
    for module_name in _GENERATED_MODULES:
        module = import_module(f"{__name__}.{module_name}")
        mapping.update(dict.fromkeys(module.__all__, module_name))
    return mapping


if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        """Resolve a generated or hand-written name, or a submodule, on first access.

        Args:
            name (str): The attribute being looked up.

        Returns:
            Any: The class, function, constant, client or submodule.

        Raises:
            AttributeError: If no submodule of this package defines ``name``.
        """
        from importlib import import_module

        if name in (*_GENERATED_MODULES, *_HAND_WRITTEN_MODULES):
            module = import_module(f"{__name__}.{name}")
            globals()[name] = module
            return module

        module_name: str | None = _HAND_WRITTEN.get(name)
        if module_name is None:
            module_name = _generated_names().get(name)
        if module_name is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        value = getattr(import_module(f"{__name__}.{module_name}"), name)
        globals()[name] = value
        return value


def __dir__() -> list[str]:
    """List everything importable from this package.

    Returns:
        list[str]: Hand-written names plus every generated one, sorted, so
        autocompletion and ``help()`` see the whole surface.
    """
    return sorted({*_HAND_WRITTEN, *_generated_names()})


__all__: list[str] = [
    "DEFAULT_BASE_URL",
    "ZAP_API_KEY_HEADER",
    "ZAP_INBOUND_EVENT",
    "ZAP_WEBHOOK_SIGNATURE_HEADER",
    "ZAP_WEBHOOK_SIGNATURE_PREFIX",
    "AcceptedResponse",
    "AcceptedResponseStatus",
    "CheckNumberResponse",
    "ErrorResponse",
    "GroupChangesResponse",
    "GroupDetailResponse",
    "GroupHistoryAcceptedResponse",
    "GroupHistoryRequest",
    "GroupListResponse",
    "GroupMember",
    "GroupMessage",
    "GroupMessagePageResponse",
    "GroupSender",
    "GroupSendersResponse",
    "GroupSummary",
    "HistoryMessage",
    "HistoryMessageDirection",
    "HistoryResponse",
    "MessageLocation",
    "QrResponse",
    "ReactionRequest",
    "ReadRequest",
    "SendAudioBase64Request",
    "SendAudioRequest",
    "SendDocumentBase64Request",
    "SendDocumentRequest",
    "SendImageBase64Request",
    "SendImageRequest",
    "SendLocationRequest",
    "SendStatusRequest",
    "SendTextRequest",
    "SendVideoBase64Request",
    "SendVideoRequest",
    "SessionStartResponse",
    "SessionStatusResponse",
    "SessionStatusResponseStatus",
    "TypingRequest",
    "TypingRequestState",
    "UploadAudioForm",
    "UploadDocumentForm",
    "UploadImageForm",
    "UploadVideoForm",
    "ZapChatTypeEnum",
    "ZapClient",
    "ZapInboundMediaTypeEnum",
    "ZapInboundMessage",
    "ZapJidServerEnum",
    "ZapOutboundKindEnum",
    "ZapSignatureVerifier",
    "ZapStatusCallback",
    "ZapWebhookDelivery",
    "ZapWebhookEventEnum",
    "is_forward_transition",
    "parse_delivery",
    "verify_signature",
    "webhook_verifier",
    "zap_http_client",
]
