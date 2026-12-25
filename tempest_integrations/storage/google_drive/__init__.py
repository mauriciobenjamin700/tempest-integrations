"""Google Drive: authenticate and call the Drive API v3 with resumable uploads.

.. code-block:: python

    async with GoogleDriveClient.from_settings(settings) as drive:
        file = await drive.get_file(file_id)

Two pieces, each written from Google's documentation (the URL is in every
module docstring; the suite checks the requests on the wire against an
``httpx.MockTransport``):

- **auth** -- :class:`ServiceAccountTokenProvider`, the JWT bearer grant of a
  service account (``RS256`` over ``pyjwt`` + ``cryptography``), and
  :class:`OAuthRefreshTokenProvider`, a user's refresh token. Both cache the
  token and refresh it under a lock, behind the :class:`AccessTokenProvider`
  protocol.
- **client** -- :class:`GoogleDriveClient`, the Drive API v3 calls with the
  resumable upload protocol and retries.

The ``UploadUtils`` backend and the OAuth connect router stay in
``tempest-fastapi-sdk``. A service account needs the ``[google-drive]`` extra
(``pyjwt`` and ``cryptography``); a refresh token does not.
"""

from __future__ import annotations

from tempest_integrations.storage.google_drive.auth import (
    ASSERTION_LIFETIME_SECONDS as ASSERTION_LIFETIME_SECONDS,
)
from tempest_integrations.storage.google_drive.auth import (
    DRIVE_FILE_SCOPE as DRIVE_FILE_SCOPE,
)
from tempest_integrations.storage.google_drive.auth import (
    DRIVE_SCOPE as DRIVE_SCOPE,
)
from tempest_integrations.storage.google_drive.auth import (
    GOOGLE_DRIVE_EXTRA_HINT as GOOGLE_DRIVE_EXTRA_HINT,
)
from tempest_integrations.storage.google_drive.auth import (
    GOOGLE_TOKEN_URI as GOOGLE_TOKEN_URI,
)
from tempest_integrations.storage.google_drive.auth import (
    JWT_BEARER_GRANT_TYPE as JWT_BEARER_GRANT_TYPE,
)
from tempest_integrations.storage.google_drive.auth import (
    OAUTH_REFRESH_GRANT_TYPE as OAUTH_REFRESH_GRANT_TYPE,
)
from tempest_integrations.storage.google_drive.auth import (
    TOKEN_REFRESH_MARGIN_SECONDS as TOKEN_REFRESH_MARGIN_SECONDS,
)
from tempest_integrations.storage.google_drive.auth import (
    AccessTokenProvider as AccessTokenProvider,
)
from tempest_integrations.storage.google_drive.auth import (
    GoogleDriveSettingsProtocol as GoogleDriveSettingsProtocol,
)
from tempest_integrations.storage.google_drive.auth import (
    OAuthRefreshTokenProvider as OAuthRefreshTokenProvider,
)
from tempest_integrations.storage.google_drive.auth import (
    ServiceAccountCredentials as ServiceAccountCredentials,
)
from tempest_integrations.storage.google_drive.auth import (
    ServiceAccountTokenProvider as ServiceAccountTokenProvider,
)
from tempest_integrations.storage.google_drive.auth import (
    build_token_provider as build_token_provider,
)
from tempest_integrations.storage.google_drive.auth import (
    token_provider_from_settings as token_provider_from_settings,
)
from tempest_integrations.storage.google_drive.client import (
    DEFAULT_HTTP_TIMEOUT_SECONDS as DEFAULT_HTTP_TIMEOUT_SECONDS,
)
from tempest_integrations.storage.google_drive.client import (
    DEFAULT_MAX_RETRIES as DEFAULT_MAX_RETRIES,
)
from tempest_integrations.storage.google_drive.client import (
    DEFAULT_UPLOAD_CHUNK_SIZE as DEFAULT_UPLOAD_CHUNK_SIZE,
)
from tempest_integrations.storage.google_drive.client import (
    DRIVE_API_BASE_URL as DRIVE_API_BASE_URL,
)
from tempest_integrations.storage.google_drive.client import (
    DRIVE_FOLDER_MIME_TYPE as DRIVE_FOLDER_MIME_TYPE,
)
from tempest_integrations.storage.google_drive.client import (
    DRIVE_UPLOAD_BASE_URL as DRIVE_UPLOAD_BASE_URL,
)
from tempest_integrations.storage.google_drive.client import (
    FILE_FIELDS as FILE_FIELDS,
)
from tempest_integrations.storage.google_drive.client import (
    RATE_LIMIT_REASONS as RATE_LIMIT_REASONS,
)
from tempest_integrations.storage.google_drive.client import (
    RESUME_INCOMPLETE as RESUME_INCOMPLETE,
)
from tempest_integrations.storage.google_drive.client import (
    RETRY_AFTER_STATUSES as RETRY_AFTER_STATUSES,
)
from tempest_integrations.storage.google_drive.client import (
    RETRYABLE_STATUSES as RETRYABLE_STATUSES,
)
from tempest_integrations.storage.google_drive.client import (
    UPLOAD_CHUNK_GRANULARITY as UPLOAD_CHUNK_GRANULARITY,
)
from tempest_integrations.storage.google_drive.client import (
    UPLOAD_SESSION_NOT_FOUND_REASON as UPLOAD_SESSION_NOT_FOUND_REASON,
)
from tempest_integrations.storage.google_drive.client import (
    GoogleDriveClient as GoogleDriveClient,
)
from tempest_integrations.storage.google_drive.client import (
    GoogleDriveFile as GoogleDriveFile,
)
from tempest_integrations.storage.google_drive.client import (
    escape_query_value as escape_query_value,
)

__all__: list[str] = [
    "ASSERTION_LIFETIME_SECONDS",
    "DEFAULT_HTTP_TIMEOUT_SECONDS",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_UPLOAD_CHUNK_SIZE",
    "DRIVE_API_BASE_URL",
    "DRIVE_FILE_SCOPE",
    "DRIVE_FOLDER_MIME_TYPE",
    "DRIVE_SCOPE",
    "DRIVE_UPLOAD_BASE_URL",
    "FILE_FIELDS",
    "GOOGLE_DRIVE_EXTRA_HINT",
    "GOOGLE_TOKEN_URI",
    "JWT_BEARER_GRANT_TYPE",
    "OAUTH_REFRESH_GRANT_TYPE",
    "RATE_LIMIT_REASONS",
    "RESUME_INCOMPLETE",
    "RETRYABLE_STATUSES",
    "RETRY_AFTER_STATUSES",
    "TOKEN_REFRESH_MARGIN_SECONDS",
    "UPLOAD_CHUNK_GRANULARITY",
    "UPLOAD_SESSION_NOT_FOUND_REASON",
    "AccessTokenProvider",
    "GoogleDriveClient",
    "GoogleDriveFile",
    "GoogleDriveSettingsProtocol",
    "OAuthRefreshTokenProvider",
    "ServiceAccountCredentials",
    "ServiceAccountTokenProvider",
    "build_token_provider",
    "escape_query_value",
    "token_provider_from_settings",
]
