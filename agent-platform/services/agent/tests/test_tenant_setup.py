"""新租户初始化在 Atlas（c4-model/agent/code-tenant-setup.html；dynamic-tenant-setup-atlas）。

    通用助手        开通时以首个管理员的名义建好、启用、共享全公司、设为首页默认；做过回「做过」
    已有默认        企业已有首页默认智能体：跳过，不建
    没有公有模型    两项都跳过（不卡住开通）
    系统功能模型    三种用途里没配的都配成选中的模型
    配置            运营改通用助手的配置：校验工具；改了之后建的用新配置；可以恢复内置
    带得上的才带    配置里的技能、MCP 工具、浏览器只带企业用得上的，带不上的写进结果
    技能、MCP 服务  按 Atlas 的配置从技能市场装、在 MCP 网关替企业登记，通用助手带上；配置接口
                    校验写法、密钥只回末 4 位
    一键创建        租户设置里的一键创建走同一个建法

★ 每个用例用一个新的租户 uuid（一键创建用测试租户）。
"""

from __future__ import annotations

import json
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


@pytest.fixture
def tenant() -> UUID:
    return uuid4()


@pytest.fixture
def admin(fake_user_center: FakeUC, tenant: UUID) -> UUID:
    """企业的首个管理员：在这个租户里（用户中心替身只在请求上写的租户里找人），能用 Atlas。"""
    uid = uuid4()
    fake_user_center.tenants[str(uid)] = str(tenant)
    return uid


@pytest.fixture
async def app(ops_key: str) -> AsyncIterator[FastAPI]:
    application = create_app()
    await application.state.runtime_config.config.register()
    yield application
    # 测试租户的默认智能体、新租户初始化的配置不能留给后面的用例（系统值下一个用例登记时重建）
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
    """本企业的模型：Qwen 全员可选，deepseek 要授权。"""
    fake_model_platform.catalog = [
        {"name": "deepseek-chat", "display_name": "DeepSeek", "visibility": "private"},
        {"name": QWEN, "display_name": "Qwen4 35B-A3B", "visibility": "public"},
    ]
    return fake_model_platform


#: 不看技能、MCP 服务这两项的用例关掉它们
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
    assert got["general_agent"] == {"item": "general_agent", "status": "DONE", "note": QWEN}
    assert got["service_models"]["status"] == "DONE"
    assert got["service_models"]["note"].startswith(QWEN)

    agent = await _general(tenant)
    assert agent is not None
    assert (agent.status, agent.created_by_uuid, agent.name) == ("enabled", admin, "通用助手")
    # 共享给根部门含下级「可使用」；所有者是首个管理员
    acl = fake_user_center.acl[(AGENT_DATA, str(agent.agent_uuid))]
    assert {(a["subject_type"], a["subject_id"], a["level"]) for a in acl} == {
        ("USER", str(admin), "OWNER"),
        ("DEPT", fake_user_center.root_dept, "READ"),
    }
    assert await _default_agent(app, tenant) == str(agent.agent_uuid)
    # 以首个管理员的名义调用户中心
    assert {"x-uid": str(admin), "x-auth-uid": str(admin), "x-tenant-id": str(tenant)} in (
        fake_user_center.seen
    )
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            rows = list(await s.scalars(sa.select(ServiceModel)))
    assert {(r.purpose, r.client_type, r.model) for r in rows} == {
        ("title", "Service", QWEN),
        ("memory_backfill", "Service", QWEN),
        ("approval_judge", "Service", QWEN),
    }

    # 没配技能、MCP 服务：这两项跳过（不记，以后配了补做还能再做）
    assert got["skills"]["status"] == got["mcp_services"]["status"] == "SKIPPED"
    # 重做（运营中心没收到应答再来一次）：做过的回「做过」，不建第二个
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
    # 关掉的项不做、结果里也没有
    r = await ops_call(
        client,
        "PUT",
        f"/ops/v1/tenants/{tenant}",
        _open(admin, {**_NO_SKILLS_MCP, "general_agent": False, "service_models": False}),
    )
    assert r.status_code == 200 and r.json()["setup"] == []
    # 企业自己设了别的默认智能体：补做时跳过，不建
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
    assert _by_item(r.json())["general_agent"] == {
        "item": "general_agent",
        "status": "SKIPPED",
        "note": "已有首页默认智能体",
    }
    assert await _general(tenant) is None


async def test_without_a_public_chat_model_both_items_are_skipped(
    client: httpx.AsyncClient, fake_model_platform: FakeModelPlatform, tenant: UUID, admin: UUID
) -> None:
    fake_model_platform.catalog = [
        {"name": "deepseek-chat", "display_name": "DeepSeek", "visibility": "private"},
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
    # 跳过的不记：以后有了模型补做还能再试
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
    # 不认识的工具：拒绝
    bad = {**got["template"], "tool_names": ["bash", "teleport"]}
    r = await ops_call(client, "PUT", TEMPLATE, {"template": bad})
    assert r.status_code == 422 and "teleport" in r.text
    # 改名字、不要 Shell：之后建的用新配置
    mine = {**got["template"], "name": "小星", "tool_names": ["write_todos", "filesystem"]}
    r = await ops_call(client, "PUT", TEMPLATE, {"template": mine})
    assert r.status_code == 200, r.text
    assert r.json()["customized"] is True and r.json()["template"]["name"] == "小星"
    await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
    agent = await _general(tenant)
    assert agent is not None and agent.name == "小星"
    # 恢复内置
    r = await ops_call(client, "PUT", TEMPLATE, {"template": None})
    assert r.json()["customized"] is False and r.json()["template"]["name"] == "通用助手"
    # 运营接口要签名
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
    # 再点一次：找到已建的，不建第二个
    again = (await client.post(path, json={"model": QWEN}, headers=AS_USER)).json()
    assert again["agent_id"] == body["agent_id"] and again["created"] is False


@pytest.mark.usefixtures("models")
async def test_template_skills_and_mcp_tools_are_checked_on_save(client: httpx.AsyncClient) -> None:
    base = (await ops_call(client, "GET", TEMPLATE)).json()["template"]
    # 内置那份不带技能、MCP 工具：带哪些由运营配，不写在代码里
    assert (base["skills"], base["mcp_tools"], base["browser"]) == ([], [], False)
    for bad, words in [
        ({"mcp_tools": ["serpapi/google_search"]}, "mcp:服务名:工具名"),
        ({"skills": ["Song Download"]}, "技能标识"),
        # 测试部署没开浏览器：存不进去，不等到开通时才发现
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
    # 企业里只装了 ui-ux-pro-max（技能市场开通时默认安装的）；测试部署没接 MCP 网关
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
    # 技能钉成企业里装的最新版本
    assert spec["skills"] == [{"slug": "ui-ux-pro-max", "version": 2}]
    assert not any(t.startswith("mcp:") for t in spec["tool_names"])


async def test_fit_keeps_public_mcp_tools_and_drops_an_unavailable_browser(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.ops import setup as setup_module
    from atlas_agent.ops.setup import GeneralAgentTemplate

    class _Catalog:
        def public_access(self) -> dict[str, frozenset[str]]:
            # 平台服务 serpapi：所有企业都有、公开
            return {"serpapi": frozenset({"google_search"})}

    async def fake_catalog(_settings: Any, _redis: Any) -> _Catalog:
        return _Catalog()

    monkeypatch.setattr(setup_module, "make_mcp_catalog", fake_catalog)
    seeder = app.state.general_agent_seeder
    monkeypatch.setattr(
        seeder, "_settings", seeder.settings.model_copy(update={"mcp_gateway_url": "http://gw"})
    )
    # 存的时候部署开着浏览器、后来关了：建的时候不开，写进结果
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
    """deploy/server/mcp-serpapi.yaml 那样的登记文件。"""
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


async def test_ops_configure_skills_and_mcp_services(client: httpx.AsyncClient) -> None:
    # 没配过：都是空的（新企业有什么只在配置里定，代码里不写死）
    assert (await ops_call(client, "GET", SKILLS)).json() == {"skills": []}
    assert (await ops_call(client, "GET", MCP)).json() == {"services": []}
    # 技能：slug 或 slug@版本
    r = await ops_call(client, "PUT", SKILLS, {"skills": ["Browser"]})
    assert r.status_code == 422 and "slug" in r.text
    r = await ops_call(client, "PUT", SKILLS, {"skills": ["browser", "song-download@1"]})
    assert r.json() == {"skills": ["browser", "song-download@1"]}
    # MCP 服务：密钥只回末 4 位；没改密钥（留空）沿用原来的
    r = await ops_call(client, "PUT", MCP, {"services": [_search_service()]})
    assert r.status_code == 200, r.text
    got = r.json()["services"][0]
    assert got["credential"].get("secret") is None and got["secret_tail"] == "••••1234"
    assert got["credential"].get("sealed") is None
    # 系统参数里存的是 KMS 密文，没有明文（管理界面看得到系统参数的值）
    stored = (await ops_call(client, "GET", "/ops/v1/configs/setup.mcp_services")).json()
    cred = json.loads(stored["value"])[0]["credential"]
    assert "secret" not in cred and cred["tail"] == "1234"
    assert (await atlas_kms.get_kms().decrypt(cred["sealed"])).get_secret_value() == "sk-1234"
    assert got["visibility"] == "public"
    edited = {**got, "description": "改过"}
    edited.pop("secret_tail")
    r = await ops_call(client, "PUT", MCP, {"services": [edited]})
    assert r.json()["services"][0]["secret_tail"] == "••••1234"
    # 写错的拒绝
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
    """新建租户 → Atlas 的创建租户接口 → 读配置 → 装技能、登记 MCP 服务 → 建通用助手带上它们。"""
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
        fake.add("ui-ux-pro-max", 1)  # 技能应用装进了这个企业
        return {
            "installed": [{"slug": "ui-ux-pro-max", "version": 1, "copied": True}],
            "skipped": [{"ref": "nope", "reason": "技能市场里没有已发布的 nope"}],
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
        # 顺序：技能、MCP 服务在通用助手之前
        assert [s["item"] for s in r.json()["setup"]][:3] == [
            "skills",
            "mcp_services",
            "general_agent",
        ]
        assert got["skills"] == {
            "item": "skills",
            "status": "DONE",
            "note": "ui-ux-pro-max v1；没装上：nope（技能市场里没有已发布的 nope）",
        }
        assert got["mcp_services"]["note"] == "登记了 serpapi"
        assert installs == [(str(tenant), ["ui-ux-pro-max", "nope"])]
        # 登记文件原样（含密钥）交给 MCP 网关，首个管理员是所有者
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
        # 重做：做过的不再做
        r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
        assert _by_item(r.json())["skills"]["status"] == "ALREADY"
        assert len(installs) == 1 and len(provisioned) == 1
    finally:
        override_skill_directory(None)


@pytest.mark.usefixtures("models")
async def test_a_tenant_without_the_mcp_app_skips_mcp_and_still_gets_the_general_agent(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """企业没开通 MCP 网关：网关明确拒绝（403）→ MCP 服务这一项跳过、通用助手不带 MCP 工具，
    开通照常做完，不一直重试。"""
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
    assert got["mcp_services"] == {
        "item": "mcp_services",
        "status": "SKIPPED",
        "note": "都没登记上：serpapi（这个企业没有开通 MCP 网关）",
    }
    assert got["general_agent"]["status"] == "DONE"
    assert got["general_agent"]["note"] == (
        f"{QWEN}；没带上：MCP 工具 mcp:serpapi:google_search（这个企业没有开通 MCP 网关）"
    )


async def test_a_tenant_without_the_model_platform_app_can_still_be_opened(
    client: httpx.AsyncClient, tenant: UUID, admin: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """企业没开通模型平台：平台回 403 → 要模型的两项跳过，开通照常做完；连不上（5xx）才是失败、
    等运营中心重试。"""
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
    """运营中心开通的企业，应用默认无人可用（等企业自己配使用范围）：首个管理员还用不了 Atlas 时
    通用助手跳过（不记，以后补做、企业引导里一键创建），开通照常做完。"""
    admin = UUID(fake_user_center.add("first-admin", [], can_access=False, tenant=str(tenant)))
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin, _NO_SKILLS_MCP))
    assert r.status_code == 200, r.text
    assert _by_item(r.json())["general_agent"] == {
        "item": "general_agent",
        "status": "SKIPPED",
        "note": "首个管理员还不能使用 Atlas（企业还没配应用的使用范围）",
    }
    assert await _general(tenant) is None
