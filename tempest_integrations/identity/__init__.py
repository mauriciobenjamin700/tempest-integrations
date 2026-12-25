"""Identity providers: the accounts of a service that live somewhere else.

Available:

- **`keycloak`**: the Admin REST API of Keycloak. Creates and deletes
  accounts, merges attributes, synchronizes realm roles and sends the
  required-actions e-mail, with compensation when the local side fails.
  Hand-written over the few endpoints it needs.

Verifying a token is not here: that is ``OIDCTokenVerifier`` of
``tempest-fastapi-sdk``.
"""

from tempest_integrations.identity import keycloak as keycloak

__all__: list[str] = ["keycloak"]
