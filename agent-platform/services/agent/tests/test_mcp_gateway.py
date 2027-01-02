from __future__ import annotations

import asyncio
import dataclasses
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.auth.backfill import bind_mcp_keys
from atlas_agent.db.models import Agent
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.assembly import CapabilityAssembly
from atlas_agent.executor.segment_data import Segment
from atlas_agent.providers.mcp import McpToolset
from atlas_agent.providers.mcp.cli import cli_mcp_servers
from atlas_agent.providers.mcp.gateway import (
    GatewayUnavailable,
    McpGatewayClient,
    agent_access,
    gateway_catalog,
    reset_gateway_cache,
)
from atlas_agent.settings import get_settings
from atlas_engine.contracts import Outcome, ToolEffect
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, ModelSpec, SkillRefSpec

from tests.fake_uc import TEST_TENANT
from tests.gateway_env import (
    ADMIN,
    AGENT,
    ALICE,
    GATEWAY,
    MCP_TOKEN,
    ROBOT,
    FakeMcp,
    FakeMcpService,
    agent_key,
    as_user,
    assemble,
    call,
    change_key,
    ctx,
    employee,
    grant,
    key_of,
    register,
    register_platform,
    text_of,
    ungrant,
)

pytestmark = pytest.mark.usefixtures("gateway_environment")


@pytest.fixture
async def env(gateway: Any, upstream: FakeMcp) -> Any:
    weather = FakeMcpService()
    weather.tool(
        "get_weather",
        "查询某个城市今天的天气。",
        lambda args, h: (
            f"{args['city']}：小雨（主体={h.get('x-auth-uid')} 使用者={h.get('x-uid')}）"
        ),
        properties={"city": {"type": "string"}},
        annotations={"readOnlyHint": True},
    )
    ticket = FakeMcpService()

    async def create(args: dict[str, Any], h: dict[str, str]) -> str:
        if args.get("title") == "slow":
            await asyncio.sleep(1.5)
        return f"T-001 {args['title']} 主体={h.get('x-auth-uid')}"

    ticket.tools["create_ticket"] = {
        "name": "create_ticket",
        "description": "在工单系统里建一张工单。",
        "inputSchema": {
            "type": "object",
            "properties": {"title": {"type": "string"}},
            "required": ["title"],
        },
    }
    ticket.handlers["create_ticket"] = create
    ticket.tool("delete_ticket", "删除一张工单。", lambda _a, _h: "deleted")
    upstream.services.update({"weather": weather, "ticket": ticket})
    app, perms, c = gateway
    await register(c, "weather", everyone=True, upstream=upstream)
    await register(c, "ticket", upstream=upstream)
    key = await agent_key(c)
    return app, perms, c, key


async def test_public_service_works_and_private_needs_grant(env: Any) -> None:
    _app, _perms, c, key = env
    tools, notices, _ = await assemble(["mcp:weather:get_weather", "mcp:ticket:create_ticket"])
    assert [t.name for t in tools] == ["weather__get_weather"]
    reasons = {d["server"]: d["reason"] for k, d in notices if k is EventType.MCP_TOOL_SKIPPED}
    assert reasons == {"ticket": "forbidden"}

    await grant(c, "ticket", key)
    tools, notices, _ = await assemble(["mcp:ticket:create_ticket"])
    assert [t.name for t in tools] == ["ticket__create_ticket"]
    assert notices == []


async def test_tool_level_grant_and_disabled_tool_are_skipped(env: Any) -> None:
    _app, _perms, c, key = env
    await grant(c, "ticket", key, ["create_ticket"])
    tools, notices, _ = await assemble(["mcp:ticket:create_ticket", "mcp:ticket:delete_ticket"])
    assert [t.name for t in tools] == ["ticket__create_ticket"]
    skipped = [d for k, d in notices if k is EventType.MCP_TOOL_SKIPPED]
    assert skipped[0]["tools"] == ["mcp:ticket:delete_ticket"]
    assert skipped[0]["reason"] == "forbidden"

    off = {"tools": ["get_weather"], "active": False}
    r = await c.post("/api/v1/services/weather/tools/status", json=off, headers=as_user(ADMIN))
    assert r.status_code == 200
    reset_gateway_cache()
    tools, notices, _ = await assemble(["mcp:weather:get_weather"])
    assert tools == []
    assert [d["reason"] for k, d in notices if k is EventType.MCP_TOOL_SKIPPED] == ["unavailable"]


async def test_a_disabled_service_is_skipped_and_the_rest_still_work(env: Any) -> None:
    _app, _perms, c, key = env
    await grant(c, "ticket", key)
    r = await c.post("/api/v1/services/weather/disable", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    reset_gateway_cache()
    names = ["mcp:weather:get_weather", "mcp:ticket:create_ticket", "mcp:gone:search"]
    tools, notices, _ = await assemble(names)
    assert [t.name for t in tools] == ["ticket__create_ticket"]
    skipped = {d["server"]: d for k, d in notices if k is EventType.MCP_TOOL_SKIPPED}
    assert {name: d["reason"] for name, d in skipped.items()} == {
        "weather": "unavailable",
        "gone": "unavailable",
    }
    assert skipped["weather"]["tools"] == ["mcp:weather:get_weather"]
    assert "weather 已停用" in skipped["weather"]["message"]


async def test_call_without_a_grant_names_nobody(env: Any, upstream: FakeMcp) -> None:
    tools, _, sessions = await assemble(["mcp:weather:get_weather"])
    try:
        for city in ("上海", "北京"):
            result = await call(tools, "weather__get_weather", city=city)
            assert "主体=None 使用者=None" in text_of(result)
    finally:
        await sessions.aclose()
    seen = upstream.services["weather"].calls()
    assert len(seen) == 2
    assert all(h["authorization"] == f"Bearer {MCP_TOKEN}" for h, _p in seen)


async def test_invalid_arguments_go_back_to_model_without_request(
    env: Any, upstream: FakeMcp
) -> None:
    _app, _perms, c, key = env
    await grant(c, "ticket", key)
    tools, _, sessions = await assemble(["mcp:ticket:create_ticket"])
    try:
        result = await call(tools, "ticket__create_ticket", titel="拼错了")
    finally:
        await sessions.aclose()
    assert result.is_error
    assert "少了参数：title；没有这些参数：titel" in text_of(result)
    assert upstream.services["ticket"].calls() == []


async def test_reset_key_is_refetched_and_retried_once(env: Any) -> None:
    _app, _perms, _c, _key = env
    tools, _, sessions = await assemble(["mcp:weather:get_weather"])
    try:
        assert "小雨" in text_of(await call(tools, "weather__get_weather", city="上海"))
        await change_key(AGENT, lambda keys, key: keys.reset(key, actor=ADMIN))
        result = await call(tools, "weather__get_weather", city="上海")
    finally:
        await sessions.aclose()
    assert not result.is_error, text_of(result)
    assert "小雨" in text_of(result)


async def test_blocked_key_is_reported_and_remembered(env: Any, upstream: FakeMcp) -> None:
    _app, _perms, _c, _key = env
    tools, _, sessions = await assemble(["mcp:weather:get_weather"])
    try:
        await call(tools, "weather__get_weather", city="上海")
        await change_key(AGENT, lambda keys, key: keys.block(key, actor=ADMIN))
        first = await call(tools, "weather__get_weather", city="上海")
        sent = len(upstream.services["weather"].seen)
        second = await call(tools, "weather__get_weather", city="北京")
    finally:
        await sessions.aclose()
    assert first.is_error
    assert "API Key 已失效或已停用" in text_of(first)
    assert "不要重试" in text_of(first)
    assert text_of(second) == text_of(first)
    assert len(upstream.services["weather"].seen) == sent


async def test_revoked_grant_mid_run_is_remembered_per_service(env: Any, upstream: FakeMcp) -> None:
    _app, _perms, c, key = env
    await grant(c, "ticket", key)
    tools, _, sessions = await assemble(["mcp:ticket:create_ticket"])
    try:
        await call(tools, "ticket__create_ticket", title="一")
        await ungrant(c, "ticket", key)
        denied = await call(tools, "ticket__create_ticket", title="二")
        sent = len(upstream.services["ticket"].seen)
        again = await call(tools, "ticket__create_ticket", title="三")
    finally:
        await sessions.aclose()
    assert "没有被授权使用 MCP 服务 ticket" in text_of(denied)
    assert text_of(again) == text_of(denied)
    assert len(upstream.services["ticket"].seen) == sent


async def test_timeout_of_side_effect_tool_says_result_unknown(env: Any) -> None:
    _app, _perms, c, key = env
    await grant(c, "ticket", key)
    tools, _, sessions = await assemble(["mcp:ticket:create_ticket"], call_timeout_s=0.5)
    try:
        result = await call(tools, "ticket__create_ticket", title="slow")
    finally:
        await sessions.aclose()
    assert result.is_error
    assert result.outcome is Outcome.UNKNOWN
    assert "可能已经做了" in text_of(result)


async def test_acp_gets_gateway_address_and_agent_key(env: Any) -> None:
    _app, _perms, _c, _key = env
    catalog = await gateway_catalog(GATEWAY, ttl_s=0, redis=None)
    access = await agent_access(GATEWAY, AGENT, name="x", holder=employee, ttl_s=0)
    servers, notices = await cli_mcp_servers(
        ["mcp:weather:get_weather", "mcp:ticket:create_ticket"],
        catalog,
        user_id=ALICE,
        digests={},
        drift_policy="warn",
        access=access,
    )
    assert [s["url"] for s in servers] == [f"{GATEWAY}/mcp/weather"]
    headers = {h["name"]: h["value"] for h in servers[0]["headers"]}
    assert headers["Authorization"] == f"Bearer {access.key}"
    assert [(k, d["server"], d["reason"]) for k, d in notices] == [
        (EventType.MCP_TOOL_SKIPPED, "ticket", "forbidden")
    ]


def _toolset() -> McpToolset:
    settings = get_settings().model_copy(update={"mcp_gateway_url": GATEWAY})
    return McpToolset(settings, None)


def _spec(*tool_names: str) -> AgentSpec:
    return AgentSpec(
        slug="dev",
        name="开发工程师",
        system_prompt="",
        model=ModelSpec(model="claude-sonnet-5"),
        tool_names=tool_names,
    )


async def test_attached_platform_service_is_installed_without_configuring_the_agent(
    env: Any,
) -> None:
    await register_platform("teamflow")
    toolset, attached = _toolset(), ["teamflow"]
    for own in ((), ("mcp:weather:get_weather",)):
        spec, skipped = await toolset.attach(_spec(*own), attached, agent_id=AGENT)
        assert skipped == []
        assert spec.tool_names == (*own, "mcp:teamflow:get_form", "mcp:teamflow:update_form")
        tools, notices, close = await toolset.tools(spec, ctx(), agent_id=AGENT, attached=attached)
        assert close is not None
        try:
            got = text_of(await call(tools, "teamflow__get_form", id="C1"))
        finally:
            await close()
        assert notices == [] and "云帆科技" in got
        effects = {t.name: t.effect for t in tools}
        assert effects["teamflow__get_form"] is ToolEffect.READ
        assert effects["teamflow__update_form"] is ToolEffect.EXTERNAL
        assert len(tools) == 2 + len(own)

        servers, notices = await toolset.cli_servers(
            spec, agent_id=AGENT, user_id=ALICE, grant="g", attached=attached
        )
        assert notices == []
        assert [s["name"] for s in servers] == ["teamflow", *(["weather"] if own else [])]
        headers = {h["name"]: h["value"] for h in servers[0]["headers"]}
        assert headers["X-Identity-Grant"] == "g" and headers["Authorization"].startswith("Bearer ")


async def test_an_enabled_skill_brings_its_own_platform_service(env: Any) -> None:
    await register_platform("teamflow")
    settings = get_settings().model_copy(
        update={"mcp_gateway_url": GATEWAY, "skill_platform_services": {"flow": "teamflow"}}
    )
    spec = dataclasses.replace(
        _spec("mcp:weather:get_weather"), skills=(SkillRefSpec("flow", 1), SkillRefSpec("other", 1))
    )
    thread = SimpleNamespace(agent_uuid=AGENT, created_by_uuid=ALICE, platform_services=None)
    segment: Any = Segment(spec=spec, input_content="", thread=cast(Any, thread))
    assembly = CapabilityAssembly(get_sessionmaker(), settings, cast(Any, None))
    notices: list[Any] = []
    ready = await assembly.with_platform_services(segment, redis=cast(Any, None), notices=notices)
    assert notices == []
    assert ready.spec.tool_names == (
        "mcp:weather:get_weather",
        "mcp:teamflow:get_form",
        "mcp:teamflow:update_form",
    )
    plain = dataclasses.replace(segment, spec=dataclasses.replace(spec, skills=()))
    same = await assembly.with_platform_services(plain, redis=cast(Any, None), notices=notices)
    assert same.spec.tool_names == plain.spec.tool_names


async def test_attached_service_that_is_not_registered_only_warns(env: Any) -> None:
    spec = _spec("mcp:weather:get_weather")
    toolset = _toolset()
    for name in ("teamflow", "ticket"):
        out, notices = await toolset.attach(spec, [name], agent_id=AGENT)
        assert out.tool_names == spec.tool_names
        assert [(k, d["server"], d["reason"]) for k, d in notices] == [
            (EventType.MCP_TOOL_SKIPPED, name, "unavailable")
        ]
        tools, notices, close = await toolset.tools(out, ctx(), agent_id=AGENT, attached=[name])
        assert close is not None
        await close()
        assert [t.name for t in tools] == ["weather__get_weather"] and notices == []


async def test_attached_service_survives_a_gateway_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    monkeypatch.setattr(McpGatewayClient, "transport", httpx.MockTransport(down))
    reset_gateway_cache()
    spec, notices = await _toolset().attach(_spec("bash"), ["teamflow"], agent_id=AGENT)
    assert spec.tool_names == ("bash",)
    assert [d["reason"] for _, d in notices] == ["unavailable"]
    assert await _toolset().attach(spec, [], agent_id=AGENT) == (spec, [])


async def test_editor_lists_only_tools_the_agent_key_can_use(env: Any) -> None:
    from atlas_agent.services.meta import EditorOptions, McpAgent

    _app, _perms, c, key = env
    await grant(c, "ticket", key, ["create_ticket"])
    settings = get_settings().model_copy(update={"mcp_gateway_url": GATEWAY})
    service = EditorOptions(None, None, settings)  # type: ignore[arg-type]
    listed = await service.list_tools(mcp_agent=McpAgent(AGENT, "测试智能体"))
    mcp = {t.name: t.available for t in listed.data if t.kind == "mcp"}
    assert mcp == {"mcp:weather:get_weather": True, "mcp:ticket:create_ticket": True}
    assert listed.mcp_subject is not None
    assert listed.mcp_subject.key_id == key.uuid
    assert listed.mcp_subject.key_status == "active"

    unsaved = await service.list_tools(mcp_agent=McpAgent(None, ""))
    assert [t.name for t in unsaved.data if t.kind == "mcp"] == ["mcp:weather:get_weather"]
    assert unsaved.mcp_subject is not None and unsaved.mcp_subject.hidden_servers == 1


async def test_saving_new_mcp_tool_requires_grant(env: Any) -> None:
    from atlas_agent.db.models import Agent
    from atlas_agent.errors import InvalidReference
    from atlas_agent.schemas.agent import AgentSpecIn
    from atlas_agent.services.spec_refs import McpToolScope, ReferenceTarget

    _app, _perms, c, key = env
    settings = get_settings().model_copy(update={"mcp_gateway_url": GATEWAY})
    scope = McpToolScope(settings, None)
    base = {"model": {"model": "claude-sonnet-5"}, "system_prompt": "x"}
    previous = AgentSpecIn.model_validate({**base, "tool_names": ["mcp:weather:get_weather"]})
    spec = AgentSpecIn.model_validate(
        {**base, "tool_names": ["mcp:weather:get_weather", "mcp:ticket:create_ticket"]}
    )
    agent = Agent(agent_uuid=AGENT, name="测试智能体", created_by_uuid=ALICE)
    with pytest.raises(InvalidReference, match="ticket__create_ticket"):
        await scope.admit(spec, previous, ReferenceTarget(agent))
    await grant(c, "ticket", key)
    await scope.admit(spec, previous, ReferenceTarget(agent))
    await scope.admit(previous, None, ReferenceTarget(None))
    with pytest.raises(InvalidReference, match="只能选全企业可用的 MCP 服务"):
        await scope.admit(spec, None, ReferenceTarget(None))


async def test_metadata_is_cached_per_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas_tenancy import TenantScope

    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tenant = request.headers["x-tenant-id"]
        asked.append(tenant)
        return httpx.Response(200, json={"services": [{"name": f"svc-{tenant[:8]}"}]})

    monkeypatch.setattr(McpGatewayClient, "transport", httpx.MockTransport(handler))
    reset_gateway_cache()
    ta, tb = uuid4(), uuid4()
    a, b = str(ta), str(tb)
    try:
        names = []
        for tenant in (ta, tb, ta):
            with TenantScope.enter(tenant):
                catalog = await gateway_catalog("http://gw", ttl_s=60, redis=None)
            names.append(catalog.metadata[0]["name"])
    finally:
        reset_gateway_cache()
    assert names == [f"svc-{a[:8]}", f"svc-{b[:8]}", f"svc-{a[:8]}"]
    assert asked == [a, b]


async def test_a_missing_key_is_requested_for_the_digital_employee(env: Any) -> None:
    _app, _perms, _c, _key = env
    agent = uuid4()

    async def nobody(_agent_id: UUID | str) -> UUID | None:
        return None

    with pytest.raises(GatewayUnavailable, match="还没有数字员工"):
        await agent_access(GATEWAY, agent, name="新智能体", holder=nobody, ttl_s=0)
    assert await key_of(agent) is None

    access = await agent_access(GATEWAY, agent, name="新智能体", holder=employee, ttl_s=0)
    made = await key_of(agent)
    assert made is not None and access.key is not None
    assert (str(made.uuid), str(made.client_uid)) == (str(access.key_id), ROBOT)

    again = await agent_access(GATEWAY, agent, name="新智能体", holder=nobody, ttl_s=0)
    assert again.key_id == access.key_id


async def test_a_disabled_employee_stops_every_service_for_the_run(env: Any) -> None:
    _app, perms, c, key = env
    await grant(c, "ticket", key)
    tools, _, sessions = await assemble(["mcp:weather:get_weather", "mcp:ticket:create_ticket"])
    perms.accounts[ROBOT]["status"] = "disabled"
    try:
        result = await call(tools, "weather__get_weather", city="上海")
        said = text_of(result)
        assert result.is_error and "账号" in said and "企业管理员" in said
        asked = perms.holder_checks
        assert text_of(await call(tools, "ticket__create_ticket", title="报修")) == said
        assert perms.holder_checks == asked
    finally:
        await sessions.aclose()


async def test_old_agent_keys_are_bound_to_their_digital_employees(env: Any) -> None:
    from atlas_mcpgateway.db.models import ApiKey
    from atlas_mcpgateway.db.session import get_sessionmaker as gateway_sessions
    from sqlalchemy import update

    _app, _perms, c, _key = env
    someone = uuid4()

    def agent(name: str, worker: UUID | None, status: str = "enabled") -> Agent:
        return Agent(
            agent_uuid=uuid4(),
            slug=f"{name}-{uuid4().hex[:8]}",
            name=name,
            status=status,
            created_by_uuid=ALICE,
            digital_employee_uid=worker,
        )

    old, taken, keyless = (agent(n, uuid4()) for n in ("old", "taken", "keyless"))
    faceless, archived = agent("faceless", None), agent("archived", None, "archived")
    async with get_sessionmaker()() as session:
        session.add_all([old, taken, keyless, faceless, archived])
        await session.commit()
    for a in (old, taken):
        await agent_key(c, a.agent_uuid)
    async with gateway_sessions()() as session:
        for a, holder in ((old, None), (taken, someone)):
            await session.execute(
                update(ApiKey)
                .where(ApiKey.client_code == str(a.agent_uuid))
                .values(client_uid=holder)
            )
        await session.commit()

    done = await bind_mcp_keys(GATEWAY)
    assert (done.bound_to_other, done.failed_companies) == ([taken.slug], 0)
    assert faceless.slug in done.without_employee and archived.slug not in done.without_employee
    bound = [await key_of(a.agent_uuid) for a in (old, taken, keyless)]
    assert bound[0] is not None and bound[0].client_uid == old.digital_employee_uid
    assert bound[1] is not None and bound[1].client_uid == someone
    assert bound[2] is None


async def test_descriptions_are_read_as_the_person_and_tested_against_the_company(
    env: Any,
) -> None:
    from atlas_agent.descriptions import CompanyCandidates, DescriptionSources
    from atlas_agent.errors import Forbidden, NotFound
    from atlas_agent.outbound import CallIdentity, use_identity
    from atlas_agent.skills import FakeSkillDirectory, override_skill_directory

    _app, _perms, c, _key = env
    scenes = {"scenes": {"create_ticket": "用户说要报修时使用。"}}
    await c.put("/api/v1/services/ticket/descriptions", json=scenes, headers=as_user(ADMIN))
    settings = get_settings().model_copy(update={"mcp_gateway_url": GATEWAY})

    def sources(who: str) -> DescriptionSources:
        use_identity(CallIdentity(UUID(who), UUID(who), TEST_TENANT))
        return DescriptionSources(settings, UUID(who))

    skills = FakeSkillDirectory()
    skills.add("sales", 1, "旧的")
    skills.add("sales", 2, "查销量")
    override_skill_directory(skills)
    try:
        with pytest.raises(Forbidden):
            await sources(str(ALICE)).service("ticket")
        mine = sources(ADMIN)
        with pytest.raises(NotFound):
            await mine.service("nothing")
        found = await mine.service("ticket")
        assert [(one.kind, one.target) for one in found] == [
            ("tool", "ticket/create_ticket"),
            ("tool", "ticket/delete_ticket"),
            ("service", "ticket"),
        ]
        assert found[0].told == "用户说要报修时使用。\n在工单系统里建一张工单。"
        assert found[0].detail == {"params": ["title"]}
        reset_gateway_cache()
        company = (await CompanyCandidates(settings, None).overlay()).company
    finally:
        use_identity(None)
        override_skill_directory(None)
    assert [(s.slug, s.version, s.about) for s in company.skills] == [("sales", 2, "查销量")]
    assert {(tool.id, tool.about) for tool in company.tools} == {
        ("mcp:ticket:create_ticket", found[0].told),
        ("mcp:ticket:delete_ticket", "删除一张工单。"),
        ("mcp:weather:get_weather", "查询某个城市今天的天气。"),
    }
