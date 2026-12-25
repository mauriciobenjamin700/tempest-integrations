---
description: "Crie contas no Keycloak com compensação, sincronize roles de realm, altere atributos sem perder os outros e dispare a troca de senha."
---

# Keycloak

O Keycloak guarda as contas do seu serviço fora do seu banco. Este cliente fala
com a API administrativa dele: cria e apaga conta, troca roles, muda atributos
e envia o e-mail de troca de senha.

Verificar o token do usuário não é aqui: isso é o `OIDCTokenVerifier` do
[`tempest-fastapi-sdk`](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/).

## Criar uma conta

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
            password=SecretStr("senha-inicial"),
            temporary_password=True,
        )
        print(new_user.password)  # **********

        async with admin.provisioned_user(new_user, roles=["producer"]) as user_id:
            user: KeycloakUser = await admin.get_user(user_id)
            print(user.username)  # ana

        print(await admin.list_realm_roles(user_id))  # ['default-roles-demo', 'producer']


asyncio.run(main())
```

O `FakeKeycloakServer` faz o papel do Keycloak, em memória. O `admin` é o
cliente **de verdade**. Em produção, você o cria uma vez por processo:

```python
from pydantic import SecretStr

from tempest_integrations.identity.keycloak import KeycloakAdminClient

admin: KeycloakAdminClient = KeycloakAdminClient(
    base_url="https://auth.example.com",
    realm="loja",
    client_id="loja-api",
    client_secret=SecretStr("segredo-do-client"),
)
print(admin)  # KeycloakAdminClient(base_url='https://auth.example.com', realm='loja')
```

Feche com `await admin.aclose()` no fim do processo.

## O que ligar no Keycloak

No client `loja-api`, dentro do realm:

1. **Client authentication** e **Service accounts roles** ligados.
2. Em *Service accounts roles*, a role `manage-users` do client
   `realm-management`. Só ela basta para tudo o que está nesta página.
3. Em *Client scopes*, o escopo `kc-admin-api`.

!!! warning "O `kc-admin-api` é obrigatório a partir do Keycloak 26.8.2"
    Sem ele, a API administrativa responde `401` a um token válido, e o
    cliente levanta `KeycloakAuthError`. Está no
    [guia de atualização](https://www.keycloak.org/docs/26.8.4/upgrading/).

    Se o escopo for *Default*, não há mais nada a fazer. Se for *Optional*,
    passe `scope=KEYCLOAK_ADMIN_SCOPE` ao cliente. Num Keycloak que não tem
    esse escopo, não passe: o pedido do token é recusado.

## A conta e o seu banco

O Keycloak não participa da transação do seu banco. Se o `INSERT` falha depois
de a conta criada, sobra uma conta sem dono.

O `provisioned_user` cuida disso: qualquer exceção dentro do bloco apaga a
conta, inclusive um cancelamento.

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

O `with database:` faz o commit ao sair, **dentro** do bloco da conta. A conta
`bia` foi criada e apagada, e o erro que chegou a você é o do banco.

!!! danger "O commit tem que ficar dentro do bloco"
    O bloco não cobre o que roda depois dele. Um commit que falha depois do
    `async with` deixa a conta no Keycloak sem linha no seu banco.

    Com uma sessão por requisição, que faz commit no fim, é isso que
    acontece. Faça o commit ali mesmo.

Com SQLAlchemy, abra a transação por dentro:

```python
# docs-example: skip (SQLAlchemy is not a dependency of this package)
async with admin.provisioned_user(new_user) as user_id:
    async with session.begin():
        session.add(UserModel(id=user_id))
```

Se a sessão já tem uma transação aberta, use `session.add(...)` seguido de
`await session.commit()`, os dois dentro do bloco.

Três limites:

- Se apagar a conta falhar, sai um log `CRITICAL` com o id dela, e o erro
  original continua sendo o que sobe. Crie um alerta para esse log.
- Se a resposta da criação se perder, o id é desconhecido e nada é apagado.
  Também sai um `CRITICAL`. Veja [Quando a resposta se perde](#quando-a-resposta-se-perde).
- Se o processo morrer dentro do bloco, a conta fica.

## Trocar as roles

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

`managed` é tudo o que esta chamada pode mexer. `auditor` está fora, então
continua como estava. `default-roles-<realm>`, que o Keycloak dá a todo mundo,
é ignorada mesmo que apareça nas listas.

As roles novas entram antes de as antigas saírem. Se algo falhar no meio, a
pessoa fica com acesso a mais, não a menos, e chamar de novo termina o serviço.

- Role em `desired` e fora de `managed`: `ValueError`, sem nenhuma requisição.
- Role que não existe no realm: `KeycloakNotFoundError`, sem mudar nada.

## Mudar atributos

No Keycloak, um `PUT` do usuário **substitui**: quem manda só os atributos
novos perde os antigos, o e-mail e o nome. O `merge_attributes` lê a conta,
troca o que você passou e devolve o resto igual.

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

Uma lista vazia remove o atributo.

!!! warning "O Keycloak descarta atributo não declarado, e responde sucesso"
    Num realm novo, só entra o atributo declarado em *Realm settings, User
    profile*. O resto some com um `204`. O cliente lê a conta depois de gravar
    e levanta `KeycloakAttributesIgnoredError` com os nomes.

    Declare o atributo, ou mude *Unmanaged Attributes* para *Only
    administrators can write*. O `create_user` faz a mesma conferência e apaga
    a conta que nasceu incompleta.

Dois `merge_attributes` do mesmo usuário no mesmo cliente rodam um de cada vez.
Entre processos não há essa garantia: uma mudança feita entre a leitura e a
gravação é sobrescrita.

## Disparar a troca de senha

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

Quem envia o e-mail é o Keycloak, com o servidor de e-mail do realm. Sem ele
configurado, sobe um `KeycloakError` com a mensagem do Keycloak.

`client_id` e `redirect_uri` dizem para onde a pessoa volta. Para pedir a troca
no próximo login, sem e-mail, crie a conta com
`required_actions=["UPDATE_PASSWORD"]`.

## Os erros

| Erro | `status_code` | Quando |
| --- | --- | --- |
| `KeycloakUnavailableError` | 503 | ninguém respondeu, ou veio `502`, `503` ou `504` |
| `KeycloakConflictError` | 409 | username ou e-mail já existe |
| `KeycloakNotFoundError` | 404 | a conta, ou a role a conceder, não existe |
| `KeycloakRefusedError` | o do Keycloak | qualquer outra recusa `4xx`; é a base dos dois acima |
| `KeycloakAuthError` | 502 | o Keycloak recusou o seu client, não o pedido |
| `KeycloakAttributesIgnoredError` | 502 | atributo descartado |
| `KeycloakError` | 502 | o resto; é a base de todos |

`message` é a mensagem do Keycloak, e `upstream_status` é o status que ele
respondeu. O `KeycloakAuthError` responde `502` e não `401` para o app do seu
usuário não achar que a sessão **dele** expirou.

Senha, segredo e token não aparecem em log, `repr`, mensagem nem nas variáveis
locais do traceback deste pacote. Por isso `password` só aceita `SecretStr`.

## Quando a resposta se perde

O cliente renova o token antes de vencer. Se o Keycloak recusar um token
revogado, ele pega outro e repete uma vez.

Uma leitura que falha é repetida, conforme o `retry_policy`. Uma **escrita** não:
se a resposta se perdeu, ela pode ter valido. Ela só é repetida quando a conexão
nem abriu. O erro diz em qual dos casos você está:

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

Com `maybe_applied` igual a `False`, nada foi gravado, e você pode chamar de
novo.

## Recapitulando

- Dê ao client a role `manage-users` e o escopo `kc-admin-api`.
- Crie a conta com `provisioned_user` e faça o commit **dentro** do bloco.
- `sync_realm_roles` só mexe em `managed`; `merge_attributes` só no que você
  passou.
- Declare os atributos no realm.
- Escrita com `maybe_applied=True`: confira antes de repetir.
- Conferido contra o Keycloak 26.8.4 e o 26.6.4.
