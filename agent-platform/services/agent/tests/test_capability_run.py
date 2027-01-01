from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.capability import CandidateScope, CandidateSource, LoadedSet, LoadedSkill
from atlas_agent.db.models import RunEvent, ThreadContext
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.errors import InvalidReference
from atlas_agent.executor.compose import build_executor
from atlas_agent.providers.mcp import McpToolset
from atlas_agent.providers.mcp.gateway import McpGatewayClient, reset_gateway_cache
from atlas_agent.schemas.agent import AgentSpecIn
from atlas_agent.services.spec_refs import FixedToolScope, ReferenceTarget
from atlas_agent.settings import get_settings
from atlas_agent.skills import FakeSkillDirectory, override_skill_directory
from atlas_engine.contracts.capability import SelectionResult
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, ModelSpec
from atlas_engine.contracts.tools import ToolSpec
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk, ToolMessage
from pydantic import PrivateAttr
from sqlalchemy import select

from tests.fake_uc import AS_USER
from tests.gateway_env import (
    AGENT,
    ALICE,
    GATEWAY,
    FakeMcp,
    FakeMcpService,
    agent_key,
    ctx,
    grant,
    register,
    register_platform,
)
from tests.test_runs_api import wait_for_status

from .fakes import TurnModel, tool_call_chunk
from .graphs import run_agent

pytestmark = pytest.mark.usefixtures("gateway_environment")


class Recording(TurnModel):
    _bound: list[list[str]] = PrivateAttr(default_factory=list)

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self._bound.append([t.name for t in tools])
        return self


class FakePool:
    size = 7

    def __init__(self, *tools: str) -> None:
        self.waiting = set(tools)
        self.touched: list[str] = []
        self.needs: list[str] = []

    def prompt(self) -> str:
        return "还能加载的：crm__query、crm__delete"

    def hidden(self, tool: str) -> bool:
        return tool in self.waiting

    def touch(self, tool: str) -> None:
        self.touched.append(tool)

    async def search(self, need: str) -> SelectionResult:
        self.needs.append(need)
        self.waiting.discard("crm__query")
        return SelectionResult("已经加载 crm__query", {"via": "model", "loaded": {"tries": 0}})

    async def claim(self, tool: str) -> SelectionResult:
        self.waiting.discard(tool)
        return SelectionResult(f"{tool} 刚加载，请再调用一次", {"via": "name"})


def _spec() -> AgentSpec:
    return AgentSpec(slug="a", name="a", system_prompt="你是助手", model=ModelSpec(model="m"))


def _crm(called: list[str]) -> list[ToolSpec]:
    def tool(name: str) -> ToolSpec:
        async def run(**_: Any) -> str:
            called.append(name)
            return "三笔订单"

        schema = {"type": "object", "properties": {"id": {"type": "string"}}}
        return ToolSpec(name, name, schema, run, annotations={"readOnlyHint": True})

    return [tool("crm__query"), tool("crm__delete")]


async def test_searching_mid_chat_shows_the_new_tool_and_tells_the_page() -> None:
    model = Recording(
        scripts=[
            [tool_call_chunk("tool_search", '{"need":"查订单"}', "c1")],
            [tool_call_chunk("crm__query", '{"id":"1"}', "c2")],
            [AIMessageChunk(content="有三笔")],
        ]
    )
    pool, called = FakePool("crm__query", "crm__delete"), []
    events = [
        e
        async for e in run_agent(
            _spec(), model, run_id=uuid4(), input_content="查订单", tools=_crm(called), pool=pool
        )
    ]
    assert "tool_search" in model._bound[0] and "crm__query" not in model._bound[0]
    assert all("crm__query" in names for names in model._bound[1:])
    assert not any("crm__delete" in names for names in model._bound)
    assert "还能加载的" in str(model.seen[0][0].content)
    assert pool.needs == ["查订单"] and called == ["crm__query"]
    assert "crm__query" in pool.touched
    kinds = [e.type for e in events]
    started, done = kinds.index(EventType.STAGE_STARTED), kinds.index(EventType.STAGE_COMPLETED)
    assert kinds.index(EventType.TOOL_STARTED) < started < done
    assert events[started].data == {"stage": "select", "total": 7}
    finished = events[done].data
    assert finished["stage"] == "select" and finished["duration_ms"] >= 0
    assert finished["via"] == "model" and finished["loaded"] == {"tries": 0}


async def test_an_unloaded_tool_is_not_run_on_guessed_arguments() -> None:
    model = TurnModel(
        scripts=[
            [tool_call_chunk("crm__delete", '{"guess":1}', "c1")],
            [tool_call_chunk("crm__delete", '{"id":"1"}', "c2")],
            [AIMessageChunk(content="删好了")],
        ]
    )
    called: list[str] = []
    events = [
        e
        async for e in run_agent(
            _spec(),
            model,
            run_id=uuid4(),
            input_content="删掉",
            tools=_crm(called),
            pool=FakePool("crm__delete"),
        )
    ]
    assert called == ["crm__delete"]
    told = [m for m in model.seen[1] if isinstance(m, ToolMessage)]
    assert [(m.status, m.content) for m in told] == [("error", "crm__delete 刚加载，请再调用一次")]
    assert [e.type for e in events].count(EventType.TOOL_FAILED) == 1


@pytest.fixture
async def services(gateway: Any, upstream: FakeMcp) -> Any:
    weather = FakeMcpService()
    weather.tool(
        "get_weather",
        "查询某个城市今天的天气。",
        lambda args, h: f"{args['city']}：小雨",
        properties={"city": {"type": "string"}},
        annotations={"readOnlyHint": True},
    )
    ticket = FakeMcpService()
    ticket.tool("create_ticket", "建一张工单。", lambda _a, _h: "T-1")
    ticket.tool("delete_ticket", "删除一张工单。", lambda _a, _h: "deleted")
    upstream.services.update({"weather": weather, "ticket": ticket})
    _app, _perms, c = gateway
    await register(c, "weather", visibility="public", upstream=upstream)
    await register(c, "ticket", upstream=upstream)
    await register_platform("teamflow")
    return c


@pytest.fixture
def skills() -> Iterator[FakeSkillDirectory]:
    fake = FakeSkillDirectory()
    override_skill_directory(fake)
    yield fake
    override_skill_directory(None)


def _settings(**kw: Any) -> Any:
    update = {
        "mcp_gateway_url": GATEWAY,
        "skill_platform_services": {"flow": "teamflow", "gone": "not-registered"},
        **kw,
    }
    return get_settings().model_copy(update=update)


def _scope(**kw: Any) -> CandidateScope:
    given: dict[str, Any] = {
        "agent_id": AGENT,
        "agent_name": "测试智能体",
        "owner": ALICE,
        "tool_names": ("filesystem",),
        "skills": (),
    }
    return CandidateScope(**{**given, **kw})


async def test_candidates_are_what_the_agent_may_use_and_can_use(
    services: Any, skills: FakeSkillDirectory
) -> None:
    key = await agent_key(services)
    await grant(services, "ticket", key, "tools", ["create_ticket"])
    skills.add("flow", 1)
    skills.add("flow", 2, description="画流程")
    skills.add("gone", 1)
    skills.add("fixed", 1)
    skills.add("browser", 1)
    skills.add("off", 1, status="disabled")
    source = CandidateSource(_settings(), None)
    found = await source.collect(
        _scope(
            tool_names=("filesystem", "mcp:weather:get_weather"),
            skills=("fixed",),
            hidden_skills=frozenset({"browser"}),
        ),
        LoadedSet(),
    )
    assert [(s.slug, s.version, s.about, s.title) for s in found.skills] == [
        ("flow", 2, "画流程", "teamflow")
    ]
    assert [t.id for t in found.skills[0].tools] == [
        "mcp:teamflow:get_form",
        "mcp:teamflow:update_form",
    ]
    assert [t.id for t in found.tools] == ["mcp:ticket:create_ticket"]
    assert found.fixed.skills == ("fixed",) and found.fixed.tools == ("mcp:weather:get_weather",)
    assert found.fixed.tokens > 0 and found.missing == ()
    assert (
        found.fixed.about[0].startswith("fixed：") and "weather__get_weather" in found.fixed.about
    )

    kept = await source.collect(_scope(), LoadedSet(skills=(LoadedSkill("flow", 1),)))
    assert [s.version for s in kept.skills if s.slug == "flow"] == [1]
    skills.set_status("flow", 1, "revoked")
    moved = await source.collect(_scope(), LoadedSet(skills=(LoadedSkill("flow", 1),)))
    assert [s.version for s in moved.skills if s.slug == "flow"] == [2]

    no_files = await source.collect(_scope(tool_names=()), LoadedSet())
    assert no_files.skills == () and len(no_files.tools) == 2


async def test_losing_one_side_keeps_the_other(
    skills: FakeSkillDirectory, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    monkeypatch.setattr(McpGatewayClient, "transport", httpx.MockTransport(down))
    reset_gateway_cache()
    skills.add("flow", 1)
    skills.add("writing", 1)
    found = await CandidateSource(_settings(), None).collect(_scope(), LoadedSet())
    assert [s.slug for s in found.skills] == ["writing"]
    assert found.tools == () and found.missing == ("mcp",)


async def test_a_candidate_that_disappeared_does_not_break_the_turn(services: Any) -> None:
    settings = _settings()
    spec = AgentSpec(
        slug="a",
        name="测试智能体",
        system_prompt="",
        model=ModelSpec(model="m"),
        tool_names=("mcp:weather:get_weather", "mcp:weather:gone", "mcp:nowhere:x"),
    )
    tools, notices, close = await McpToolset(settings, None).tools(
        spec, ctx(), agent_id=AGENT, optional=("mcp:weather:gone", "mcp:nowhere:x")
    )
    assert close is not None
    await close()
    assert [t.name for t in tools] == ["weather__get_weather"] and notices == []


async def test_saving_counts_the_tools_that_come_with_skills(services: Any) -> None:
    def spec(**kw: Any) -> AgentSpecIn:
        return AgentSpecIn.model_validate(
            {"model": {"model": "m"}, "skills": [{"slug": "flow", "version": 1}], **kw}
        )

    async def admit(given: AgentSpecIn, **limits: Any) -> None:
        scope = FixedToolScope(_settings(**limits), None)
        await scope.admit(given, None, ReferenceTarget(None))

    both = spec(tool_names=["mcp:weather:get_weather"])
    await admit(both)
    await admit(spec(), fixed_tools_max=2)
    with pytest.raises(InvalidReference, match="共 3 个，超过上限 2 个"):
        await admit(both, fixed_tools_max=2)
    with pytest.raises(InvalidReference, match="token，超过上限 10"):
        await admit(both, fixed_tokens_max=10)


async def _ask(client: httpx.AsyncClient, thread: str, text: str) -> list[dict[str, Any]]:
    sent = await client.post(
        f"/v1/threads/{thread}/runs", json={"content": [{"type": "text", "text": text}]}
    )
    run = sent.json()["run_id"]
    done = await wait_for_status(client, run)
    assert done["status"] == "succeeded", done
    async with get_sessionmaker()() as session:
        stmt = select(RunEvent).where(RunEvent.run_uuid == UUID(run)).order_by(RunEvent.seq)
        return [{"type": e.type, "data": e.data} for e in (await session.scalars(stmt)).all()]


async def test_a_conversation_picks_once_and_remembers(services: Any) -> None:
    model = Recording(
        scripts=[
            [AIMessageChunk(content='{"picks": ["M1"], "sure": true}')],
            [tool_call_chunk("weather__get_weather", '{"city":"杭州"}', "c1")],
            [AIMessageChunk(content="小雨")],
            [AIMessageChunk(content="不客气")],
        ]
    )
    settings = _settings(select_over_skills=0, select_over_tools=0, select_over_tokens=0)
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(), settings, model_builder=lambda *_a, **_k: model
    )
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as client:
        body = {"slug": "helper", "name": "助手", "spec": {"model": {"model": "claude-opus-5"}}}
        agent = (await client.post("/v1/agents", json=body)).json()
        thread = (await client.post("/v1/threads", json={"agent_id": agent["id"]})).json()["id"]
        await agent_key(services, UUID(agent["id"]))
        first = await _ask(client, thread, "杭州天气怎么样")
        steps = [(e["type"], e["data"]["stage"]) for e in first if "stage" in e["data"]]
        assert first[0]["type"] == "run.started"
        assert steps == [
            ("stage.started", "prepare"),
            ("stage.started", "select"),
            ("stage.completed", "select"),
            ("stage.completed", "prepare"),
        ]
        picked = next(e["data"] for e in first if "via" in e["data"])
        assert picked["via"] == "model"
        assert picked["mcp"] == [{"server": "weather", "title": "weather", "tools": 1}]
        called = next(e["data"] for e in first if e["type"] == "tool.started")
        assert (called["source"], called["server"]) == ("mcp", "weather")
        assert "weather__get_weather" in model._bound[0]

        async with get_sessionmaker()() as session:
            row = await session.scalar(
                select(ThreadContext).where(ThreadContext.thread_uuid == UUID(thread))
            )
        assert row is not None
        assert row.loaded == {"tries": 0, "skills": [], "tools": ["mcp:weather:get_weather"]}

        second = await _ask(client, thread, "谢谢")
        assert {e["data"]["stage"] for e in second if "stage" in e["data"]} == {"prepare"}
        assert "weather__get_weather" in model._bound[-1]


async def test_an_agent_with_its_own_identity_keeps_to_what_was_chosen() -> None:
    def spec(**kw: Any) -> AgentSpecIn:
        return AgentSpecIn.model_validate({"model": {"model": "m"}, **kw})

    assert spec().selects_automatically("user") and not spec().selects_automatically("agent")
    assert spec(auto_select=True).selects_automatically("agent")
    assert not spec(auto_select=False).selects_automatically("user")
    cli = spec(kind="cli", cli={"cli_type": "claude"}, auto_select=True)
    assert not cli.selects_automatically("user")
