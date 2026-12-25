---
description: "Create Keycloak accounts with compensation, synchronize realm roles, change attributes without losing the others and send the password e-mail."
---

# Keycloak

Keycloak keeps your service's accounts outside your database. This client talks
to its admin API: it creates and deletes accounts, changes roles and
attributes, and sends the password-change e-mail.

Verifying the user's token is not here: that is `OIDCTokenVerifier` in
[`tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/en/).

## Create an account

```python
import asyncio

from pydantic import SecretStr

from tempest_integrations.identity.keycloak import KeycloakNewUser, KeycloakUser
from tempest_integrations.testing import FakeKeycloakServer


async def main() -> None:
    """Create an account and read it back."""
    server: FakeKeycloakServer = FakeKeycloakServer(roles=["producer"])
    async with server.client() as admin:
        new_user: KeycloakNewUser = KeycloakNewUser(
            username="ana",
            email="ana@example.com",
            password=SecretStr("first-password"),
            temporary_password=True,
        )
        print(new_user.password)  # **********

        async with admin.provisioned_user(new_user, roles=["producer"]) as user_id:
            user: KeycloakUser = await admin.get_user(user_id)
            print(user.username)  # ana

        print(await admin.list_realm_roles(user_id))  # ['default-roles-demo', 'producer']


asyncio.run(main())
```

`FakeKeycloakServer` plays Keycloak, in memory. `admin` is the **real** client.
In production you create it once per process:

```python
from pydantic import SecretStr

from tempest_integrations.identity.keycloak import KeycloakAdminClient

admin: KeycloakAdminClient = KeycloakAdminClient(
    base_url="https://auth.example.com",
    realm="shop",
    client_id="shop-api",
    client_secret=SecretStr("client-secret"),
)
print(admin)  # KeycloakAdminClient(base_url='https://auth.example.com', realm='shop')
```

Close it with `await admin.aclose()` when the process ends.

## What to turn on in Keycloak

In the `shop-api` client, inside the realm:

1. **Client authentication** and **Service accounts roles** on.
2. Under *Service accounts roles*, the `manage-users` role of the
   `realm-management` client. It alone is enough for everything on this page.
3. Under *Client scopes*, the `kc-admin-api` scope.

!!! warning "`kc-admin-api` is required since Keycloak 26.8.2"
    Without it, the admin API answers `401` to a valid token, and the client
    raises `KeycloakAuthError`. It is in the
    [upgrading guide](https://www.keycloak.org/docs/26.8.4/upgrading/).

    If the scope is *Default*, there is nothing else to do. If it is
    *Optional*, pass `scope=KEYCLOAK_ADMIN_SCOPE` to the client. On a Keycloak
    that does not have the scope, leave it out: the token request is refused.

## The account and your database

Keycloak is not part of your database transaction. If the `INSERT` fails after
the account was created, an account without an owner is left behind.

`provisioned_user` takes care of it: any exception inside the block deletes the
account, a cancellation included.

```python
import asyncio
import sqlite3

from tempest_integrations.identity.keycloak import (
    KeycloakAdminClient,
    KeycloakNewUser,
)
from tempest_integrations.testing import FakeKeycloakServer


async def register(
    admin: KeycloakAdminClient, database: sqlite3.Connection, username: str, cpf: str
) -> str:
    """Create the account and its local row, or neither."""
    async with admin.provisioned_user(KeycloakNewUser(username=username)) as user_id:
        with database:
            database.execute("INSERT INTO users VALUES (?, ?)", (user_id, cpf))
    return user_id


async def main() -> None:
    """Register two people with the same document."""
    database: sqlite3.Connection = sqlite3.connect(":memory:")
    database.execute("CREATE TABLE users (id TEXT PRIMARY KEY, cpf TEXT UNIQUE)")
    server: FakeKeycloakServer = FakeKeycloakServer()

    async with server.client() as admin:
        await register(admin, database, "ana", "111")
        try:
            await register(admin, database, "bia", "111")
        except sqlite3.IntegrityError as error:
            print(error)  # UNIQUE constraint failed: users.cpf
    print([user["username"] for user in server.users.values()])  # ['ana']


asyncio.run(main())
```

`with database:` commits on exit, **inside** the account's block. The `bia`
account was created and deleted, and the error you got is the database's.

!!! danger "The commit has to be inside the block"
    The block does not cover what runs after it. A commit that fails after the
    `async with` leaves the account in Keycloak with no row in your database.

    A session per request that commits at the end does exactly that. Commit
    right there instead.

With SQLAlchemy, open the transaction inside:

```python
# docs-example: skip (SQLAlchemy is not a dependency of this package)
async with admin.provisioned_user(new_user) as user_id:
    async with session.begin():
        session.add(UserModel(id=user_id))
```

If the session already has an open transaction, use `session.add(...)` followed
by `await session.commit()`, both inside the block.

Three limits:

- If deleting the account fails, a `CRITICAL` log carries its id, and the
  original error is still the one raised. Set an alert on that log.
- If the answer to the creation is lost, the id is unknown and nothing is
  deleted. That is a `CRITICAL` too. See
  [When the answer is lost](#when-the-answer-is-lost).
- If the process dies inside the block, the account stays.

## Change the roles

```python
import asyncio

from tempest_integrations.identity.keycloak import KeycloakNewUser
from tempest_integrations.testing import FakeKeycloakServer

MANAGED: tuple[str, ...] = ("buyer", "producer")


async def main() -> None:
    """Move a user from buyer to producer."""
    server: FakeKeycloakServer = FakeKeycloakServer(roles=[*MANAGED, "auditor"])
    async with server.client() as admin:
        user_id: str = await admin.create_user(KeycloakNewUser(username="ana"))
        server.assign_role(user_id, "auditor")
        server.assign_role(user_id, "buyer")

        changes = await admin.sync_realm_roles(
            user_id, desired=["producer"], managed=MANAGED
        )
        print(changes.granted, changes.revoked)  # ('producer',) ('buyer',)
        print(server.roles_of(user_id))  # ['auditor', 'producer']


asyncio.run(main())
```

`managed` is everything this call may touch. `auditor` is outside it, so it
stays as it was. `default-roles-<realm>`, which Keycloak gives to everybody, is
ignored even when it appears in the lists.

New roles go in before the old ones go out. If something fails halfway, the
person has too much access, not too little, and calling again finishes the job.

- A role in `desired` and outside `managed`: `ValueError`, with no request.
- A role the realm does not have: `KeycloakNotFoundError`, with no change.

## Change attributes

In Keycloak, a `PUT` of the user **replaces**: sending only the new attributes
loses the old ones, the e-mail and the name. `merge_attributes` reads the
account, changes what you passed and sends the rest back as it was.

```python
import asyncio

from tempest_integrations.errors import UpstreamError
from tempest_integrations.identity.keycloak import (
    KeycloakAttributesIgnoredError,
    KeycloakNewUser,
)
from tempest_integrations.testing import FakeKeycloakServer


async def main() -> None:
    """Change one attribute, remove another, and try an undeclared one."""
    server: FakeKeycloakServer = FakeKeycloakServer(
        declared_attributes=["permissions", "tenant", "phone"]
    )
    async with server.client() as admin:
        user_id: str = await admin.create_user(
            KeycloakNewUser(
                username="ana",
                email="ana@example.com",
                attributes={"tenant": "t1", "phone": "86 9999"},
            )
        )
        user = await admin.merge_attributes(
            user_id, {"permissions": ["read", "write"], "phone": []}
        )
        print(user.attributes)  # {'tenant': ['t1'], 'permissions': ['read', 'write']}
        print(user.email)  # ana@example.com

        try:
            await admin.merge_attributes(user_id, {"cpf": "111"})
        except KeycloakAttributesIgnoredError as error:
            print(error.attributes)  # ('cpf',)
            print(isinstance(error, UpstreamError))  # True


asyncio.run(main())
```

An empty list removes the attribute.

!!! warning "Keycloak drops an undeclared attribute and answers success"
    In a new realm, only an attribute declared in *Realm settings, User
    profile* gets in. The rest vanishes with a `204`. The client reads the
    account after writing and raises `KeycloakAttributesIgnoredError` with the
    names.

    Declare the attribute, or set *Unmanaged Attributes* to *Only
    administrators can write*. `create_user` runs the same check and deletes
    the account that was born incomplete.

Two `merge_attributes` of the same user on the same client run one at a time.
Across processes there is no such guarantee: a change made between the read and
the write is overwritten.

## Send the password change

```python
import asyncio

from tempest_integrations.identity.keycloak import KeycloakNewUser
from tempest_integrations.testing import FakeKeycloakServer


async def main() -> None:
    """E-mail the link that changes the password."""
    server: FakeKeycloakServer = FakeKeycloakServer()
    async with server.client() as admin:
        user_id: str = await admin.create_user(
            KeycloakNewUser(username="ana", email="ana@example.com")
        )
        await admin.send_required_actions(
            user_id, ["UPDATE_PASSWORD"], lifespan_seconds=3600
        )
    print(server.emails[0].actions)  # ('UPDATE_PASSWORD',)


asyncio.run(main())
```

Keycloak sends the e-mail, through the realm's mail server. When none is
configured, a `KeycloakError` comes up with Keycloak's message.

`client_id` and `redirect_uri` say where the person goes back to. To ask for
the change at the next login, with no e-mail, create the account with
`required_actions=["UPDATE_PASSWORD"]`.

## The errors

| Error | `status_code` | When |
| --- | --- | --- |
| `KeycloakUnavailableError` | 503 | nobody answered, or a `502`, `503` or `504` came |
| `KeycloakConflictError` | 409 | the username or the e-mail is taken |
| `KeycloakNotFoundError` | 404 | the account, or the role to grant, does not exist |
| `KeycloakRefusedError` | Keycloak's | any other `4xx` refusal; the base of the two above |
| `KeycloakAuthError` | 502 | Keycloak refused your client, not the request |
| `KeycloakAttributesIgnoredError` | 502 | an attribute was dropped |
| `KeycloakError` | 502 | the rest; the base of them all |

`message` is Keycloak's message, and `upstream_status` is the status it
answered. `KeycloakAuthError` answers `502` and not `401` so that your user's
app does not think **its** session expired.

Password, secret and token do not appear in a log, a `repr`, a message or the
local variables of this package's traceback. That is why `password` only takes
a `SecretStr`.

## When the answer is lost

The client renews the token before it expires. If Keycloak refuses a revoked
token, it gets another one and repeats the request once.

A read that fails is repeated, following `retry_policy`. A **write** is not: if
its answer was lost, it may have counted. It is only repeated when the
connection did not even open. The error says which case you are in:

```python
import asyncio

import httpx

from tempest_integrations.identity.keycloak import (
    KeycloakNewUser,
    KeycloakUnavailableError,
)
from tempest_integrations.testing import FakeKeycloakServer


async def main() -> None:
    """Lose the answer of a creation and find the account."""
    server: FakeKeycloakServer = FakeKeycloakServer()
    server.fail_next("POST", "/users", httpx.ReadTimeout("slow"), lose_answer=True)
    async with server.client() as admin:
        try:
            await admin.create_user(KeycloakNewUser(username="ana"))
        except KeycloakUnavailableError as error:
            print(error.status_code, error.maybe_applied)  # 503 True
            found = await admin.find_user_by_username("ana")
            print(found is not None)  # True


asyncio.run(main())
```

With `maybe_applied` equal to `False`, nothing was written, and you can call
again.

## Recap

- Give the client the `manage-users` role and the `kc-admin-api` scope.
- Create the account with `provisioned_user` and commit **inside** the block.
- `sync_realm_roles` only touches `managed`; `merge_attributes`, only what you
  passed.
- Declare the attributes in the realm.
- A write with `maybe_applied=True`: check before repeating it.
- Checked against Keycloak 26.8.4 and 26.6.4.
