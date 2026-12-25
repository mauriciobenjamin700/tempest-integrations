"""What the Keycloak admin client takes and returns."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field, SecretStr

AttributeValues = str | Sequence[str]
"""The value of one attribute; a bare ``str`` is a list of one."""


def _is_secret_or_none(value: object) -> bool:
    """Tell whether a password arrived wrapped.

    Args:
        value (object): What the caller passed.

    Returns:
        bool: ``True`` for ``None`` and for a ``SecretStr``.
    """
    return value is None or isinstance(value, SecretStr)


@dataclass(frozen=True, slots=True, kw_only=True)
class KeycloakNewUser:
    """The account to create.

    A dataclass, not a Pydantic model: a validation error of a model carries
    the input it refused, which here would include the password.

    Attributes:
        username (str): The login name. Keycloak stores it in lower case.
        email (str | None): The e-mail address.
        first_name (str | None): Given name.
        last_name (str | None): Family name.
        password (SecretStr | None): Initial password; ``None`` creates the
            account without one.
        temporary_password (bool): Whether the user must change ``password``
            at the first login.
        enabled (bool): Whether the account can log in.
        email_verified (bool): Whether the e-mail counts as verified.
        attributes (Mapping[str, AttributeValues]): Custom attributes. The
            realm has to allow them, see
            :class:`~tempest_integrations.identity.keycloak.KeycloakAttributesIgnoredError`.
        required_actions (Sequence[str]): Actions asked at the next login,
            such as ``"UPDATE_PASSWORD"``. No e-mail is sent.
    """

    username: str
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    password: SecretStr | None = field(default=None, repr=False)
    temporary_password: bool = False
    enabled: bool = True
    email_verified: bool = False
    attributes: Mapping[str, AttributeValues] = field(default_factory=dict)
    required_actions: Sequence[str] = ()

    def __post_init__(self) -> None:
        """Refuse an empty username and a password outside ``SecretStr``.

        Raises:
            ValueError: When ``username`` is blank.
            TypeError: When ``password`` is not a ``SecretStr``: a plain
                string would reach tracebacks. The value is not quoted.
        """
        if not _is_secret_or_none(self.password):
            raise TypeError("password must be a pydantic.SecretStr")
        if not self.username.strip():
            raise ValueError("username must not be blank")


class KeycloakUser(BaseModel):
    """An account as Keycloak describes it.

    Attributes:
        id (str): Keycloak's id, the ``sub`` of the user's tokens.
        username (str): The login name.
        email (str | None): The e-mail address.
        first_name (str | None): Given name.
        last_name (str | None): Family name.
        enabled (bool): Whether the account can log in.
        email_verified (bool): Whether the e-mail counts as verified.
        attributes (dict[str, list[str]]): The attributes the service account
            may see.
        required_actions (list[str]): Actions pending for the next login.
    """

    model_config = ConfigDict(frozen=True, extra="ignore", validate_by_name=True)

    id: str
    username: str
    email: str | None = None
    first_name: str | None = Field(default=None, validation_alias="firstName")
    last_name: str | None = Field(default=None, validation_alias="lastName")
    enabled: bool = False
    email_verified: bool = Field(default=False, validation_alias="emailVerified")
    attributes: dict[str, list[str]] = Field(default_factory=dict)
    required_actions: list[str] = Field(
        default_factory=list,
        validation_alias="requiredActions",
    )


@dataclass(frozen=True, slots=True)
class KeycloakRoleChanges:
    """What :meth:`KeycloakAdminClient.sync_realm_roles` changed.

    Attributes:
        granted (tuple[str, ...]): Roles the user did not have.
        revoked (tuple[str, ...]): Roles the user no longer has.
    """

    granted: tuple[str, ...] = ()
    revoked: tuple[str, ...] = ()


__all__: list[str] = [
    "AttributeValues",
    "KeycloakNewUser",
    "KeycloakRoleChanges",
    "KeycloakUser",
]
