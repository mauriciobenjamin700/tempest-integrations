---
description: "Upload and look up files in Google Drive with a service account, from the Cloud Console to the errors, with no framework."
---

# Google Drive

`GoogleDriveClient` calls the Drive API v3 with a **service account** token:
no user sign-in. It uploads (resumable), lists, reads metadata, deletes and
creates folders. It does **not** download a file's content.

```bash
uv add "tempest-integrations[google-drive]"
```

The upload backend and the OAuth sign-in router live in `tempest-fastapi-sdk`
([recipe](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/recipes/google-drive/)).

## The service account

1. In the [Google Cloud Console](https://console.cloud.google.com/), enable the
   **Google Drive API** on the project.
2. Create a service account (no IAM role) and download a **JSON** key.
3. Share the folder, or the Shared Drive, with the key's `client_email`. The
   account only sees what was shared with it.

!!! warning "The JSON is a password"
    Keep it in your secret manager, never in the repository.

## Upload and read

The example generates an RSA key on the spot and replaces the network with an
`httpx.MockTransport`. In production, replace the first part with
`ServiceAccountCredentials.from_file("drive-sa.json")` and drop `transport=`.

```python
import asyncio
from collections.abc import AsyncIterator

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from tempest_integrations.errors import GoogleDriveError
from tempest_integrations.storage.google_drive import (
    GoogleDriveClient,
    GoogleDriveFile,
    ServiceAccountCredentials,
    ServiceAccountTokenProvider,
)

pem: str = (
    rsa.generate_private_key(public_exponent=65537, key_size=2048)
    .private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    .decode()
)
credentials: ServiceAccountCredentials = ServiceAccountCredentials.from_info(
    {"type": "service_account", "client_email": "up@x.iam", "private_key": pem}
)
FILE: dict[str, str] = {"id": "file-1", "name": "contrato.txt", "size": "8"}


def answer(request: httpx.Request) -> httpx.Response:
    """Answer the token endpoint and the Drive API."""
    if request.url.host == "oauth2.googleapis.com":
        return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
    if request.method == "POST":
        return httpx.Response(200, headers={"Location": "https://upload.test/s1"})
    if request.method == "PUT":
        print(request.headers["Content-Range"])  # bytes 0-7/8
        return httpx.Response(200, json=FILE)
    if request.url.path.endswith("/files"):
        return httpx.Response(200, json={"files": [FILE]})
    return httpx.Response(404, json={"error": {"errors": [{"reason": "notFound"}]}})


async def content() -> AsyncIterator[bytes]:
    """Yield the file in chunks."""
    yield b"contrato"


async def main() -> None:
    """Upload a file, list the folder and ask for a missing file."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        drive: GoogleDriveClient = GoogleDriveClient(
            token_provider=ServiceAccountTokenProvider(credentials, http_client=http),
            http_client=http,
        )
        sent: GoogleDriveFile = await drive.upload(
            content(),
            metadata={"name": "contrato.txt"},
            content_type="text/plain",
            parent_id="folder-1",
        )
        print(sent.id, sent.size)  # file-1 8
        print([item.name for item in await drive.list_children("folder-1")])  # ['contrato.txt']
        try:
            await drive.get_file("nao-existe")
        except GoogleDriveError as exc:
            print(exc.upstream_status, exc.reason)  # 404 notFound


asyncio.run(main())
```

What happened:

- The provider signed a JWT with the key, traded it for a token and cached it
  until shortly before it expires.
- `upload` takes an async iterator and opens a resumable session. `parent_id=`
  picks the folder; `file_id=` replaces the content of an existing file (one
  excludes the other).
- `get_file` raises `GoogleDriveError` on a `404`. `delete_file` returns
  `False` in that case, and deletes without the trash.

## Folders

- `ensure_folder_path(["clients", "acme"], root_id=...)` creates only what is
  missing and returns the last folder. `find_folder_path` only looks, and
  returns `None`.
- `find_folder`, `create_folder` and `list_children` do one step at a time.
- `list_files(query)` takes Drive's search syntax; escape values with
  `escape_query_value`.
- Every call sends `supportsAllDrives=true`. On a Shared Drive, pass
  `drive_id=` to restrict the search to it.

!!! note "My Drive and quota"
    Google's documentation indicates a service account has no storage quota of
    its own, and an upload to a My Drive folder can be refused. Prefer a Shared
    Drive. This was not measured against Google.

## Retries and errors

`429`, `5xx`, rate-limit `403` and transport errors are retried up to
`max_retries` (default 5), with backoff or the `Retry-After`. Once retries run
out, or on another refusal, `GoogleDriveError` is raised, with
`upstream_status` and `reason`. A broken `private_key` gives
`reason="invalid_private_key"` before any request.

On a Gmail account, with no service account, `OAuthRefreshTokenProvider` trades
a refresh token you already have for the access token; the client is the same.
A refused refresh token raises `GoogleDriveAuthRevokedError`.

If your settings have the `GOOGLE_DRIVE_*` fields,
`GoogleDriveClient.from_settings(settings)` builds it all (any object matching
`GoogleDriveSettingsProtocol` works). Close it with `await drive.aclose()`.

## Recap

- Enable the API, create the service account and share the folder with it.
- `ServiceAccountTokenProvider` + `GoogleDriveClient` handle token and upload.
- Reading means metadata: `get_file`, `list_children`, `list_files`.
- A refusal becomes `GoogleDriveError`, with status and `reason`.
