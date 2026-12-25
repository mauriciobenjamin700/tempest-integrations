---
description: "Envie e consulte arquivos no Google Drive com uma conta de serviço, do Cloud Console aos erros, sem framework."
---

# Google Drive

`GoogleDriveClient` chama a Drive API v3 com um token de **conta de serviço**:
sem login de usuário. Ele envia (upload resumível), lista, consulta metadados,
apaga e cria pastas. Ele **não** baixa o conteúdo de um arquivo.

```bash
uv add "tempest-integrations[google-drive]"
```

O backend de upload e o login OAuth com router ficam no `tempest-fastapi-sdk`
([receita](https://mauriciobenjamin700.github.io/tempest-fastapi-sdk/recipes/google-drive/)).

## A conta de serviço

1. No [Google Cloud Console](https://console.cloud.google.com/), ative a
   **Google Drive API** no projeto.
2. Crie uma conta de serviço (sem papel IAM) e baixe uma chave **JSON**.
3. Compartilhe a pasta, ou o Shared Drive, com o `client_email` da chave.
   A conta só enxerga o que foi compartilhado com ela.

!!! warning "O JSON é uma senha"
    Guarde-o no gerenciador de segredos, nunca no repositório.

## Enviar e ler

O exemplo gera uma chave RSA na hora e troca a rede por um
`httpx.MockTransport`. Em produção, troque a primeira parte por
`ServiceAccountCredentials.from_file("drive-sa.json")` e tire o `transport=`.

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

O que aconteceu:

- O provedor assinou um JWT com a chave, trocou-o por um token e o guardou em
  cache até pouco antes de vencer.
- `upload` recebe um iterador assíncrono e abre uma sessão resumível.
  `parent_id=` escolhe a pasta; `file_id=` substitui o conteúdo de um arquivo
  que já existe (um exclui o outro).
- `get_file` levanta `GoogleDriveError` num `404`. `delete_file` devolve
  `False` nesse caso, e apaga sem lixeira.

## Pastas

- `ensure_folder_path(["clientes", "acme"], root_id=...)` cria só o que falta
  e devolve a última pasta. `find_folder_path` só procura, e devolve `None`.
- `find_folder`, `create_folder` e `list_children` fazem um passo de cada vez.
- `list_files(query)` recebe a sintaxe de busca do Drive; escape valores com
  `escape_query_value`.
- Toda chamada envia `supportsAllDrives=true`. Num Shared Drive, passe
  `drive_id=` para restringir a busca a ele.

!!! note "Meu Drive e cota"
    A documentação do Google indica que conta de serviço não tem cota própria,
    e um envio para uma pasta de Meu Drive pode ser recusado. Prefira um Shared
    Drive. Isto não foi medido contra o Google.

## Tentativas e erros

`429`, `5xx`, `403` de limite de taxa e erro de transporte são repetidos até
`max_retries` (padrão 5), com backoff ou o `Retry-After`. Esgotadas as
tentativas, ou em outra recusa, sobe `GoogleDriveError`, com `upstream_status`
e `reason`. Um `private_key` estragado dá `reason="invalid_private_key"`
antes de qualquer requisição.

Numa conta Gmail, sem conta de serviço, `OAuthRefreshTokenProvider` troca um
refresh token que você já tem pelo token de acesso; o cliente é o mesmo. Um
refresh token recusado levanta `GoogleDriveAuthRevokedError`.

Se as suas settings têm os campos `GOOGLE_DRIVE_*`,
`GoogleDriveClient.from_settings(settings)` monta tudo (qualquer objeto do
`GoogleDriveSettingsProtocol` serve). Feche com `await drive.aclose()`.

## Recapitulando

- Ative a API, crie a conta de serviço e compartilhe a pasta com ela.
- `ServiceAccountTokenProvider` + `GoogleDriveClient` cuidam do token e do envio.
- A leitura é de metadados: `get_file`, `list_children`, `list_files`.
- Recusa vira `GoogleDriveError`, com status e `reason`.
