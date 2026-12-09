"""新租户初始化在 Atlas（c4-model/agent/code-tenant-setup.html；dynamic-tenant-setup-atlas）。

    通用助手        开通时以首个管理员的名义建好、启用、共享全公司、设为首页默认；做过回「做过」
    已有默认        企业已有首页默认智能体：跳过，不建
    没有公有模型    两项都跳过（不卡住开通）
    系统功能模型    三种用途里没配的都配成选中的模型
    配置            运营改通用助手的配置：校验工具；改了之后建的用新配置；可以恢复内置
    一键创建        租户设置里的一键创建走同一个建法

★ 每个用例用一个新的租户 uuid（一键创建用测试租户）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from atlas_agent.auth.catalog import AGENT_DATA
from atlas_agent.db.models import Agent, ServiceModel
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.main import create_app
from atlas_agent.schemas.agent import AgentCreate, AgentSpecIn, ModelSpecIn
from atlas_agent.services.agent import AgentService
from atlas_appconfig.db import config_table, revision_table
from atlas_tenancy import TenantScope
from fastapi import FastAPI
from httpx import ASGITransport

from tests.fake_model_platform import FakeModelPlatform
from tests.fake_uc import AS_USER, TEST_TENANT, TEST_USER, FakeUC
from tests.ops_env import ops_call

pytestmark = pytest.mark.usefixtures("clean_db")

QWEN = "qwen4-35b-a3b"
TEMPLATE = "/ops/v1/tenant-setup/general-agent"


@pytest.fixture
def tenant() -> UUID:
    return uuid4()


@pytest.fixture
async def app(ops_key: str) -> AsyncIterator[FastAPI]:
    application = create_app()
    await application.state.runtime_config.config.register()
    yield application
    # 测试租户的默认智能体、通用助手的配置不能留给后面的用例（系统值下一个用例登记时重建）
    names = ["tenant.default_agent", "setup.general_agent"]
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
        {"name": QWEN, "display_name": "Qwen4 35B-A3B", "visibility": "public", "kind": "chat"},
    ]
    return fake_model_platform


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
    app: FastAPI, client: httpx.AsyncClient, fake_user_center: FakeUC, tenant: UUID
) -> None:
    admin = uuid4()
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

    # 重做（运营中心没收到应答再来一次）：两项都回「做过」，不建第二个
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(admin))
    assert {s["status"] for s in r.json()["setup"]} == {"ALREADY"}
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as s:
            assert await s.scalar(sa.select(sa.func.count()).select_from(Agent)) == 1


@pytest.mark.usefixtures("models")
async def test_switches_off_and_an_existing_default_are_respected(
    app: FastAPI, client: httpx.AsyncClient, tenant: UUID
) -> None:
    admin = uuid4()
    # 关掉的项不做、结果里也没有
    r = await ops_call(
        client,
        "PUT",
        f"/ops/v1/tenants/{tenant}",
        _open(admin, {"general_agent": False, "service_models": False}),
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
    client: httpx.AsyncClient, fake_model_platform: FakeModelPlatform, tenant: UUID
) -> None:
    fake_model_platform.catalog = [
        {"name": "deepseek-chat", "display_name": "DeepSeek", "visibility": "private"},
        {"name": "embed", "display_name": "向量", "visibility": "public", "kind": "embedding"},
    ]
    r = await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(uuid4()))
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
async def test_ops_edit_the_general_agent_template(client: httpx.AsyncClient, tenant: UUID) -> None:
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
    await ops_call(client, "PUT", f"/ops/v1/tenants/{tenant}", _open(uuid4()))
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
