from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from atlas_agent import kms as atlas_kms
from atlas_agent.api.app import create_app
from atlas_agent.auth.catalog import AGENT_DATA
from atlas_agent.db.models import Agent, ServiceModel
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.schemas.agent import AgentCreate, AgentSpecIn, ModelSpecIn
from atlas_agent.services.agent import AgentService
from atlas_appconfig.db import config_table, revision_table
from atlas_tenancy import TenantScope
from fastapi import FastAPI
from httpx import ASGITransport

from tests.fake_model_platform import FakeModelPlatform
from tests.fake_uc import AS_USER, TEST_TENANT, TEST_USER, FakeUC
from tests.ops_env import ops_call

QWEN = "qwen4-35b-a3b"
TEMPLATE = "/ops/v1/tenant-setup/general-agent"
CJK = re.compile(r"[一-鿿]")


@pytest.fixture
def tenant() -> UUID:
    return uuid4()


@pytest.fixture
def admin(fake_user_center: FakeUC, tenant: UUID) -> UUID:
    uid = uuid4()
    fake_user_center.tenants[str(uid)] = str(tenant)
    return uid


@pytest.fixture
async def app(ops_key: str) -> AsyncIterator[FastAPI]:
    application = create_app()
    await application.state.runtime_config.config.register()
    yield application
    names = ["tenant.default_agent", "setup.general_agent", "setup.skills", "setup.mcp_services"]
    async with get_sessionmaker()() as s:
        ids = sa.select(config_table.c.config_uuid).where(config_table.c.key.in_(names))
        await s.execute(sa.delete(revision_table).where(revision_table.c.config_uuid.in_(ids)))
        await s.execute(sa.delete(config_table).where(config_table.c.key.in_(names)))
        await s.commit()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def models(fake_model_platform: FakeModelPlatform) -> FakeModelPlatform:
    fake_model_platform.catalog = [
        {
            "name": "deepseek-chat",
            "display_name": "DeepSeek",
            "visibility": "private",
            "protocol": "openai",
        },
        {
            "name": QWEN,
            "display_name": "Qwen4 35B-A3B",
            "visibility": "public",
            "protocol": "openai",
        },
    ]
    return fake_model_platform


_NO_SKILLS_MCP = {"skills": False, "mcp_services": False}


def _open(admin: UUID, setup: dict[str, bool] | None = None) -> dict[str, Any]:
    return {"params": {}, "setup": setup or {}, "basics": {"admin_uuid": str(admin)}}


def _by_item(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["item"]: s for s in body["setup"]}


async def _general(tenant: UUID) -> Agent | None:
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            return await s.scalar(sa.select(Agent).where(Agent.slug == "general"))


async def _default_agent(app: FastAPI, tenant: UUID) -> str:
    with TenantScope.enter(tenant):
        return await app.state.runtime_config.default_agent()  # type: ignore[no-any-return]


@pytest.mark.usefixtures("models")
async def test_opening_builds_the_general_agent_and_service_models(
    app: FastAPI, client: httpx.AsyncClient, fake_user_center: FakeUC, tenant: UUID, admin: UUID
) -> None:
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
    assert r.status_code == 200, r.text
    got = _by_item(r.json())
    assert (got["general_agent"]["status"], got["general_agent"]["note"]) == ("DONE", QWEN)
    assert got["service_models"]["status"] == "DONE"
    models = got["service_models"]
    assert models["note"].startswith(QWEN)
    english = models["translations"]["en-US"]["note"]
    assert english.startswith(QWEN) and not CJK.search(english.removeprefix(QWEN))

    agent = await _general(tenant)
    assert agent is not None
    assert (agent.status, agent.created_by_uuid, agent.name) == ("enabled", admin, "通用助手")
    acl = fake_user_center.acl[(AGENT_DATA, str(agent.agent_uuid))]
    assert {(a["subject_type"], a["subject_id"], a["level"]) for a in acl} == {
        ("USER", str(admin), "OWNER"),
        ("DEPT", fake_user_center.root_dept, "READ"),
    }
    assert await _default_agent(app, tenant) == str(agent.agent_uuid)
    assert {"x-uid": str(admin), "x-auth-uid": str(admin), "x-tenant-id": str(tenant)} in (
        fake_user_center.seen
    )
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            rows = list(await s.scalars(sa.select(ServiceModel)))
    assert {(r.purpose, r.client_type, r.model) for r in rows} == {
        ("title", "Service", QWEN),
        ("memory_backfill", "Service", QWEN),
        ("capability_select", "Service", QWEN),
        ("approval_judge", "Service", QWEN),
        ("completion_check", "Service", QWEN),
    }

    assert got["skills"]["status"] == got["mcp_services"]["status"] == "SKIPPED"
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
    again = _by_item(r.json())
    assert again["general_agent"]["status"] == again["service_models"]["status"] == "ALREADY"
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            assert await s.scalar(sa.select(sa.func.count()).select_from(Agent)) == 1


@pytest.mark.usefixtures("models")
async def test_switches_off_and_an_existing_default_are_respected(
    app: FastAPI, client: httpx.AsyncClient, tenant: UUID, admin: UUID
) -> None:
    r = await ops_call(
        client,
        "PUT",
        f"/ops/v1/tenants/{tenant}",
        _open(admin, {**_NO_SKILLS_MCP, "general_agent": False, "service_models": False}),
    )
    assert r.status_code == 200 and r.json()["setup"] == []
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            service = AgentService(s)
            spec = AgentSpecIn(model=ModelSpecIn(model=QWEN))
            mine = AgentCreate(slug="mine", name="我的", spec=spec)
            other = (await service.create(mine, user_id=admin)).id
            await service.set_status(other, "enabled")
            await s.commit()
        await app.state.runtime_config.set_default_agent(str(other), by="t")
    r = await ops_call(
        client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin, {"service_models": False})
    )
    skipped = _by_item(r.json())["general_agent"]
    assert (skipped["status"], skipped["note"]) == ("SKIPPED", "已有首页默认智能体")
    assert await _general(tenant) is None


async def test_without_a_public_chat_model_both_items_are_skipped(
    client: httpx.AsyncClient, fake_model_platform: FakeModelPlatform, tenant: UUID, admin: UUID
) -> None:
    fake_model_platform.catalog = [
        {
            "name": "deepseek-chat",
            "display_name": "DeepSeek",
            "visibility": "private",
            "protocol": "openai",
        },
        {
            "name": "embed",
            "display_name": "向量",
            "visibility": "public",
            "interfaces": ["embedding"],
        },
    ]
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin, _NO_SKILLS_MCP))
    assert r.status_code == 200, r.text
    assert {(s["item"], s["status"], s["note"]) for s in r.json()["setup"]} == {
        ("general_agent", "SKIPPED", "没有可用的公有对话模型"),
        ("service_models", "SKIPPED", "没有可用的公有对话模型"),
    }
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            assert await s.scalar(sa.select(sa.func.count()).select_from(Agent)) == 0


@pytest.mark.usefixtures("models")
async def test_ops_edit_the_general_agent_template(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID
) -> None:
    got = (await ops_call(client, "GET", TEMPLATE)).json()
    assert got["customized"] is False and got["template"] == got["builtin"]
    assert got["template"]["model_preference"] == [QWEN]
    bad = {**got["template"], "tool_names": ["bash", "teleport"]}
    r = await ops_call(client, "PUT", TEMPLATE, {"template": bad})
    assert r.status_code == 422 and "teleport" in r.text
    mine = {**got["template"], "name": "小星", "tool_names": ["write_todos", "filesystem"]}
    r = await ops_call(client, "PUT", TEMPLATE, {"template": mine})
    assert r.status_code == 200, r.text
    assert r.json()["customized"] is True and r.json()["template"]["name"] == "小星"
    await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
    agent = await _general(tenant)
    assert agent is not None and agent.name == "小星"
    r = await ops_call(client, "PUT", TEMPLATE, {"template": None})
    assert r.json()["customized"] is False and r.json()["template"]["name"] == "通用助手"
    assert (await client.get(TEMPLATE)).status_code == 401


@pytest.mark.usefixtures("models")
async def test_one_click_in_tenant_settings_uses_the_same_seeder(
    app: FastAPI, client: httpx.AsyncClient, fake_user_center: FakeUC
) -> None:
    path = "/v1/tenant-settings/general-agent"
    member = fake_user_center.add("member", [])
    r = await client.post(path, json={"model": QWEN}, headers={"X-Uid": member})
    assert r.status_code == 403
    r = await client.post(path, json={"model": QWEN}, headers=AS_USER)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["created"], body["shared_to_all"], body["made_default"]) == (True, True, True)
    assert body["model_ready"] is True
    tenant = UUID(TEST_TENANT)
    agent = await _general(tenant)
    assert agent is not None and agent.created_by_uuid == UUID(TEST_USER)
    assert await _default_agent(app, tenant) == body["agent_id"]
    again = (await client.post(path, json={"model": QWEN}, headers=AS_USER)).json()
    assert again["agent_id"] == body["agent_id"] and again["created"] is False


@pytest.mark.usefixtures("models")
async def test_template_skills_and_mcp_tools_are_checked_on_save(client: httpx.AsyncClient) -> None:
    base = (await ops_call(client, "GET", TEMPLATE)).json()["template"]
    assert (base["skills"], base["mcp_tools"], base["browser"]) == ([], [], False)
    for bad, words in [
        ({"mcp_tools": ["serpapi/google_search"]}, "mcp:服务名:工具名"),
        ({"skills": ["Song Download"]}, "技能标识"),
        ({"browser": True}, "浏览器"),
    ]:
        r = await ops_call(client, "PUT", TEMPLATE, {"template": {**base, **bad}})
        assert r.status_code == 422 and words in r.text, r.text


@pytest.mark.usefixtures("models")
async def test_only_what_the_tenant_has_goes_into_the_general_agent(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID
) -> None:
    from atlas_agent.repositories.agent import AgentRepository
    from atlas_agent.skills import FakeSkillDirectory, override_skill_directory

    base = (await ops_call(client, "GET", TEMPLATE)).json()["template"]
    mine = {
        **base,
        "skills": ["ui-ux-pro-max", "song-download"],
        "mcp_tools": ["mcp:serpapi:google_search"],
    }
    assert (await ops_call(client, "PUT", TEMPLATE, {"template": mine})).status_code == 200
    fake = FakeSkillDirectory()
    fake.add("ui-ux-pro-max", 1)
    fake.add("ui-ux-pro-max", 2)
    override_skill_directory(fake)
    try:
        r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
    finally:
        override_skill_directory(None)
    assert _by_item(r.json())["general_agent"]["note"] == (
        f"{QWEN}；没带上：技能 song-download（企业里没有）、"
        "MCP 工具 mcp:serpapi:google_search（企业里没有这个公开工具）"
    )
    agent = await _general(tenant)
    assert agent is not None
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            found = await AgentRepository(s).get(agent.agent_uuid)
    assert found is not None
    spec = found[1].spec
    assert spec["skills"] == [{"slug": "ui-ux-pro-max", "version": 2}]
    assert not any(t.startswith("mcp:") for t in spec["tool_names"])


async def test_fit_keeps_public_mcp_tools_and_drops_an_unavailable_browser(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.ops import setup as setup_module
    from atlas_agent.ops.setup import GeneralAgentTemplate

    class _Catalog:
        def public_access(self) -> dict[str, frozenset[str]]:
            return {"serpapi": frozenset({"google_search"})}

    async def fake_catalog(_settings: Any, _redis: Any) -> _Catalog:
        return _Catalog()

    monkeypatch.setattr(setup_module, "make_mcp_catalog", fake_catalog)
    seeder = app.state.general_agent_seeder
    monkeypatch.setattr(
        seeder, "_settings", seeder.settings.model_copy(update={"mcp_gateway_url": "http://gw"})
    )
    wanted = GeneralAgentTemplate(
        mcp_tools=["mcp:serpapi:google_search", "mcp:github:search"], browser=True
    )
    with TenantScope.enter(uuid4()):
        fitted, dropped = await seeder.fit(wanted)
    assert (fitted.mcp_tools, fitted.browser) == (["mcp:serpapi:google_search"], False)
    assert dropped[0] == "MCP 工具 mcp:github:search（企业里没有这个公开工具）"
    assert dropped[1].startswith("浏览器（")


SKILLS = "/ops/v1/tenant-setup/skills"
MCP = "/ops/v1/tenant-setup/mcp-services"


def _search_service(**over: Any) -> dict[str, Any]:
    return {
        "kind": "rest",
        "name": "serpapi",
        "display_name": "SerpApi 搜索",
        "pass_identity": False,
        "connection": {"base_url": "https://serpapi.com", "spec_url": ""},
        "credential": {"type": "apikey", "where": "query", "key": "api_key", "secret": "sk-1234"},
        "tools": [
            {
                "name": "google_search",
                "description": "搜网页",
                "mapping": {"method": "GET", "path": "/search.json", "params": []},
            }
        ],
        **over,
    }


async def test_ops_configure_skills_and_mcp_services(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    assert (await ops_call(client, "GET", SKILLS)).json() == {"skills": []}
    assert (await ops_call(client, "GET", MCP)).json() == {"services": []}
    r = await ops_call(client, "PUT", SKILLS, {"skills": ["Browser"]})
    assert r.status_code == 422 and "slug" in r.text
    r = await ops_call(client, "PUT", SKILLS, {"skills": ["browser", "song-download@1"]})
    assert r.json() == {"skills": ["browser", "song-download@1"]}
    r = await ops_call(client, "PUT", MCP, {"services": [_search_service()]})
    assert r.status_code == 200, r.text
    got = r.json()["services"][0]
    assert got["credential"].get("secret") is None and got["secret_tail"] == "••••1234"
    assert got["credential"].get("sealed") is None
    (stored,) = await app.state.setup_store.mcp_services()
    cred = stored.credential
    assert cred.secret is None and cred.tail == "1234" and cred.sealed
    assert (await atlas_kms.get_kms().decrypt(cred.sealed)).get_secret_value() == "sk-1234"
    param = "/ops/v1/configs/setup.mcp_services"
    shown = (await ops_call(client, "GET", param)).json()
    assert (shown["value"], shown["effective"], shown["overridden"]) == (None, None, True)
    revisions = (await ops_call(client, "GET", f"{param}/revisions")).json()
    assert [(r["value"], r["overridden"]) for r in revisions] == [(None, True), (None, False)]
    assert got["visibility"] == "public"
    edited = {**got, "description": "改过"}
    edited.pop("secret_tail")
    r = await ops_call(client, "PUT", MCP, {"services": [edited]})
    assert r.json()["services"][0]["secret_tail"] == "••••1234"
    r = await ops_call(client, "PUT", MCP, {"services": [_search_service(kind="soap")]})
    assert r.status_code == 422
    r = await ops_call(client, "PUT", MCP, {"services": [_search_service(), _search_service()]})
    assert r.status_code == 422 and "重复" in r.text
    assert (await client.get(MCP)).status_code == 401


@pytest.mark.usefixtures("models")
async def test_opening_installs_skills_registers_mcp_and_the_general_agent_uses_them(
    app: FastAPI,
    client: httpx.AsyncClient,
    tenant: UUID,
    admin: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas_agent.ops import setup as setup_module
    from atlas_agent.repositories.agent import AgentRepository
    from atlas_agent.settings import get_settings
    from atlas_agent.skills import FakeSkillDirectory, override_skill_directory

    monkeypatch.setattr(get_settings(), "skill_base_url", "http://skill", raising=False)
    monkeypatch.setattr(get_settings(), "mcp_gateway_url", "http://mcpgw", raising=False)
    fake = FakeSkillDirectory()
    installs: list[tuple[str, list[str]]] = []

    async def fake_install(_settings: Any, refs: list[str]) -> dict[str, Any]:
        installs.append((str(TenantScope.require()), refs))
        fake.add("ui-ux-pro-max", 1)
        return {
            "installed": [{"slug": "ui-ux-pro-max", "version": 1, "copied": True}],
            "skipped": [
                {
                    "ref": "nope",
                    "reason": "技能市场里没有已发布的 nope",
                    "translations": {"en-US": {"reason": "nope isn't published"}},
                }
            ],
        }

    provisioned: list[tuple[dict[str, Any], str]] = []

    async def fake_provision(_settings: Any, spec: dict[str, Any], owner: Any) -> bool:
        provisioned.append((spec, str(owner)))
        return True

    monkeypatch.setattr(setup_module, "install_skills", fake_install)
    monkeypatch.setattr(setup_module, "provision_service", fake_provision)
    override_skill_directory(fake)
    try:
        assert (
            await ops_call(client, "PUT", SKILLS, {"skills": ["ui-ux-pro-max", "nope"]})
        ).status_code == 200
        r = await ops_call(client, "PUT", MCP, {"services": [_search_service()]})
        assert r.status_code == 200
        base = (await ops_call(client, "GET", TEMPLATE)).json()["template"]
        mine = {**base, "skills": ["ui-ux-pro-max"]}
        assert (await ops_call(client, "PUT", TEMPLATE, {"template": mine})).status_code == 200

        r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
        assert r.status_code == 200, r.text
        got = _by_item(r.json())
        assert [s["item"] for s in r.json()["setup"]][:3] == [
            "skills",
            "mcp_services",
            "general_agent",
        ]
        assert got["skills"] == {
            "item": "skills",
            "status": "DONE",
            "note": "ui-ux-pro-max v1；没装上：nope（技能市场里没有已发布的 nope）",
            "translations": {
                "en-US": {"note": "ui-ux-pro-max v1. Not installed: nope (nope isn't published)"}
            },
        }
        assert got["mcp_services"]["note"] == "登记了 serpapi"
        assert installs == [(str(tenant), ["ui-ux-pro-max", "nope"])]
        spec, owner = provisioned[0]
        assert (spec["name"], spec["credential"]["secret"], owner) == (
            "serpapi",
            "sk-1234",
            str(admin),
        )
        agent = await _general(tenant)
        assert agent is not None
        with TenantScope.enter(tenant):
            async with get_sessionmaker()() as s:
                found = await AgentRepository(s).get(agent.agent_uuid)
        assert found is not None and found[1].spec["skills"] == [
            {"slug": "ui-ux-pro-max", "version": 1}
        ]
        r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin), locale="en-US")
        assert _by_item(r.json())["skills"] == {**got["skills"], "status": "ALREADY"}
        assert len(installs) == 1 and len(provisioned) == 1
    finally:
        override_skill_directory(None)


@pytest.mark.usefixtures("models")
async def test_a_tenant_without_the_mcp_app_skips_mcp_and_still_gets_the_general_agent(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.ops import setup as setup_module
    from atlas_agent.providers.mcp import GatewayRejected
    from atlas_agent.settings import get_settings

    monkeypatch.setattr(get_settings(), "mcp_gateway_url", "http://mcpgw", raising=False)

    async def rejected(*_args: Any, **_kw: Any) -> Any:
        raise GatewayRejected("这个企业没有开通 MCP 网关")

    monkeypatch.setattr(setup_module, "provision_service", rejected)
    monkeypatch.setattr(setup_module, "make_mcp_catalog", rejected)
    r = await ops_call(client, "PUT", MCP, {"services": [_search_service()]})
    assert r.status_code == 200
    base = (await ops_call(client, "GET", TEMPLATE)).json()["template"]
    mine = {**base, "mcp_tools": ["mcp:serpapi:google_search"]}
    assert (await ops_call(client, "PUT", TEMPLATE, {"template": mine})).status_code == 200

    opening = _open(admin, {"skills": False})
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", opening)
    assert r.status_code == 200, r.text
    got = _by_item(r.json())
    assert (got["mcp_services"]["status"], got["mcp_services"]["note"]) == (
        "SKIPPED",
        "都没登记上：serpapi（这个企业没有开通 MCP 网关）",
    )
    assert got["general_agent"]["status"] == "DONE"
    assert got["general_agent"]["note"] == (
        f"{QWEN}；没带上：MCP 工具 mcp:serpapi:google_search（这个企业没有开通 MCP 网关）"
    )


async def test_a_tenant_without_the_model_platform_app_can_still_be_opened(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.providers.llm.model_platform import ModelPlatformClient

    said = "这个企业没有开通「模型平台」"
    answers = [(503, "数据库连不上"), (403, said), (403, said)]

    def platform(request: httpx.Request) -> httpx.Response:
        status, message = answers.pop(0)
        return httpx.Response(status, json={"code": "X", "message": message})

    monkeypatch.setattr(ModelPlatformClient, "transport", httpx.MockTransport(platform))
    path, opening = f"/ops/v1/tenants/{tenant}", _open(admin, _NO_SKILLS_MCP)
    assert (await ops_call(client, "PUT", path, opening)).status_code == 503
    r = await ops_call(client, "PUT", path, opening)
    assert r.status_code == 200, r.text
    got = _by_item(r.json())
    for item in ("general_agent", "service_models"):
        assert (got[item]["status"], got[item]["note"]) == ("SKIPPED", said)
    assert answers == [] and await _general(tenant) is None


@pytest.mark.usefixtures("models")
async def test_general_agent_waits_until_the_admin_can_use_atlas(
    client: httpx.AsyncClient, fake_user_center: FakeUC, tenant: UUID
) -> None:
    admin = UUID(fake_user_center.add("first-admin", [], can_access=False, tenant=str(tenant)))
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin, _NO_SKILLS_MCP))
    assert r.status_code == 200, r.text
    general = _by_item(r.json())["general_agent"]
    assert (general["status"], general["note"]) == (
        "SKIPPED",
        "首个管理员还不能使用 Atlas（企业还没配应用的使用范围）",
    )
    assert await _general(tenant) is None


async def test_a_tenant_without_the_agent_platform_app_can_still_be_opened(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.auth.uc import UCClient, UCError

    said = "这个企业没有开通「Agent 平台」"
    faults = [UCError("UC_UNAVAILABLE", "连不上", 503), UCError("APP_NOT_ENABLED", said, 403)]

    async def authz(self: UCClient, user_id: UUID) -> Any:
        raise faults.pop(0)

    monkeypatch.setattr(UCClient, "authz", authz)
    path = f"/ops/v1/tenants/{tenant}"
    opening = _open(admin, {**_NO_SKILLS_MCP, "service_models": False})
    assert (await ops_call(client, "PUT", path, opening)).status_code == 503
    r = await ops_call(client, "PUT", path, opening)
    assert r.status_code == 200, r.text
    got = _by_item(r.json())["general_agent"]
    assert (got["status"], got["note"]) == ("SKIPPED", said)
    assert await _general(tenant) is None
