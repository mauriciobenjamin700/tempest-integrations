# CLAUDE.md — tempest-integrations

Clientes de provedores de terceiros do `tempest-fastapi-sdk`
(`tempest_fastapi_sdk.integrations`), sem framework web.

- **Nunca importe `tempest_fastapi_sdk`, fastapi, starlette nem sqlalchemy.**
  Guard: `tests/test_no_framework_import_guard.py`. O SDK é dependência só do
  grupo `dev`: o gerador de cliente mora lá e `scripts/regen_*.py` o chama.
- **Código gerado não se edita.** `client.py`/`schemas.py` com `Do not edit by
  hand` saem de `make <provedor>-regen`; o ruff do grupo `dev` está fixado
  porque a saída é formatada por ele.
- **Erro sobe por `XError.build(...)`**, sobre `TempestError`
  (`tempest_integrations/errors.py`).
- **Referência a outro repositório leva o nome dele.** Arquivo citado em
  docstring existe aqui, e issue se escreve `tempest-fastapi-sdk#238`, nunca
  o número sozinho. Guard: `tests/test_docstring_reference_guard.py`.
- Pacote publicado: docstring em inglês, layout flat, re-export explícito.
