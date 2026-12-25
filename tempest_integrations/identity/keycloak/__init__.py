"""Keycloak: the accounts of a realm, over the Admin REST API.

.. code-block:: python

    admin = KeycloakAdminClient(
        base_url="https://auth.example.com",
        realm="shop",
        client_id="shop-api",
        client_secret=secret,
    )
    async with admin.provisioned_user(new_user, roles=["buyer"]) as user_id:
        await save_and_commit(user_id)

Only what a service does to its own users is here. ``FakeKeycloakServer`` of
:mod:`tempest_integrations.testing` answers this client in memory.
"""

from tempest_integrations.identity.keycloak.client import (
    DEFAULT_ROLES_PREFIX as DEFAULT_ROLES_PREFIX,
)
from tempest_integrations.identity.keycloak.client import (
    KEYCLOAK_ADMIN_SCOPE as KEYCLOAK_ADMIN_SCOPE,
)
from tempest_integrations.identity.keycloak.client import (
    TOKEN_REFRESH_MARGIN_SECONDS as TOKEN_REFRESH_MARGIN_SECONDS,
)
from tempest_integrations.identity.keycloak.client import (
    KeycloakAdminClient as KeycloakAdminClient,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakAttributesIgnoredError as KeycloakAttributesIgnoredError,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakAuthError as KeycloakAuthError,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakConflictError as KeycloakConflictError,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakError as KeycloakError,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakNotFoundError as KeycloakNotFoundError,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakRefusedError as KeycloakRefusedError,
)
from tempest_integrations.identity.keycloak.errors import (
    KeycloakUnavailableError as KeycloakUnavailableError,
)
from tempest_integrations.identity.keycloak.schemas import (
    AttributeValues as AttributeValues,
)
from tempest_integrations.identity.keycloak.schemas import (
    KeycloakNewUser as KeycloakNewUser,
)
from tempest_integrations.identity.keycloak.schemas import (
    KeycloakRoleChanges as KeycloakRoleChanges,
)
from tempest_integrations.identity.keycloak.schemas import (
    KeycloakUser as KeycloakUser,
)

__all__: list[str] = [
    "DEFAULT_ROLES_PREFIX",
    "KEYCLOAK_ADMIN_SCOPE",
    "TOKEN_REFRESH_MARGIN_SECONDS",
    "AttributeValues",
    "KeycloakAdminClient",
    "KeycloakAttributesIgnoredError",
    "KeycloakAuthError",
    "KeycloakConflictError",
    "KeycloakError",
    "KeycloakNewUser",
    "KeycloakNotFoundError",
    "KeycloakRefusedError",
    "KeycloakRoleChanges",
    "KeycloakUnavailableError",
    "KeycloakUser",
]
