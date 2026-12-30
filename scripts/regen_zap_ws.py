"""Regenerate the zap-api WebSocket client from its AsyncAPI document.

The sibling of :mod:`scripts.regen_zap`, for the half OpenAPI cannot
describe. The gateway serves two documents — ``/openapi.json`` for the HTTP
routes and ``/asyncapi.json`` for the socket — because no single format
covers a connection that stays open and speaks both ways.

The document is vendored for the same reason the OpenAPI one is: there is no
canonical public URL for it, it is ours and served from wherever the gateway
runs, so the checked-in file is the authority and ``SPEC_SHA256`` records
which bytes this checkout generated from.

Usage::

    make zap-ws-fetch    # refresh the vendored document from a gateway
    make zap-ws-regen    # regenerate from the vendored document, offline
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml
from generated_text import adopt, edit

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
"""Repository root, resolved from this file."""

SPEC_PATH: Path = REPO_ROOT / "vendor" / "zap-asyncapi.yaml"
"""Vendored document. Committed, and the authority for a regeneration."""

DEFAULT_SPEC_URL: str = "http://127.0.0.1:3000/asyncapi.json"
"""Where a locally running gateway serves it."""

SPEC_URL_ENV: str = "ZAP_ASYNCAPI_URL"
"""Environment variable overriding :data:`DEFAULT_SPEC_URL`."""

SPEC_SHA256: str = "e1d742aa7dda65fbbe9c2faeadec7b023df4545df942c26e0510a28501c48e8f"
"""Hex sha256 of the vendored file, printed by ``--fetch`` to be pasted here."""

READ_TIMEOUT_SECONDS: float = 10.0
"""Timeout for the fetch."""

PACKAGE_DIR: Path = REPO_ROOT / "tempest_integrations" / "messaging" / "zap_ws"
"""Where the generated package lands."""

OPTIONAL_PAYLOAD_FIELDS: tuple[str, ...] = (
    "session",
    "chatType",
    "participant",
    "participantNumber",
    "pushName",
    "location",
)
"""Fields of the message payload the document requires and the client does not.

A gateway deployed before they existed omits them, and requiring them would
refuse every message it sends.
"""

GENERATED_FILES: tuple[str, ...] = ("schemas.py", "stream.py", "__init__.py")
"""What the generator owns here."""

STREAM_EDITS: tuple[tuple[str, str], ...] = (
    (
        "from websockets.asyncio.client import ClientConnection, connect\n",
        """try:
    from websockets.asyncio.client import ClientConnection, connect
except ImportError as error:
    raise ImportError(
        "The zap WebSocket client requires websockets. "
        "Install with `pip install tempest-integrations[zap-ws]`."
    ) from error
""",
    ),
    (
        '''    """Raised for an inbound frame the document does not declare.

    Carries the payload so a caller can log what actually arrived. A
    server that grows a frame the checked-in document predates is the
    common cause, and the fix is to regenerate.
    """
''',
        '''    """Raised for an inbound message that is not a declared frame.

    Carries the payload so a caller can log what actually arrived. A
    server that grows a frame the checked-in document predates is the
    common cause, and the fix is to regenerate. For a message that is not
    JSON, `tag` is `None` and `payload` is the message as it arrived.
    """
''',
    ),
    (
        "            payload (Any): The decoded frame.\n",
        "            payload (Any): The decoded frame, or the message itself\n"
        "                when it is not JSON.\n",
    ),
    (
        "        self.payload: Any = payload\n\n\n",
        '''        self.payload: Any = payload


class _ZapStreamNotJsonError(ZapStreamFrameError, json.JSONDecodeError):
    """Raised for an inbound message that is not JSON.

    It is both errors, so `except json.JSONDecodeError` catches it too.
    """

    def __init__(self, payload: str | bytes, error: Exception) -> None:
        """Initialize.

        Args:
            payload (str | bytes): The message as it arrived.
            error (Exception): What `json.loads` raised. Its message and
                position are kept when it is a `json.JSONDecodeError`.
        """
        text = payload if isinstance(payload, str) else payload.decode(errors="replace")
        decoding = error if isinstance(error, json.JSONDecodeError) else None
        json.JSONDecodeError.__init__(
            self,
            decoding.msg if decoding else f"{type(error).__name__}: {error}",
            decoding.doc if decoding else text,
            decoding.pos if decoding else 0,
        )
        self.tag = None
        self.payload = payload


def _decode(message: str | bytes) -> ZapStreamServerFrame:
    """Parse one message off the wire.

    Args:
        message (str | bytes): The message as it arrived.

    Returns:
        ZapStreamServerFrame: The parsed frame.

    Raises:
        ZapStreamFrameError: For a message that is not JSON, or whose
            `type` the document does not declare.
        pydantic.ValidationError: For a declared `type` whose fields do not
            match.
    """
    try:
        raw: Any = json.loads(message)
    except (ValueError, RecursionError) as error:
        raise _ZapStreamNotJsonError(message, error) from error
    tag = raw.get("type") if isinstance(raw, dict) else None
    model = _INBOUND_FRAMES.get(tag) if isinstance(tag, str) else None
    if model is None:
        raise ZapStreamFrameError(tag, raw)
    return model.model_validate(raw)


''',
    ),
    (
        '''            ZapStreamFrameError: For a frame whose
                `type` the document does not declare.
        """
        raw: Any = json.loads(await self.socket.recv())
        tag = raw.get("type") if isinstance(raw, dict) else None
        model = _INBOUND_FRAMES.get(tag) if isinstance(tag, str) else None
        if model is None:
            raise ZapStreamFrameError(tag, raw)
        return model.model_validate(raw)
''',
        '''            ZapStreamFrameError: For a message that is not JSON, or whose
                `type` the document does not declare. The connection stays
                open, and the next call reads the next message.
            pydantic.ValidationError: For a declared `type` whose fields do
                not match.
            websockets.exceptions.ConnectionClosed: When the connection is
                closed, whatever the code.
        """
        return _decode(await self.socket.recv())
''',
    ),
    (
        '''            ZapStreamServerFrame: Each parsed frame, until the socket
                closes.
        """
        async for _ in self.socket:
            raw: Any = json.loads(_)
            tag = raw.get("type") if isinstance(raw, dict) else None
            model = _INBOUND_FRAMES.get(tag) if isinstance(tag, str) else None
            if model is None:
                raise ZapStreamFrameError(tag, raw)
            yield model.model_validate(raw)
''',
        '''            ZapStreamServerFrame: Each parsed frame, until the server closes
                the connection with `1000` or `1001`.

        Raises:
            ZapStreamFrameError: For a message that is not JSON, or whose
                `type` the document does not declare. The connection stays
                open, and iterating again reads on.
            pydantic.ValidationError: For a declared `type` whose fields do
                not match.
            websockets.exceptions.ConnectionClosedError: When the server
                closes with any other code, or the connection drops.
        """
        async for message in self.socket:
            yield _decode(message)
''',
    ),
)
"""What ``stream.py`` says here and the generator does not write.

Each pair is the generator's text, which occurs once, and what replaces it.
"""


def spec_url() -> str:
    """Return the URL to fetch the document from.

    Returns:
        str: :data:`SPEC_URL_ENV` when set, otherwise
        :data:`DEFAULT_SPEC_URL`.
    """
    return os.environ.get(SPEC_URL_ENV) or DEFAULT_SPEC_URL


def spec_digest() -> str:
    """Hash the vendored document as it sits on disk.

    Returns:
        str: Hex sha256 of the file's bytes.

    Raises:
        FileNotFoundError: If the vendored document is missing.
    """
    return hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()


def fetch_spec() -> tuple[int, str]:
    """Read the running gateway's document over the vendored one.

    Returns:
        tuple[int, str]: Bytes written and their hex sha256, printed so it
        can be pasted into :data:`SPEC_SHA256` in the same commit.

    Raises:
        SystemExit: If the gateway cannot be reached, answers something
            that is not an AsyncAPI 3 document, or serves one that does not
            declare whose point of view its actions record. Vendoring any
            of those would fail later and further from the cause.
    """
    url = spec_url()
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=READ_TIMEOUT_SECONDS) as response:
            payload: bytes = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SystemExit(
            f"could not read {url}: {exc}. Start the gateway with "
            f"DOCS_ENABLED=true, or point {SPEC_URL_ENV} at a running one."
        ) from exc
    try:
        document: Any = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{url} did not serve JSON") from exc
    if not isinstance(document, dict) or not str(
        document.get("asyncapi", "")
    ).startswith("3."):
        raise SystemExit(f"{url} is not an AsyncAPI 3 document")
    if document.get("x-tempest-perspective") != "server":
        raise SystemExit(
            f"{url} does not declare `x-tempest-perspective: server`, so its "
            f"`action` fields cannot be inverted with confidence."
        )

    rendered = yaml.safe_dump(
        document, sort_keys=False, allow_unicode=True, width=100
    ).encode("utf-8")
    SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    SPEC_PATH.write_bytes(rendered)
    return len(rendered), hashlib.sha256(rendered).hexdigest()


def to_common_runtime(source: str) -> str:
    """Point a generated module's imports at ``tempest-common``.

    The OpenAPI emitter takes ``runtime=ClientRuntimeEnum.COMMON``; the
    AsyncAPI one has no such option yet, so its two import lines are swapped
    here. Nothing else in the module changes.

    Args:
        source (str): The module as the AsyncAPI generator wrote it.

    Returns:
        str: The module importing ``BaseSchema`` and ``BaseStrEnum`` from
        ``tempest-common``.

    Raises:
        ValueError: When an import of ``tempest_fastapi_sdk`` is left over,
            which means the generator started importing something this swap
            does not know.
    """
    swapped = source.replace(
        "from tempest_fastapi_sdk import BaseSchema\n"
        "from tempest_fastapi_sdk.core import BaseStrEnum\n",
        "from tempest_common.enums import BaseStrEnum\n"
        "from tempest_common.schemas import BaseSchema\n",
    )
    if "from tempest_fastapi_sdk" in swapped:
        raise ValueError("the generated module still imports tempest_fastapi_sdk")
    return swapped


def relax(document: dict[str, Any]) -> dict[str, Any]:
    """Stop requiring :data:`OPTIONAL_PAYLOAD_FIELDS`.

    Args:
        document (dict[str, Any]): The vendored document.

    Returns:
        dict[str, Any]: The same document, changed in place.

    Raises:
        ValueError: When the document no longer requires one of them, so a
            refresh cannot leave a stale name in the list.
    """
    payload = document["components"]["schemas"]["ServerMessageFrame"]["properties"][
        "payload"
    ]
    stale = set(OPTIONAL_PAYLOAD_FIELDS) - set(payload["required"])
    if stale:
        raise ValueError(f"the document does not require {sorted(stale)}")
    payload["required"] = [
        name for name in payload["required"] if name not in OPTIONAL_PAYLOAD_FIELDS
    ]
    return document


def regenerate(destination: Path) -> list[Path]:
    """Generate the zap WebSocket modules into ``destination``.

    Args:
        destination (Path): Directory to write :data:`GENERATED_FILES`
            into. Created if missing.

    Returns:
        list[Path]: The files written.
    """
    from tempest_fastapi_sdk.asyncapi.generate import generate_stream

    with tempfile.TemporaryDirectory() as staging:
        relaxed = Path(staging) / SPEC_PATH.name
        relaxed.write_text(
            yaml.safe_dump(
                relax(yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))),
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        result = generate_stream(
            str(relaxed), out=destination, name="zap", run_format=True
        )
    for path in result.written:
        source: str = adopt(
            to_common_runtime(path.read_text(encoding="utf-8")), "zap-ws-regen"
        )
        if path.name == "stream.py":
            source = edit(source, STREAM_EDITS)
        path.write_text(source, encoding="utf-8")
    return list(result.written)


def main() -> int:
    """Run the script.

    Returns:
        int: Process exit code — ``0`` on success.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch",
        action="store_true",
        help=f"refresh {SPEC_PATH.name} from {SPEC_URL_ENV} (default: "
        f"{DEFAULT_SPEC_URL}) before regenerating",
    )
    arguments = parser.parse_args()

    if arguments.fetch:
        written, digest = fetch_spec()
        print(f"fetched {spec_url()} -> {SPEC_PATH.name} ({written} bytes)")
        print(f"  sha256 {digest}")
        if SPEC_SHA256 and digest != SPEC_SHA256:
            print(f"  changed from the pinned {SPEC_SHA256}")
        print("  paste it into SPEC_SHA256 in the same commit")

    print(f"spec    {SPEC_PATH.name} sha256 {spec_digest()}")
    for path in regenerate(PACKAGE_DIR):
        print(f"wrote   {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
