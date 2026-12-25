"""``KeycloakAdminClient`` over ``FakeKeycloakServer``: token, retries, errors."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from tempest_common.errors import register_error_class
from tempest_common.http import RetryPolicy

from tempest_integrations.identity.keycloak import (
    KEYCLOAK_ADMIN_SCOPE,
    KeycloakAdminClient,
    KeycloakAuthError,
    KeycloakError,
    KeycloakNewUser,
    KeycloakRefusedError,
    KeycloakUnavailableError,
)
from tempest_integrations.testing import FakeKeycloakServer
from tests.integrations.identity.keycloak._scenarios import (
    DECLARED,
    ROLES,
    SCENARIOS,
    Scenario,
    new_user,
)


def server(*, token_lifetime: int = 300) -> FakeKeycloakServer:
    """Build the realm the scenarios expect."""
    return FakeKeycloakServer(
        roles=ROLES, declared_attributes=DECLARED, token_lifetime=token_lifetime
    )


def answering(*answers: httpx.Response) -> KeycloakAdminClient:
    """Build a client whose admin requests get fixed answers, in order.

    Args:
        *answers (httpx.Response): One per admin request.

    Returns:
        KeycloakAdminClient: The client.
    """
    queue = list(answers)

    def handle(request: httpx.Request) -> httpx.Response:
        """Issue a token, or answer the next one in the queue."""
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 60})
        return queue.pop(0)

    return KeycloakAdminClient(
        base_url="https://kc.test/auth/",
        realm="demo",
        client_id="svc",
        client_secret="s3cret",
        retry_policy=RetryPolicy(max_attempts=1),
        transport=httpx.MockTransport(handle),
    )


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item.__name__)
async def test_scenario(scenario: Scenario) -> None:
    """The scenarios ``test_live.py`` runs against Keycloak."""
    async with server().client() as admin:
        await scenario(admin)


class TestToken:
    """One token, renewed early, once, and never in a loop."""

    async def test_it_is_cached(self) -> None:
        """Three calls, one token request."""
        fake = server()
        async with fake.client() as admin:
            for _ in range(3):
                await admin.find_user_by_username("ana")
        assert fake.requests.count("POST /token") == 1

    async def test_it_is_renewed_before_it_expires(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """300 s of life and a margin of 30: kept at 269 s, renewed at 271 s."""
        now = 1000.0
        monkeypatch.setattr(
            "tempest_integrations.identity.keycloak._transport.time.monotonic",
            lambda: now,
        )
        fake = server()
        admin = fake.client()
        await admin.find_user_by_username("ana")
        now += 269
        await admin.find_user_by_username("ana")
        assert fake.requests.count("POST /token") == 1
        now += 2
        await admin.find_user_by_username("ana")
        assert fake.requests.count("POST /token") == 2

    async def test_a_short_lifetime_is_still_cached(self) -> None:
        """The margin is capped at half the lifetime."""
        fake = server(token_lifetime=20)
        async with fake.client() as admin:
            await admin.find_user_by_username("ana")
            await admin.find_user_by_username("ana")
        assert fake.requests.count("POST /token") == 1

    async def test_concurrent_calls_share_one_request(self) -> None:
        """Ten callers without a token wait for the same one."""
        fake = server()
        async with fake.client() as admin:
            await asyncio.gather(
                *(admin.find_user_by_username("ana") for _ in range(10))
            )
        assert fake.requests.count("POST /token") == 1

    async def test_a_revoked_token_is_renewed_once(self) -> None:
        """Ten callers get ``401``; one renewal serves them all."""
        fake = server()
        async with fake.client() as admin:
            await admin.find_user_by_username("ana")
            fake.revoke_tokens()
            await asyncio.gather(
                *(admin.find_user_by_username("ana") for _ in range(10))
            )
        assert fake.requests.count("POST /token") == 2

    async def test_a_late_401_does_not_discard_the_new_token(self) -> None:
        """The refusal of the old token arrives after somebody renewed it."""
        fake = server()
        late = asyncio.Event()

        async def handle(request: httpx.Request) -> httpx.Response:
            """Hold the answer of the request that looks for ``slow``."""
            response = fake.handle(request)
            if response.status_code == 401 and "slow" in str(request.url):
                await late.wait()
            return response

        admin = KeycloakAdminClient(
            base_url="https://kc.test",
            realm="demo",
            client_id="svc",
            client_secret="s",
            transport=httpx.MockTransport(handle),
        )
        await admin.find_user_by_username("ana")
        fake.revoke_tokens()
        slow = asyncio.create_task(admin.find_user_by_username("slow"))
        await asyncio.sleep(0)
        await admin.find_user_by_username("ana")
        late.set()
        await slow
        assert fake.requests.count("POST /token") == 2

    async def test_a_write_refused_with_401_is_sent_again(self) -> None:
        """``401`` proves that nothing was written."""
        fake = server()
        async with fake.client() as admin:
            await admin.find_user_by_username("ana")
            fake.revoke_tokens()
            await admin.create_user(new_user())
        assert fake.requests.count("POST /users") == 2
        assert len(fake.users) == 1

    async def test_a_second_401_is_the_end(self) -> None:
        """A client without the scope does not loop; the answer is ``502``."""
        fake = server()
        fake.fail_next("GET", "/users", 401)
        fake.fail_next("GET", "/users", 401)
        async with fake.client() as admin:
            with pytest.raises(KeycloakAuthError) as caught:
                await admin.find_user_by_username("ana")
        assert caught.value.upstream_status == 401
        assert caught.value.status_code == 502
        assert fake.requests.count("GET /users") == 2

    async def test_the_grant_sends_the_scope_only_when_asked(self) -> None:
        """An unknown scope is a ``400`` in Keycloak, so it is opt-in."""
        fake = server()
        forms: list[str] = []

        def spy(request: httpx.Request) -> httpx.Response:
            """Keep the token form and pass the request on."""
            if request.url.path.endswith("/token"):
                forms.append(request.content.decode())
            return fake.handle(request)

        for scope in (None, KEYCLOAK_ADMIN_SCOPE):
            admin = KeycloakAdminClient(
                base_url="https://kc.test",
                realm="demo",
                client_id="svc",
                client_secret="a&b=c",
                scope=scope,
                transport=httpx.MockTransport(spy),
            )
            await admin.find_user_by_username("ana")
        base = "grant_type=client_credentials&client_id=svc&client_secret=a%26b%3Dc"
        assert forms == [base, f"{base}&scope=kc-admin-api"]

    async def test_a_refused_client_keeps_the_reason(self) -> None:
        """The body Keycloak 26.8.4 answers to a wrong secret."""
        body = {
            "error": "unauthorized_client",
            "error_description": "Invalid client or Invalid client credentials",
        }
        admin = KeycloakAdminClient(
            base_url="https://kc.test",
            realm="demo",
            client_id="svc",
            client_secret="wrong",
            transport=httpx.MockTransport(lambda _: httpx.Response(401, json=body)),
        )
        with pytest.raises(KeycloakAuthError) as caught:
            await admin.get_user("x")
        assert caught.value.message == body["error_description"]
        assert caught.value.reason == "unauthorized_client"

    async def test_an_answer_without_a_token_is_an_error(self) -> None:
        """A login page in front of Keycloak answers ``200`` with HTML."""
        admin = KeycloakAdminClient(
            base_url="https://kc.test",
            realm="demo",
            client_id="svc",
            client_secret="s",
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, text="<html>login</html>")
            ),
        )
        with pytest.raises(KeycloakError, match="without a token"):
            await admin.get_user("x")


class TestRetries:
    """Reads repeat; a write repeats only if it never left."""

    async def test_a_read_survives_a_lost_answer(self) -> None:
        """Two failures, then the answer."""
        fake = server()
        fake.fail_next("GET", "/users", httpx.ReadTimeout("slow"))
        fake.fail_next("GET", "/users", 503)
        async with fake.client() as admin:
            assert await admin.find_user_by_username("ana") is None
        assert fake.requests.count("GET /users") == 3

    @pytest.mark.parametrize(
        "failure",
        [
            httpx.ReadTimeout("slow"),
            httpx.ReadError("reset"),
            httpx.RemoteProtocolError("closed"),
            502,
            503,
            504,
        ],
        ids=str,
    )
    async def test_a_write_with_a_lost_answer_is_sent_once(
        self, failure: httpx.HTTPError | int
    ) -> None:
        """The account exists, and the error says it may."""
        fake = server()
        fake.fail_next("POST", "/users", failure, lose_answer=True)
        user = new_user()
        async with fake.client() as admin:
            with pytest.raises(KeycloakUnavailableError) as caught:
                await admin.create_user(user)
            assert caught.value.maybe_applied
            assert caught.value.details["maybe_applied"] is True
            assert caught.value.status_code == 503
            assert await admin.find_user_by_username(user.username) is not None
        assert fake.requests.count("POST /users") == 1

    async def test_every_write_is_sent_once(self) -> None:
        """Update, delete, grant, revoke and e-mail, not only the creation."""
        fake = server()
        async with fake.client() as admin:
            user_id = await admin.create_user(new_user())
            fake.assign_role(user_id, "buyer")
            for method, path, call in (
                ("PUT", user_id, admin.merge_attributes(user_id, {"tenant": "a"})),
                (
                    "POST",
                    "/realm",
                    admin.sync_realm_roles(user_id, desired=ROLES, managed=ROLES),
                ),
                (
                    "DELETE",
                    "/realm",
                    admin.sync_realm_roles(user_id, desired=[], managed=ROLES),
                ),
                ("PUT", "-email", admin.send_required_actions(user_id, ["X"])),
                ("DELETE", user_id, admin.delete_user(user_id)),
            ):
                fake.requests.clear()
                fake.fail_next(method, path, httpx.ReadError("x"), lose_answer=True)
                with pytest.raises(KeycloakUnavailableError) as caught:
                    await call
                assert caught.value.maybe_applied
                writes = [line for line in fake.requests if not line.startswith("GET")]
                assert len(writes) == 1, writes

    async def test_a_write_that_never_left_is_sent_again(self) -> None:
        """No connection, no account."""
        fake = server()
        fake.fail_next("POST", "/users", httpx.ConnectError("refused"))
        async with fake.client() as admin:
            await admin.create_user(new_user())
        assert len(fake.users) == 1

    async def test_a_dead_server_is_503_and_nothing_was_written(self) -> None:
        """Three attempts, then the error with its cause."""
        fake = server()
        for _ in range(3):
            fake.fail_next("POST", "/users", httpx.ConnectError("refused"))
        async with fake.client() as admin:
            with pytest.raises(KeycloakUnavailableError) as caught:
                await admin.create_user(new_user())
        assert not caught.value.maybe_applied
        assert caught.value.reason == "ConnectError"
        assert isinstance(caught.value.__cause__, httpx.ConnectError)
        assert fake.requests.count("POST /users") == 3

    async def test_the_policy_can_refuse_to_repeat_a_slow_read(self) -> None:
        """``retry_on_read_timeout=False`` is honoured."""
        fake = server()
        fake.fail_next("GET", "/users", httpx.ReadTimeout("slow"))
        policy = RetryPolicy(retry_on_read_timeout=False)
        async with fake.client(retry_policy=policy) as admin:
            with pytest.raises(KeycloakUnavailableError):
                await admin.find_user_by_username("ana")


class TestRefusals:
    """The status and the message are Keycloak's own."""

    @pytest.mark.parametrize(
        "status,body,message",
        [
            (
                400,
                {
                    "errors": [
                        {
                            "field": "username",
                            "errorMessage": "error-invalid-length",
                            "params": ["username", 3, 255],
                        },
                        {
                            "field": "email",
                            "errorMessage": "error-invalid-email",
                            "params": ["email", "notanemail"],
                        },
                    ]
                },
                "username: error-invalid-length; email: error-invalid-email",
            ),
            (
                400,
                {
                    "error": "invalidPasswordMinLengthMessage",
                    "error_description": "Invalid password: minimum length 12.",
                },
                "Invalid password: minimum length 12.",
            ),
            (403, {"error": "HTTP 403 Forbidden"}, "HTTP 403 Forbidden"),
            (429, None, "Keycloak refused the request"),
        ],
    )
    async def test_status_and_message(
        self, status: int, body: object, message: str
    ) -> None:
        """Bodies copied from Keycloak 26.8.4, except the last."""
        admin = answering(httpx.Response(status, json=body))
        with pytest.raises(KeycloakRefusedError) as caught:
            await admin.create_user(new_user())
        assert caught.value.status_code == caught.value.upstream_status == status
        assert caught.value.message == message
        assert not caught.value.maybe_applied

    async def test_an_email_keycloak_could_not_send(self) -> None:
        """A ``500`` is not "unavailable": Keycloak answered and said why."""
        text = "Failed to send execute actions email: Invalid sender address 'null'"
        admin = answering(httpx.Response(500, json={"errorMessage": text}))
        with pytest.raises(KeycloakError) as caught:
            await admin.send_required_actions("u", ["UPDATE_PASSWORD"])
        assert type(caught.value) is KeycloakError
        assert caught.value.status_code == 502
        assert caught.value.upstream_status == 500
        assert caught.value.message == text
        assert caught.value.maybe_applied

    async def test_a_registered_class_is_what_comes_out(self) -> None:
        """The way a web layer plugs its own exception in."""

        class MineError(KeycloakRefusedError):
            """A web layer's class."""

        previous = register_error_class(KeycloakRefusedError, MineError)
        try:
            with pytest.raises(MineError) as caught:
                await answering(httpx.Response(403, json={})).get_user("u")
        finally:
            register_error_class(KeycloakRefusedError, previous)
        assert caught.value.status_code == 403

    async def test_html_where_json_was_expected(self) -> None:
        """A proxy page with ``200`` is an error, not an empty account."""
        for call in ("get_user", "find_user_by_username", "list_realm_roles"):
            admin = answering(httpx.Response(200, text="<html></html>"))
            with pytest.raises(KeycloakError) as caught:
                await getattr(admin, call)("u")
            assert caught.value.reason == "malformed_answer"

    async def test_a_creation_without_location(self) -> None:
        """The account exists and its id is unknown."""
        with pytest.raises(KeycloakError) as caught:
            await answering(httpx.Response(201)).create_user(new_user())
        assert caught.value.maybe_applied


class TestRequests:
    """What goes on the wire."""

    async def test_roles_are_granted_before_they_are_revoked(self) -> None:
        """A revocation that fails leaves the user with more, not less."""
        fake = server()
        async with fake.client() as admin:
            user_id = await admin.create_user(new_user())
            fake.assign_role(user_id, "buyer")
            fake.requests.clear()
            fake.fail_next("DELETE", "/realm", 500)
            with pytest.raises(KeycloakError):
                await admin.sync_realm_roles(
                    user_id, desired=["producer"], managed=ROLES
                )
            assert fake.roles_of(user_id) == ["buyer", "producer"]
            verbs = [line.split()[0] for line in fake.requests]
            assert verbs == ["GET", "GET", "POST", "DELETE"]
            await admin.sync_realm_roles(user_id, desired=["producer"], managed=ROLES)
        assert fake.roles_of(user_id) == ["producer"]

    async def test_a_role_outside_managed_is_refused_before_any_request(self) -> None:
        """Asking for it is a mistake of the caller, not something to skip."""
        fake = server()
        async with fake.client() as admin:
            with pytest.raises(ValueError, match="auditor"):
                await admin.sync_realm_roles(
                    "u", desired=["auditor"], managed=["buyer"]
                )
        assert fake.requests == []

    async def test_the_default_role_is_ignored_in_both_lists(self) -> None:
        """Neither revoked for being managed nor granted for being desired."""
        fake = server()
        async with fake.client() as admin:
            user_id = await admin.create_user(new_user())
            for desired in ([], ["default-roles-demo"]):
                changes = await admin.sync_realm_roles(
                    user_id, desired=desired, managed=["default-roles-demo"]
                )
                assert changes.granted == changes.revoked == ()
            assert await admin.list_realm_roles(user_id) == ["default-roles-demo"]

    async def test_a_string_is_not_a_list_of_names(self) -> None:
        """``roles="buyer"`` would be five roles."""
        async with server().client() as admin:
            with pytest.raises(TypeError, match="roles"):
                async with admin.provisioned_user(new_user(), roles="buyer"):
                    pass
            with pytest.raises(TypeError, match="actions"):
                await admin.send_required_actions("u", "UPDATE_PASSWORD")
            with pytest.raises(ValueError, match="empty"):
                await admin.send_required_actions("u", [])

    async def test_concurrent_merges_of_one_user_do_not_lose_each_other(self) -> None:
        """Without the lock both read the same account and the last one wins."""
        fake = FakeKeycloakServer(unmanaged_attributes=True)

        async def slow(request: httpx.Request) -> httpx.Response:
            """Give way to the other merges before answering."""
            await asyncio.sleep(0)
            return fake.handle(request)

        admin = KeycloakAdminClient(
            base_url="https://kc.test",
            realm="demo",
            client_id="svc",
            client_secret="s",
            transport=httpx.MockTransport(slow),
        )
        user_id = await admin.create_user(new_user())
        await asyncio.gather(
            *(admin.merge_attributes(user_id, {f"a{n}": str(n)}) for n in range(5))
        )
        stored = (await admin.get_user(user_id)).attributes
        assert stored == {f"a{n}": [str(n)] for n in range(5)}

    async def test_the_whole_representation_goes_back(self) -> None:
        """A field this package does not know is sent back too."""
        account = {
            "id": "u",
            "username": "ana",
            "federationLink": "ldap",
            "attributes": {"a": ["1"]},
        }
        sent: list[object] = []

        def handle(request: httpx.Request) -> httpx.Response:
            """Answer the account and keep what is written."""
            if request.url.path.endswith("/token"):
                return httpx.Response(200, json={"access_token": "t"})
            if request.method == "PUT":
                sent.append(json.loads(request.content))
                return httpx.Response(204)
            return httpx.Response(200, json=sent[-1] if sent else account)

        admin = KeycloakAdminClient(
            base_url="https://kc.test",
            realm="demo",
            client_id="svc",
            client_secret="s",
            transport=httpx.MockTransport(handle),
        )
        await admin.merge_attributes("u", {"b": "2"})
        assert sent == [{**account, "attributes": {"a": ["1"], "b": ["2"]}}]

    async def test_a_failed_read_back_says_the_write_stands(self) -> None:
        """The merge was applied; only the confirmation failed."""
        fake = server()
        async with fake.client(retry_policy=RetryPolicy(max_attempts=1)) as admin:
            user_id = await admin.create_user(new_user())
            get = f"/users/{user_id}"
            fake.fail_next("PUT", get, 204, lose_answer=True)
            original = fake.handle

            merging = admin.merge_attributes(user_id, {"tenant": "t1"})
            reads = 0

            def second_read_fails(request: httpx.Request) -> httpx.Response:
                """Fail the read that follows the write."""
                nonlocal reads
                reads += request.method == "GET"
                return httpx.Response(503) if reads == 2 else original(request)

            admin._transport._http._client._transport = httpx.MockTransport(
                second_read_fails
            )
            with pytest.raises(KeycloakUnavailableError) as caught:
                await merging
        assert caught.value.maybe_applied
        assert fake.users[user_id]["attributes"] == {"tenant": ["t1"]}

    async def test_the_email_carries_its_options(self) -> None:
        """Only what was given goes in the query string."""
        fake = server()
        async with fake.client() as admin:
            user_id = await admin.create_user(new_user())
            await admin.send_required_actions(user_id, ["UPDATE_PASSWORD"])
            await admin.send_required_actions(
                user_id,
                ["VERIFY_EMAIL"],
                client_id="shop",
                redirect_uri="https://shop.test/",
                lifespan_seconds=600,
            )
        assert [(mail.actions, mail.params) for mail in fake.emails] == [
            (("UPDATE_PASSWORD",), {}),
            (
                ("VERIFY_EMAIL",),
                {
                    "client_id": "shop",
                    "redirect_uri": "https://shop.test/",
                    "lifespan": "600",
                },
            ),
        ]

    async def test_a_relative_path_of_the_server_is_kept(self) -> None:
        """``https://kc.test/auth/`` is where older deployments answer."""
        seen: list[str] = []

        def handle(request: httpx.Request) -> httpx.Response:
            """Keep the URL."""
            seen.append(str(request.url))
            return httpx.Response(200, json={"access_token": "t"})

        admin = KeycloakAdminClient(
            base_url="https://kc.test/auth/",
            realm="my realm",
            client_id="svc",
            client_secret="s",
            transport=httpx.MockTransport(handle),
        )
        with pytest.raises(KeycloakError):
            await admin.get_user("a/b?c")
        assert seen == [
            "https://kc.test/auth/realms/my%20realm/protocol/openid-connect/token",
            "https://kc.test/auth/admin/realms/my%20realm/users/a%2Fb%3Fc",
        ]

    @pytest.mark.parametrize("user_id", ["", ".", ".."])
    async def test_an_id_that_would_climb_the_path(self, user_id: str) -> None:
        """``DELETE /users/..`` would be ``DELETE`` of the realm."""
        fake = server()
        async with fake.client() as admin:
            for call in (
                admin.get_user(user_id),
                admin.delete_user(user_id),
                admin.list_realm_roles(user_id),
                admin.merge_attributes(user_id, {}),
                admin.send_required_actions(user_id, ["X"]),
                admin.sync_realm_roles(user_id, desired=[], managed=[]),
            ):
                with pytest.raises(ValueError, match="user_id"):
                    await call
        assert fake.requests == []

    @pytest.mark.parametrize(
        "changes",
        [
            {"base_url": "kc.test"},
            {"realm": ".."},
            {"client_id": ""},
            {"client_secret": ""},
        ],
    )
    def test_a_configuration_that_cannot_work(self, changes: dict[str, str]) -> None:
        """A forgotten environment variable fails at start-up."""
        options = {
            "base_url": "https://kc.test",
            "realm": "demo",
            "client_id": "svc",
            "client_secret": "s",
            **changes,
        }
        with pytest.raises(ValueError, match=r"base_url|realm|client_"):
            KeycloakAdminClient(**options)  # type: ignore[arg-type]

    def test_a_new_user_is_checked(self) -> None:
        """Blank username, and a password that is not a secret."""
        with pytest.raises(ValueError, match="username"):
            KeycloakNewUser(username=" ")
        with pytest.raises(TypeError, match="SecretStr") as caught:
            KeycloakNewUser(username="ana", password="hunter2")  # type: ignore[arg-type]
        assert "hunter2" not in str(caught.value)
