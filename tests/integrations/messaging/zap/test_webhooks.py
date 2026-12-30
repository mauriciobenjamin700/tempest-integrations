"""The zap-api webhook receiver: signature, parsing and status ordering.

The two bodies below are the README examples of the gateway (sections
"Callbacks de status" and "Webhook de entrada"), serialized the way the
gateway serializes them — ``JSON.stringify(row.payload)``, compact. The
signatures were produced by the gateway's **own** ``signPayload``
(``src/utils/signature.ts``, zap-api commit ``d0477d8``) run through
``tsx`` with the secret ``meu-segredo``, so a pass here is a
cross-implementation check, not this package agreeing with itself.
"""

from __future__ import annotations

import hashlib
import hmac
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from tempest_common.security import WebhookSignatureVerifier

from tempest_integrations.messaging.zap import (
    ZAP_INBOUND_EVENT,
    ZAP_WEBHOOK_SIGNATURE_HEADER,
    ZAP_WEBHOOK_SIGNATURE_PREFIX,
    AcceptedResponseStatus,
    ZapChatTypeEnum,
    ZapInboundMediaTypeEnum,
    ZapInboundMessage,
    ZapJidServerEnum,
    ZapOutboundKindEnum,
    ZapStatusCallback,
    ZapWebhookEventEnum,
    is_forward_transition,
    parse_delivery,
    verify_signature,
    webhook_verifier,
)

Route = Callable[[httpx.Request], httpx.Response]
"""A route a service writes, driven through ``httpx.MockTransport``."""

SECRET: str = "meu-segredo"
"""The secret the README registers the webhook with."""

INBOUND_BODY: bytes = (
    '{"event":"message.received","messageId":"ABCD1234",'
    '"from":"5511999999999@s.whatsapp.net","chatKey":"5511999999999",'
    '"pushName":"Fulano","text":"Olá!","mediaType":null,"mediaUrl":null,'
    '"timestamp":"2026-04-21T18:30:00.000Z"}'
).encode()
"""The README's inbound example, as the gateway puts it on the wire."""

INBOUND_SIGNATURE: str = (
    "sha256=6728bcf881a4e6eeeb16e4987d235970d4c406ad8ee365e59e2ea7d68aff0f99"
)
"""``signPayload("meu-segredo", INBOUND_BODY)`` computed by the gateway."""

STATUS_BODY: bytes = (
    b'{"event":"message.delivered","id":"outbound-uuid","consumer":"billing-api",'
    b'"to":"5511999999999","kind":"text","status":"delivered",'
    b'"waMessageId":"WAMID...","error":null,'
    b'"timestamp":"2026-06-27T18:30:00.000Z"}'
)
"""The README's status example, as the gateway puts it on the wire."""

STATUS_SIGNATURE: str = (
    "sha256=2ece7a5f319b5885f563c5bffe9c4f5f91ba2b4e58bc87ae83843daab38b4830"
)
"""``signPayload("meu-segredo", STATUS_BODY)`` computed by the gateway."""


def _sign(body: bytes, secret: str = SECRET) -> str:
    """Sign a body the way the gateway does.

    Args:
        body (bytes): The exact bytes to sign.
        secret (str): The webhook secret.

    Returns:
        str: ``sha256=<hex>``, as the header carries it.
    """
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _app(verifier: WebhookSignatureVerifier | None = None) -> Route:
    """Build a route that verifies the raw body and echoes the delivery.

    Args:
        verifier (WebhookSignatureVerifier | None): The verifier; the README
            secret's when ``None``.

    Returns:
        Route: The route, driven through ``httpx.MockTransport``.
    """
    active = verifier or webhook_verifier(SECRET)

    def hook(request: httpx.Request) -> httpx.Response:
        """Verify, then echo the parsed delivery."""
        signature = request.headers.get(active.header_name, "")
        if not signature.startswith(active.prefix) or not active.verify(
            request.content, signature
        ):
            return httpx.Response(401)
        delivery = parse_delivery(request.content)
        return httpx.Response(
            200,
            json={
                "event_name": delivery.event_name,
                "event": delivery.event.value if delivery.event else None,
                "is_enum": isinstance(delivery.event, ZapWebhookEventEnum),
                "inbound": delivery.inbound.message_id if delivery.inbound else None,
                "status": delivery.status.id if delivery.status else None,
                "keys": sorted(delivery.payload),
                "body_len": len(delivery.body),
            },
        )

    return hook


async def _post(
    body: bytes,
    headers: dict[str, str],
    app: Route | None = None,
) -> httpx.Response:
    """POST a body to the guarded route.

    Args:
        body (bytes): The request body.
        headers (dict[str, str]): The request headers.
        app (Route | None): The app; a default one when ``None``.

    Returns:
        httpx.Response: The response.
    """
    transport = httpx.MockTransport(app or _app())
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        return await client.post("/zap/webhook", content=body, headers=headers)


class TestPortedConstants:
    """Each constant is pinned to the gateway source it was ported from."""

    def test_signature_header(self) -> None:
        """``SIGNATURE_HEADER`` in ``src/utils/signature.ts``."""
        assert ZAP_WEBHOOK_SIGNATURE_HEADER == "x-zap-signature"

    def test_signature_prefix(self) -> None:
        """``signPayload`` returns ``sha256=<hex>``."""
        assert ZAP_WEBHOOK_SIGNATURE_PREFIX == "sha256="

    def test_inbound_event(self) -> None:
        """``INBOUND_EVENT`` in ``src/services/webhook.service.ts``."""
        assert ZAP_INBOUND_EVENT == "message.received"
        assert ZapWebhookEventEnum.MESSAGE_RECEIVED.value == ZAP_INBOUND_EVENT

    def test_event_values(self) -> None:
        """``message.${CallbackStatus}`` plus the inbound event."""
        assert [member.value for member in ZapWebhookEventEnum] == [
            "message.received",
            "message.sent",
            "message.delivered",
            "message.read",
            "message.failed",
        ]

    def test_media_type_values(self) -> None:
        """``NormalizedMediaType`` in ``src/services/message-normalizer.ts``."""
        assert [member.value for member in ZapInboundMediaTypeEnum] == [
            "image",
            "video",
            "audio",
            "document",
            "sticker",
        ]

    def test_outbound_kind_values(self) -> None:
        """``OutboundKind`` in ``src/db/models/outbound-message.model.ts``."""
        assert [member.value for member in ZapOutboundKindEnum] == [
            "text",
            "image",
            "video",
            "audio",
            "document",
            "reaction",
            "status",
            "location",
        ]

    def test_chat_type_values(self) -> None:
        """``ChatType`` in ``src/services/message-normalizer.ts``."""
        assert [member.value for member in ZapChatTypeEnum] == [
            "dm",
            "group",
            "status",
            "newsletter",
            "broadcast",
        ]

    def test_a_group_message_says_who_wrote(self) -> None:
        """The group is ``from_``; the person is ``participant``."""
        message = ZapInboundMessage.model_validate(
            {
                "event": "message.received",
                "session": "default",
                "messageId": "G1",
                "chatType": "group",
                "from": "120363000000000000@g.us",
                "participant": "5511999999999@s.whatsapp.net",
                "participantNumber": "5511999999999",
                "chatKey": None,
                "timestamp": "2026-04-21T18:30:00.000Z",
            }
        )
        assert message.session == "default"
        assert message.chat_type == ZapChatTypeEnum.GROUP
        assert message.participant == "5511999999999@s.whatsapp.net"
        assert message.participant_number == "5511999999999"

    def test_a_chat_type_added_later_is_kept(self) -> None:
        """An unknown kind must not refuse the delivery."""
        message = ZapInboundMessage.model_validate(
            {
                "event": "message.received",
                "messageId": "N1",
                "chatType": "community",
                "from": "1@newsletter",
                "timestamp": "2026-04-21T18:30:00.000Z",
            }
        )
        assert message.chat_type == "community"

    def test_jid_server_values(self) -> None:
        """Baileys' ``JidServer``, 7.0.0-rc14, as a set — order is ours."""
        assert {member.value for member in ZapJidServerEnum} == {
            "c.us",
            "g.us",
            "broadcast",
            "s.whatsapp.net",
            "call",
            "lid",
            "newsletter",
            "bot",
            "hosted",
            "hosted.lid",
        }


class TestVerifier:
    """``webhook_verifier`` agrees with the gateway's ``signPayload``."""

    def test_accepts_the_gateway_signatures(self) -> None:
        """Both signatures came out of the gateway's own code."""
        verifier = webhook_verifier(SECRET)
        assert verifier.verify(INBOUND_BODY, INBOUND_SIGNATURE)
        assert verifier.verify(STATUS_BODY, STATUS_SIGNATURE)

    def test_is_configured_for_zap(self) -> None:
        """Header, algorithm, encoding and prefix are the gateway's."""
        verifier = webhook_verifier(SECRET)
        assert isinstance(verifier, WebhookSignatureVerifier)
        assert verifier.header_name == ZAP_WEBHOOK_SIGNATURE_HEADER
        assert verifier.algorithm == "sha256"
        assert verifier.encoding == "hex"
        assert verifier.prefix == ZAP_WEBHOOK_SIGNATURE_PREFIX

    def test_compares_in_constant_time(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The comparison goes through ``hmac.compare_digest``."""
        calls: list[tuple[str, str]] = []
        real = hmac.compare_digest

        def spy(a: str, b: str) -> bool:
            """Record the call and defer to the real comparison."""
            calls.append((a, b))
            return real(a, b)

        monkeypatch.setattr(
            "tempest_common.security.constant_time.hmac.compare_digest", spy
        )
        assert webhook_verifier(SECRET).verify(INBOUND_BODY, INBOUND_SIGNATURE)
        assert len(calls) == 1


class TestVerifySignature:
    """``verify_signature`` accepts what the gateway sends, and only that."""

    def test_accepts_the_gateway_signatures(self) -> None:
        """Both signatures came out of the gateway's own code."""
        assert verify_signature(INBOUND_BODY, INBOUND_SIGNATURE, SECRET) is True
        assert verify_signature(STATUS_BODY, STATUS_SIGNATURE, SECRET.encode()) is True

    def test_a_bare_digest_is_refused(self) -> None:
        """The verifier alone accepts it; the gateway never sends one."""
        bare: str = INBOUND_SIGNATURE.removeprefix(ZAP_WEBHOOK_SIGNATURE_PREFIX)

        assert webhook_verifier(SECRET).verify(INBOUND_BODY, bare) is True
        assert verify_signature(INBOUND_BODY, bare, SECRET) is False

    @pytest.mark.parametrize("header", ["", "sha256=", "sha512=abc", "SHA256=abc"])
    def test_a_malformed_header_is_refused(self, header: str) -> None:
        """A missing or malformed header is an answer, not an exception."""
        assert verify_signature(INBOUND_BODY, header, SECRET) is False

    def test_another_body_or_secret_is_refused(self) -> None:
        """A signature is worth only for its bytes and its secret."""
        assert verify_signature(STATUS_BODY, INBOUND_SIGNATURE, SECRET) is False
        assert verify_signature(INBOUND_BODY, INBOUND_SIGNATURE, "outro") is False

    @pytest.mark.parametrize("secret", ["", " ", b""])
    def test_an_empty_secret_refuses_everything(self, secret: str | bytes) -> None:
        """An HMAC under an empty key is a digest anyone can compute."""
        key: str = secret.decode() if isinstance(secret, bytes) else secret
        forged: str = _sign(INBOUND_BODY, key)

        assert verify_signature(INBOUND_BODY, forged, secret) is False


class TestSignature:
    """The verifier accepts the gateway's signature and nothing else."""

    async def test_valid_signature_passes(self) -> None:
        """The README inbound body, signed by the gateway, is accepted."""
        response = await _post(
            INBOUND_BODY, {ZAP_WEBHOOK_SIGNATURE_HEADER: INBOUND_SIGNATURE}
        )
        assert response.status_code == 200
        assert response.json()["event"] == "message.received"

    async def test_header_name_is_case_insensitive(self) -> None:
        """The README spells it ``X-Zap-Signature``; both reach the route."""
        response = await _post(STATUS_BODY, {"X-Zap-Signature": STATUS_SIGNATURE})
        assert response.status_code == 200

    @pytest.mark.parametrize(
        ("body", "headers"),
        [
            pytest.param(
                INBOUND_BODY.replace(b"Fulano", b"Ciclano"),
                {ZAP_WEBHOOK_SIGNATURE_HEADER: INBOUND_SIGNATURE},
                id="altered-body",
            ),
            pytest.param(
                INBOUND_BODY,
                {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(INBOUND_BODY, "outro-segredo")},
                id="wrong-secret",
            ),
            pytest.param(INBOUND_BODY, {}, id="missing-header"),
            pytest.param(
                INBOUND_BODY,
                {
                    ZAP_WEBHOOK_SIGNATURE_HEADER: INBOUND_SIGNATURE.removeprefix(
                        "sha256="
                    )
                },
                id="missing-prefix",
            ),
            pytest.param(
                INBOUND_BODY,
                {ZAP_WEBHOOK_SIGNATURE_HEADER: "sha256="},
                id="empty-digest",
            ),
        ],
    )
    async def test_rejected_with_401(
        self, body: bytes, headers: dict[str, str]
    ) -> None:
        """Each tampering answers 401 before the route runs."""
        response = await _post(body, headers)
        assert response.status_code == 401

    async def test_injected_verifier(self) -> None:
        """A verifier passed in replaces the one built from ``secret``."""
        app = _app(verifier=webhook_verifier("rotated"))
        response = await _post(
            INBOUND_BODY,
            {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(INBOUND_BODY, "rotated")},
            app=app,
        )
        assert response.status_code == 200


class TestParsing:
    """Both README payloads parse field by field."""

    async def test_inbound_readme_payload(self) -> None:
        """Every field of the README inbound example."""
        message = ZapInboundMessage.model_validate_json(INBOUND_BODY)
        assert message.event == ZapWebhookEventEnum.MESSAGE_RECEIVED
        assert message.message_id == "ABCD1234"
        assert message.from_ == "5511999999999@s.whatsapp.net"
        assert message.chat_key == "5511999999999"
        assert message.push_name == "Fulano"
        assert message.text == "Olá!"
        assert message.media_type is None
        assert message.media_url is None
        assert message.timestamp == datetime(2026, 4, 21, 18, 30, tzinfo=UTC)

    async def test_status_readme_payload(self) -> None:
        """Every field of the README status example."""
        callback = ZapStatusCallback.model_validate_json(STATUS_BODY)
        assert callback.event == ZapWebhookEventEnum.MESSAGE_DELIVERED
        assert callback.id == "outbound-uuid"
        assert callback.consumer == "billing-api"
        assert callback.to == "5511999999999"
        assert callback.kind == "text"
        assert callback.status == AcceptedResponseStatus.DELIVERED
        assert callback.wa_message_id == "WAMID..."
        assert callback.error is None
        assert callback.timestamp == datetime(2026, 6, 27, 18, 30, tzinfo=UTC)

    async def test_serializes_back_to_the_wire_names(self) -> None:
        """``by_alias`` writes the camelCase the gateway sent."""
        message = ZapInboundMessage.model_validate_json(INBOUND_BODY)
        dumped = message.model_dump(by_alias=True)
        assert {
            "messageId",
            "from",
            "chatKey",
            "pushName",
            "mediaType",
            "mediaUrl",
        } <= set(dumped)

    async def test_text_is_not_stripped(self) -> None:
        """What the person typed reaches the service unchanged."""
        message = ZapInboundMessage.model_validate(
            {
                "event": "message.received",
                "messageId": "X",
                "from": "5511999999999@s.whatsapp.net",
                "text": "  indentado\n",
                "timestamp": "2026-04-21T18:30:00.000Z",
            }
        )
        assert message.text == "  indentado\n"

    async def test_null_chat_key_and_lost_media(self) -> None:
        """A group message whose audio download failed still parses."""
        body = (
            b'{"event":"message.received","messageId":"G1",'
            b'"from":"120363000000000000@g.us","chatKey":null,"pushName":null,'
            b'"text":null,"mediaType":"audio","mediaUrl":null,'
            b'"timestamp":"2026-04-21T18:30:00.000Z"}'
        )
        response = await _post(body, {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(body)})
        assert response.status_code == 200
        assert response.json()["event"] == "message.received"
        assert response.json()["inbound"] == "G1"
        message = ZapInboundMessage.model_validate_json(body)
        assert message.chat_key is None
        assert message.media_type == ZapInboundMediaTypeEnum.AUDIO
        assert message.media_url is None


class TestFromServer:
    """``ZapInboundMessage.from_server`` names the kind of address."""

    @staticmethod
    def _message(from_: str) -> ZapInboundMessage:
        """Build a text message from ``from_``.

        Args:
            from_ (str): The raw JID.

        Returns:
            ZapInboundMessage: The validated message.
        """
        return ZapInboundMessage.model_validate(
            {
                "event": "message.received",
                "messageId": "M1",
                "from": from_,
                "text": "oi",
                "timestamp": "2026-04-21T18:30:00.000Z",
            }
        )

    @pytest.mark.parametrize(
        ("from_", "expected"),
        [
            ("5511999999999@s.whatsapp.net", ZapJidServerEnum.USER),
            ("5511999999999:12@s.whatsapp.net", ZapJidServerEnum.USER),
            ("123456789012345@lid", ZapJidServerEnum.LID),
            ("120363000000000000@g.us", ZapJidServerEnum.GROUP),
            ("status@broadcast", ZapJidServerEnum.BROADCAST),
            ("120363000000000000@newsletter", ZapJidServerEnum.NEWSLETTER),
            ("123@hosted.lid", ZapJidServerEnum.HOSTED_LID),
        ],
    )
    def test_known_servers(self, from_: str, expected: ZapJidServerEnum) -> None:
        """Every server the gateway can forward maps to its member."""
        assert self._message(from_).from_server is expected

    @pytest.mark.parametrize("from_", ["5511999999999", "x@example.com", ""])
    def test_unknown_or_missing_server_is_none(self, from_: str) -> None:
        """No ``@``, or a server Baileys does not define, is ``None``."""
        assert self._message(from_).from_server is None

    def test_not_serialized(self) -> None:
        """A property, not a field: the wire shape is unchanged."""
        dumped = self._message("1@g.us").model_dump(by_alias=True)
        assert "from_server" not in dumped
        assert "fromServer" not in dumped


class TestOutboundKind:
    """``ZapStatusCallback.kind`` stays ``str`` and compares to the enum."""

    def test_compares_with_the_enum(self) -> None:
        """The README status example is a ``text`` send."""
        callback = ZapStatusCallback.model_validate_json(STATUS_BODY)
        assert callback.kind == ZapOutboundKindEnum.TEXT

    async def test_unknown_kind_still_dispatches(self) -> None:
        """A kind the gateway adds later does not drop the status."""
        body = STATUS_BODY.replace(b'"kind":"text"', b'"kind":"poll"')
        response = await _post(body, {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(body)})
        assert response.status_code == 200
        assert response.json()["event"] == "message.delivered"
        assert response.json()["status"] == "outbound-uuid"


class TestDispatch:
    """The delivery is parsed by ``event``, and never 500s on the unknown."""

    async def test_inbound_lands_on_inbound(self) -> None:
        """``message.received`` fills ``inbound`` and nothing else."""
        response = await _post(
            INBOUND_BODY, {ZAP_WEBHOOK_SIGNATURE_HEADER: INBOUND_SIGNATURE}
        )
        payload = response.json()
        assert payload["is_enum"] is True
        assert payload["inbound"] == "ABCD1234"
        assert payload["status"] is None
        assert payload["body_len"] == len(INBOUND_BODY)

    async def test_status_lands_on_status(self) -> None:
        """``message.delivered`` fills ``status`` and nothing else."""
        response = await _post(
            STATUS_BODY, {ZAP_WEBHOOK_SIGNATURE_HEADER: STATUS_SIGNATURE}
        )
        payload = response.json()
        assert payload["event"] == "message.delivered"
        assert payload["status"] == "outbound-uuid"
        assert payload["inbound"] is None

    async def test_unknown_event_keeps_its_name(self) -> None:
        """A gateway release with a new event must not 500 the receiver."""
        body = b'{"event":"message.edited","messageId":"E1"}'
        response = await _post(body, {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(body)})
        assert response.status_code == 200
        payload = response.json()
        assert payload["event_name"] == "message.edited"
        assert payload["event"] is None
        assert payload["keys"] == ["event", "messageId"]

    async def test_known_event_with_unmodelled_body(self) -> None:
        """A body that does not match its model comes back with ``event=None``."""
        body = b'{"event":"message.received","messageId":"V1"}'
        response = await _post(body, {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(body)})
        assert response.status_code == 200
        payload = response.json()
        assert payload["event_name"] == "message.received"
        assert payload["event"] is None
        assert payload["inbound"] is None

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b"not json at all", id="text"),
            pytest.param(b"\xff\xfe\x00", id="not-utf8"),
            pytest.param(b"[1, 2, 3]", id="json-array"),
            pytest.param(b"", id="empty"),
        ],
    )
    async def test_verified_non_json_body_does_not_raise(self, body: bytes) -> None:
        """It verified, so the gateway sent it; ``payload`` stays empty."""
        response = await _post(body, {ZAP_WEBHOOK_SIGNATURE_HEADER: _sign(body)})
        assert response.status_code == 200
        payload = response.json()
        assert payload["event"] is None
        assert payload["event_name"] == ""
        assert payload["keys"] == []
        assert payload["body_len"] == len(body)


class TestForwardTransition:
    """``is_forward_transition`` never lets a late callback regress state."""

    @pytest.mark.parametrize(
        ("current", "new"),
        [
            (None, AcceptedResponseStatus.SENT),
            (None, AcceptedResponseStatus.FAILED),
            (AcceptedResponseStatus.QUEUED, AcceptedResponseStatus.SENDING),
            (AcceptedResponseStatus.SENDING, AcceptedResponseStatus.SENT),
            (AcceptedResponseStatus.SENT, AcceptedResponseStatus.DELIVERED),
            (AcceptedResponseStatus.DELIVERED, AcceptedResponseStatus.READ),
            (AcceptedResponseStatus.SENT, AcceptedResponseStatus.READ),
            (AcceptedResponseStatus.QUEUED, AcceptedResponseStatus.FAILED),
            (AcceptedResponseStatus.SENDING, AcceptedResponseStatus.FAILED),
            (AcceptedResponseStatus.SENT, AcceptedResponseStatus.FAILED),
        ],
    )
    def test_forward(
        self, current: AcceptedResponseStatus | None, new: AcceptedResponseStatus
    ) -> None:
        """Up the ladder, or into ``failed`` before the message arrived."""
        assert is_forward_transition(current, new) is True

    @pytest.mark.parametrize(
        ("current", "new"),
        [
            (AcceptedResponseStatus.READ, AcceptedResponseStatus.DELIVERED),
            (AcceptedResponseStatus.DELIVERED, AcceptedResponseStatus.SENT),
            (AcceptedResponseStatus.SENT, AcceptedResponseStatus.QUEUED),
        ],
    )
    def test_regression(
        self, current: AcceptedResponseStatus, new: AcceptedResponseStatus
    ) -> None:
        """A late ``delivered`` after ``read`` is the case the gateway still sends."""
        assert is_forward_transition(current, new) is False

    @pytest.mark.parametrize("status", list(AcceptedResponseStatus))
    def test_repetition(self, status: AcceptedResponseStatus) -> None:
        """A retried delivery of the same status is not a transition."""
        assert is_forward_transition(status, status) is False

    @pytest.mark.parametrize("new", list(AcceptedResponseStatus))
    def test_failed_is_terminal(self, new: AcceptedResponseStatus) -> None:
        """No receipt resurrects a failed send."""
        assert is_forward_transition(AcceptedResponseStatus.FAILED, new) is False

    @pytest.mark.parametrize(
        "current", [AcceptedResponseStatus.DELIVERED, AcceptedResponseStatus.READ]
    )
    def test_failed_does_not_overwrite_an_arrival(
        self, current: AcceptedResponseStatus
    ) -> None:
        """``delivered``/``read`` already prove the message arrived."""
        assert is_forward_transition(current, AcceptedResponseStatus.FAILED) is False

    def test_accepts_the_stored_string_value(self) -> None:
        """A ``BaseSchema`` field stores the value, so ``str`` must work."""
        callback = ZapStatusCallback.model_validate_json(STATUS_BODY)
        assert isinstance(callback.status, str)
        assert is_forward_transition("sent", callback.status) is True
        assert is_forward_transition("read", callback.status) is False

    def test_rejects_an_unknown_status(self) -> None:
        """A typo is an error, not a silent ``False``."""
        with pytest.raises(ValueError):
            is_forward_transition("sent", "delivred")


class TestImportingIsCheap:
    """The hand-written half keeps the namespace import model-free."""

    def test_importing_zap_leaves_schemas_unloaded(self) -> None:
        """``webhooks`` builds over ``schemas``, so it must resolve lazily too.

        Run in a subprocess because ``sys.modules`` is global and this
        session has already imported both.
        """
        code = (
            "import sys;"
            "import tempest_integrations.messaging.zap as zap;"
            "assert zap is not None;"
            "print(sorted(n for n in sys.modules"
            " if n.endswith(('zap.schemas', 'zap.webhooks'))))"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parents[4],
        )
        assert result.stdout.strip() == "[]"

    def test_first_access_resolves_the_hand_written_name(self) -> None:
        """Reaching a hand-written name loads ``webhooks`` on demand."""
        code = (
            "import sys;"
            "from tempest_integrations.messaging.zap import"
            " parse_delivery;"
            "print(parse_delivery.__module__)"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout.strip() == ("tempest_integrations.messaging.zap.webhooks")
