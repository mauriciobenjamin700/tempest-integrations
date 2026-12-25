"""Every settings shape ``GoogleDriveSettingsProtocol`` promises is accepted.

At runtime any object with the attributes works, so the annotation is what can
be narrower than the docstring. That is why the shapes below go through
``from_settings`` and this very file goes through ``mypy --strict``.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from tempest_fastapi_sdk.settings import GoogleDriveSettings

from tempest_integrations.storage.google_drive import (
    GoogleDriveClient,
    GoogleDriveSettingsProtocol,
    OAuthRefreshTokenProvider,
)

ROOT: Path = Path(__file__).resolve().parents[4]
"""Repository root, where ``pyproject.toml`` configures mypy."""


@dataclass
class Plain:
    """A dataclass built from ``os.environ``."""

    GOOGLE_DRIVE_AUTH: Literal["service_account", "oauth"]
    GOOGLE_DRIVE_CREDENTIALS_PATH: str
    GOOGLE_DRIVE_CREDENTIALS_JSON: SecretStr
    GOOGLE_DRIVE_OAUTH_CLIENT_ID: str
    GOOGLE_DRIVE_OAUTH_CLIENT_SECRET: SecretStr
    GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN: SecretStr


@dataclass(frozen=True)
class Frozen:
    """The same, read-only."""

    GOOGLE_DRIVE_AUTH: Literal["service_account", "oauth"]
    GOOGLE_DRIVE_CREDENTIALS_PATH: str
    GOOGLE_DRIVE_CREDENTIALS_JSON: SecretStr
    GOOGLE_DRIVE_OAUTH_CLIENT_ID: str
    GOOGLE_DRIVE_OAUTH_CLIENT_SECRET: SecretStr
    GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN: SecretStr


class Settings(BaseSettings):
    """A pydantic-settings class."""

    GOOGLE_DRIVE_AUTH: Literal["service_account", "oauth"] = "oauth"
    GOOGLE_DRIVE_CREDENTIALS_PATH: str = ""
    GOOGLE_DRIVE_CREDENTIALS_JSON: SecretStr = SecretStr("")
    GOOGLE_DRIVE_OAUTH_CLIENT_ID: str = "client-id"
    GOOGLE_DRIVE_OAUTH_CLIENT_SECRET: SecretStr = SecretStr("client-secret")
    GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN: SecretStr = SecretStr("refresh-token")


class FrozenSettings(Settings):
    """The same, read-only."""

    model_config = SettingsConfigDict(frozen=True)


SHAPES: dict[str, GoogleDriveSettingsProtocol] = {
    "dataclass": Plain(
        "oauth",
        "",
        SecretStr(""),
        "client-id",
        SecretStr("client-secret"),
        SecretStr("refresh-token"),
    ),
    "frozen dataclass": Frozen(
        "oauth",
        "",
        SecretStr(""),
        "client-id",
        SecretStr("client-secret"),
        SecretStr("refresh-token"),
    ),
    "pydantic-settings": Settings(),
    "frozen pydantic-settings": FrozenSettings(),
    "tempest-fastapi-sdk": GoogleDriveSettings(
        GOOGLE_DRIVE_AUTH="oauth",
        GOOGLE_DRIVE_OAUTH_CLIENT_ID="client-id",
        GOOGLE_DRIVE_OAUTH_CLIENT_SECRET=SecretStr("client-secret"),
        GOOGLE_DRIVE_OAUTH_REFRESH_TOKEN=SecretStr("refresh-token"),
    ),
}
"""One object of each shape, all describing the same OAuth account."""


@pytest.mark.parametrize("settings", SHAPES.values(), ids=SHAPES)
@pytest.mark.asyncio
async def test_from_settings_reads_it(settings: GoogleDriveSettingsProtocol) -> None:
    """The client comes out authenticated, and owns the pool it built."""
    client: GoogleDriveClient = GoogleDriveClient.from_settings(settings)
    assert isinstance(client.token_provider, OAuthRefreshTokenProvider)
    assert client.principal_email is None
    await client.aclose()


def test_the_annotation_accepts_it() -> None:
    """``SHAPES`` assigns each object to the protocol; mypy reads this file."""
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--config-file",
            str(ROOT / "pyproject.toml"),
            "--no-error-summary",
            str(Path(__file__).resolve()),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.stdout == ""
    assert completed.returncode == 0
