from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_kmsclient import KmsClient
from atlas_mcpgateway.errors import Conflict, Invalid
from atlas_mcpgateway.invocation.grant import sign
from atlas_netguard import AddressBlocked
from conftest import LOCAL_KMS
from fake_upstreams import REST_KEY, FakeRest
from gateway_testkit import (
    ADMIN,
    ALICE,
    ATLAS,
    BOB,
    CAROL,
    OTHER_TENANT,
    TEST_TENANT,
    FakePermissions,
    agent_key,
    apply_user_key,
    as_user,
    in_tenant,
    mcp_client,
)
from pydantic import SecretStr

GRANT_SECRET = "grant-secret-for-tests"


@pytest.fixture
def grant_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    from atlas_mcpgateway.settings import get_settings

    monkeypatch.setattr(get_settings(), "identity_grant_secret", SecretStr(GRANT_SECRET))
    yield GRANT_SECRET


@pytest.fixture
async def app(grant_secret: str, perms: FakePermissions) -> AsyncIterator[Any]:
    from atlas_mcpgateway.api.app import create_app

    application = create_app(uc=perms)
    async with application.router.lifespan_context(application):
        yield application


def _platform_spec(base: str, name: str = "kb", **over: Any) -> dict[str, Any]:
    return {
        "kind": "rest",
        "name": name,
        "display_name": "知识库",
        "description": "平台的知识库",
        "connection": {"base_url": f"{base}/rest/api", "spec_url": ""},
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        "tools": [
            {
                "name": "get_customer",
                "description": "按 id 查客户",
                "effect": "read",
                "mapping": {
                    "method": "GET",
                    "path": "/customers/{id}",
                    "params": [{"name": "id", "in": "path", "type": "string", "required": True}],
                },
            }
        ],
        **over,
    }


async def _register_platform(spec: dict[str, Any], settings: Any = None) -> Any:
    from atlas_mcpgateway import wiring
    from atlas_mcpgateway.__main__ import add_service
    from atlas_mcpgateway.db.session import get_sessionmaker
    from atlas_mcpgateway.settings import get_settings
    from atlas_mcpgateway.upstream.gateway import UpstreamGateway

    settings = settings or get_settings()
    upstream = UpstreamGateway(settings, KmsClient(LOCAL_KMS))
    try:
        async with get_sessionmaker()() as s:
            catalog = wiring.catalog(s, settings, FakePermissions(), upstream, platform=True)
            row = await add_service(catalog, spec, owner="ops-cli")
            await s.commit()
            return row
    finally:
        await upstream.aclose()


async def test_a_platform_service_is_visible_to_every_tenant_and_read_only(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    row = await _register_platform(_platform_spec(upstream_base))
    assert row.platform and row.visibility == "public"

    for headers in (as_user(ADMIN), in_tenant(OTHER_TENANT, **as_user(ADMIN))):
        listed = (await client.get("/api/v1/services", headers=headers)).json()
        kb = next(s for s in listed if s["name"] == "kb")
        assert kb["platform"] is True and kb["tool_count"] == 1
    detail = (await client.get("/api/v1/services/kb", headers=as_user(ADMIN))).json()
    assert detail["platform"] is True and detail["can_manage"] is False
    r = await client.patch("/api/v1/services/kb", json={"description": "x"}, headers=as_user(ADMIN))
    assert r.status_code == 403 and "平台服务" in r.json()["message"]
    r = await client.post("/api/v1/services/kb/disable", headers=as_user(ADMIN))
    assert r.status_code == 403
    body = {**_platform_spec(upstream_base), "visibility": "public", "selected": []}
    body.pop("tools")
    r = await client.post("/api/v1/services", json=body, headers=as_user(ADMIN))
    assert r.status_code == 409 and "平台服务" in r.json()["message"]
    assert await _register_platform(_platform_spec(upstream_base)) is None


async def test_metadata_includes_platform_services_only_when_asked_by_name(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _register_platform(_platform_spec(upstream_base))
    spec = _platform_spec(upstream_base, name="search", visibility="public")
    r = await client.put(
        "/internal/services/search", json={"owner_uid": ALICE, "service": spec}, headers=ATLAS
    )
    assert r.status_code == 200, r.text

    async def ask(query: str) -> dict[str, tuple[bool, list[str]]]:
        body = (await client.get(f"/internal/metadata{query}", headers=ATLAS)).json()
        return {
            s["name"]: (s["platform"], [t["name"] for t in s["tools"]]) for s in body["services"]
        }

    assert await ask("") == {"search": (False, ["get_customer"])}
    assert await ask("?names=kb") == {"kb": (True, ["get_customer"])}
    assert set(await ask("?names=kb,search,nothing")) == {"kb", "search"}
    assert await ask("?names=") == {}


async def test_platform_names_are_reserved_and_only_rest_or_grpc(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    body = {
        "kind": "rest",
        "name": "crm",
        "visibility": "public",
        "connection": {"base_url": f"{upstream_base}/rest/api", "spec_url": ""},
        "credential": {"type": "none"},
        "selected": [],
    }
    assert (
        await client.post("/api/v1/services", json=body, headers=as_user(ADMIN))
    ).status_code == 201
    with pytest.raises(Conflict):
        await _register_platform(_platform_spec(upstream_base, name="crm"))
    with pytest.raises(Invalid, match="平台服务只能是 REST、gRPC"):
        await _register_platform(
            {
                "kind": "mcp",
                "name": "proxy",
                "connection": {"url": f"{upstream_base}/mcp/x"},
                "credential": {"type": "none"},
            }
        )


def _signed(thread: str, auth_uid: str, uid: str, tenant: str = TEST_TENANT) -> str:
    return sign(GRANT_SECRET, thread=thread, auth_uid=auth_uid, uid=uid, tenant=UUID(tenant))


async def _identity_of_call(
    app: Any, fake_rest: FakeRest, secret: str, **headers: str
) -> tuple[str | None, str | None]:
    async with mcp_client(app, "kb", secret, **headers) as c:
        assert (await c.call_tool_mcp("get_customer", {"id": "C1"})).is_error is False
    sent = fake_rest.seen[-1][3]
    return sent.get("x-auth-uid"), sent.get("x-uid")


async def test_a_personal_key_calls_as_its_owner_whatever_else_is_sent(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _register_platform(_platform_spec(upstream_base))
    key = await apply_user_key(client, ALICE)

    assert await _identity_of_call(app, fake_rest, key["secret"]) == (ALICE, ALICE)
    headers = fake_rest.seen[-1][3]
    assert headers["x-tenant-id"] == TEST_TENANT and headers["x-api-key"] == REST_KEY
    as_others = {"X-Identity-Grant": _signed("t", BOB, CAROL), "X-Uid": BOB, "X-Auth-Uid": ADMIN}
    assert await _identity_of_call(app, fake_rest, key["secret"], **as_others) == (ALICE, ALICE)

    theirs = await client.post("/api/v1/keys/me", headers=in_tenant(OTHER_TENANT, **as_user(BOB)))
    assert await _identity_of_call(app, fake_rest, theirs.json()["secret"]) == (BOB, BOB)
    assert fake_rest.seen[-1][3]["x-tenant-id"] == OTHER_TENANT


async def test_an_agent_key_says_who_it_acts_for_only_with_an_identity_grant(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _register_platform(_platform_spec(upstream_base))
    key = str((await agent_key(client, "agt_1"))["key"])

    granted = {"X-Identity-Grant": _signed("thread-9", BOB, CAROL), "X-Thread-Id": "forged"}
    assert await _identity_of_call(app, fake_rest, key, **granted) == (BOB, CAROL)
    headers = fake_rest.seen[-1][3]
    assert headers["x-thread-id"] == "thread-9" and headers["x-tenant-id"] == TEST_TENANT

    claimed = {"X-Uid": BOB, "X-Auth-Uid": ADMIN, "X-Run-Id": "run-1"}
    assert await _identity_of_call(app, fake_rest, key, **claimed) == (None, None)
    headers = fake_rest.seen[-1][3]
    assert headers["x-run-id"] == "run-1" and headers["x-tenant-id"] == TEST_TENANT


async def test_trying_someone_elses_key_does_not_act_as_them(
    client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _register_platform(_platform_spec(upstream_base))
    alice, admin = await apply_user_key(client, ALICE), await apply_user_key(client, ADMIN)
    robot = (await agent_key(client, "agt_1"))["key_uid"]

    async def tried(key_id: str, by: str) -> tuple[str | None, str | None]:
        r = await client.post(
            "/api/v1/services/kb/tools/get_customer/call",
            json={"key_id": key_id, "arguments": {"id": "C1"}},
            headers=as_user(by),
        )
        assert r.json()["result"]["structuredContent"]["id"] == "C1", r.text
        sent = fake_rest.seen[-1][3]
        return sent.get("x-auth-uid"), sent.get("x-uid")

    assert await tried(alice["id"], ALICE) == (ALICE, ALICE)
    assert await tried(admin["id"], ADMIN) == (ADMIN, ADMIN)
    assert await tried(alice["id"], ADMIN) == (None, None)
    assert await tried(robot, ADMIN) == (None, None)


async def test_a_bad_identity_grant_is_rejected(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _register_platform(_platform_spec(upstream_base))
    key = await agent_key(client, "agt_1")

    async def tools_list(grant: str) -> httpx.Response:
        return await client.post(
            "/mcp/kb",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Authorization": f"Bearer {key['key']}",
                "Accept": "application/json, text/event-stream",
                "X-Identity-Grant": grant,
            },
        )

    forged = sign("wrong-secret", thread="t", auth_uid=BOB, uid=BOB, tenant=UUID(TEST_TENANT))
    for bad in (forged, "not-a-grant", _signed("t", BOB, BOB, tenant=OTHER_TENANT)):
        r = await tools_list(bad)
        assert r.status_code == 401, r.text
        assert r.json()["error"]["data"]["reason"] == "grant_invalid"
        assert r.json()["error"]["code"] == -32047


async def test_platform_upstreams_skip_the_address_check() -> None:
    from atlas_mcpgateway.settings import get_settings
    from atlas_mcpgateway.upstream.gateway import UpstreamGateway
    from atlas_mcpgateway.upstream.guard import UpstreamBlocked
    from atlas_mcpgateway.upstream.spec import UpstreamSpec

    settings = get_settings().model_copy(update={"upstream_allow_cidrs": []})
    upstream = UpstreamGateway(settings, KmsClient(LOCAL_KMS))
    connection = {"base_url": "http://127.0.0.1:8050", "spec_url": ""}
    try:
        with pytest.raises(UpstreamBlocked):
            await upstream.check_addresses(UpstreamSpec("rest", connection))
        await upstream.check_addresses(UpstreamSpec("rest", connection, platform=True))
    finally:
        await upstream.aclose()


async def test_tenant_calls_are_checked_when_connecting(upstream_base: str) -> None:
    from atlas_mcpgateway.settings import get_settings
    from atlas_mcpgateway.upstream.gateway import UpstreamGateway
    from atlas_mcpgateway.upstream.guard import UpstreamBlocked
    from atlas_mcpgateway.upstream.spec import ToolBinding, UpstreamSpec

    settings = get_settings().model_copy(update={"upstream_allow_cidrs": []})
    upstream = UpstreamGateway(settings, KmsClient(LOCAL_KMS))
    connection = {"base_url": f"{upstream_base}/rest/api", "spec_url": ""}
    binding = ToolBinding("get", {"method": "GET", "path": "/customers/C1", "params": []})
    try:
        with pytest.raises(UpstreamBlocked, match="内部网络"):
            await upstream.call(UpstreamSpec("rest", connection), binding, {}, {})
        result = await upstream.call(
            UpstreamSpec("rest", connection, platform=True), binding, {}, {}
        )
        assert "unauthorized" in result["content"][0]["text"]
        with pytest.raises(UpstreamBlocked):
            await upstream.probe(f"{upstream_base}/rest/openapi.json")
        mcp = UpstreamSpec("mcp", {"url": f"{upstream_base}/mcp/jira", "transport": "streamable"})
        with pytest.raises(UpstreamBlocked, match="内部网络"):
            await upstream.call(mcp, ToolBinding("search_issues"), {}, {})
        grpc = UpstreamSpec("grpc", {"address": "localhost:50051", "tls": "plaintext"})
        with pytest.raises(AddressBlocked):
            await upstream._grpc._channel(grpc)
        await upstream._grpc._channel(UpstreamSpec("grpc", grpc.connection, platform=True))
    finally:
        await upstream.aclose()


async def test_registering_a_platform_service_at_an_internal_address(
    client: httpx.AsyncClient,
) -> None:
    from atlas_mcpgateway.settings import get_settings

    strict = get_settings().model_copy(update={"upstream_allow_cidrs": []})
    row = await _register_platform(_platform_spec("http://127.0.0.1:9", name="kb-internal"), strict)
    assert row.platform and row.connection["base_url"] == "http://127.0.0.1:9/rest/api"


async def test_atlas_provisions_a_service_into_a_new_tenant(
    client: httpx.AsyncClient, upstream_base: str, perms: FakePermissions
) -> None:
    from atlas_mcpgateway.access.usercenter import DATA_SERVER

    spec = _platform_spec(upstream_base, name="search", visibility="public")
    body = {"owner_uid": ALICE, "service": spec}
    r = await client.put("/internal/services/search", json=body, headers=ATLAS)
    assert r.status_code == 200, r.text
    assert r.json() == {"name": "search", "created": True}
    assert perms.owners_of(DATA_SERVER, "search") == {ALICE}
    mine = (await client.get("/api/v1/services/search", headers=as_user(ALICE))).json()
    assert (mine["platform"], mine["visibility"], mine["tool_count"]) == (False, "public", 1)
    other = in_tenant(OTHER_TENANT, **as_user(ADMIN))
    assert (await client.get("/api/v1/services/search", headers=other)).status_code == 404
    again = await client.put("/internal/services/search", json=body, headers=ATLAS)
    assert again.json() == {"name": "search", "created": False}
    r = await client.put("/internal/services/other", json=body, headers=ATLAS)
    assert r.status_code == 400
    r = await client.put("/internal/services/search", json=body, headers={"X-Caller-App": "x"})
    assert r.status_code == 403
