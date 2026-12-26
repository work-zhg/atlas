from __future__ import annotations

import asyncio
import json
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.models import Message, Run, RunEvent, Thread
from atlas_agent.db.session import fetch_one, get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.repositories.event_archive import EventArchive
from atlas_agent.services.subagent import BatchClaims, SubAgentRejected
from atlas_agent.settings import get_settings
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk
from sqlalchemy import select

from tests.fake_uc import AS_USER
from tests.fakes import JUDGE_MODEL, TurnModel, allow_judge, bind_allowing_judge, tool_call_chunk

PARENT_MODEL = "claude-opus-5"
CHILD_MODEL = "claude-haiku-4-5"


def _task_call(brief: str, name: str, call_id: str, *, fresh: bool = False) -> AIMessageChunk:
    args = json.dumps(
        {"description": brief, "subagent_type": name, "fresh": fresh}, ensure_ascii=False
    )
    return tool_call_chunk("task", args, call_id)


def make_app(parent: TurnModel, child: TurnModel):
    app = create_app()
    models = {PARENT_MODEL: parent, CHILD_MODEL: child, JUDGE_MODEL: allow_judge()}

    def builder(model_spec, **_kw):
        return models[model_spec.model]

    app.state.executor = build_executor(get_sessionmaker(), get_settings(), model_builder=builder)
    return app


@pytest.fixture
async def client_factory():
    clients: list[httpx.AsyncClient] = []

    async def make(parent: TurnModel, child: TurnModel) -> httpx.AsyncClient:
        await bind_allowing_judge()
        transport = ASGITransport(app=make_app(parent, child))
        c = httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER)
        clients.append(c)
        return c

    yield make
    for c in clients:
        await c.aclose()


async def setup_thread(client: httpx.AsyncClient, *, session_mode: str = "persistent") -> str:
    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "delegator",
            "name": "委派者",
            "spec": {
                "system_prompt": "你会委派任务。",
                "model": {"model": PARENT_MODEL},
                "tool_names": ["task"],
                "subagents": [
                    {
                        "name": "coder",
                        "description": "写代码",
                        "system_prompt": "你是 coder。",
                        "model": {"model": CHILD_MODEL},
                        "session_mode": session_mode,
                    }
                ],
            },
        },
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})
    return thread.json()["id"]


async def run_turn(client: httpx.AsyncClient, thread_id: str, prompt: str) -> dict:
    accepted = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={"content": [{"type": "text", "text": prompt}]},
    )
    assert accepted.status_code == 202, accepted.text
    run_id = accepted.json()["run_id"]

    terminal = {"succeeded", "failed", "cancelled", "interrupted"}
    deadline = asyncio.get_running_loop().time() + 20.0
    while asyncio.get_running_loop().time() < deadline:
        body = (await client.get(f"/v1/runs/{run_id}")).json()
        if body["status"] in terminal:
            return body
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} 超时未结束")


async def sub_threads(parent_id: str) -> list[Thread]:
    async with get_sessionmaker()() as session:
        stmt = (
            select(Thread)
            .where(Thread.parent_thread_uuid == UUID(parent_id))
            .order_by(Thread.created_at, Thread.thread_uuid)
        )
        return list((await session.execute(stmt)).scalars())


async def child_runs() -> list[Run]:
    async with get_sessionmaker()() as session:
        stmt = select(Run).where(Run.parent_run_uuid.isnot(None))
        return list((await session.execute(stmt)).scalars())


async def runs_of(thread_id) -> list[Run]:
    async with get_sessionmaker()() as session:
        stmt = select(Run).where(Run.thread_uuid == thread_id)
        return list((await session.execute(stmt)).scalars())


async def messages_blob(thread_id, *, role: str | None = None, kind: str | None = None) -> str:
    async with get_sessionmaker()() as session:
        stmt = select(Message).where(Message.thread_uuid == thread_id)
        if role:
            stmt = stmt.where(Message.role == role)
        if kind:
            stmt = stmt.where(Message.kind == kind)
        rows = list((await session.execute(stmt.order_by(Message.created_at))).scalars())
    return json.dumps([r.content for r in rows], ensure_ascii=False, default=str)


async def test_delegation_creates_a_child_thread_and_child_run(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_task_call("写个排序函数", "coder", "c1")],
            [AIMessageChunk(content="coder 写完了。")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="def sort(xs): return sorted(xs)")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    result = await run_turn(client, thread_id, "帮我写个排序函数")
    assert result["status"] == "succeeded", result

    subs = await sub_threads(thread_id)
    assert len(subs) == 1
    assert subs[0].subagent_name == "coder"
    assert subs[0].status == "active"
    parent_thread = await client.get(f"/v1/threads/{thread_id}")
    assert subs[0].workspace_dir == parent_thread.json()["workspace_dir"]
    assert subs[0].sandbox_thread_id == UUID(thread_id)

    children = await child_runs()
    assert len(children) == 1
    assert children[0].thread_uuid == subs[0].thread_uuid
    assert children[0].parent_run_uuid == UUID(result["id"])
    assert children[0].status == "succeeded"


async def test_subagent_output_reaches_the_main_thread_only_as_a_tool_result(
    client_factory,
) -> None:
    parent = TurnModel(
        scripts=[
            [_task_call("写个排序函数", "coder", "c1")],
            [AIMessageChunk(content="coder 写完了。")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="子智能体的结论")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    await run_turn(client, thread_id, "帮我写个排序函数")

    chat_blob = await messages_blob(UUID(thread_id), kind="chat")
    assert "子智能体的结论" not in chat_blob
    assert "coder 写完了。" in chat_blob

    tool_blob = await messages_blob(UUID(thread_id), kind="tool_result")
    assert "子智能体的结论" in tool_blob

    sub_blob = await messages_blob((await sub_threads(thread_id))[0].thread_uuid)
    assert "写个排序函数" in sub_blob
    assert "子智能体的结论" in sub_blob


async def test_the_api_hides_tool_results_from_the_message_list(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_task_call("写个排序函数", "coder", "c1")],
            [AIMessageChunk(content="coder 写完了。")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="子智能体的结论")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    await run_turn(client, thread_id, "帮我写个排序函数")

    body = (await client.get(f"/v1/threads/{thread_id}/messages")).json()
    roles = [m["role"] for m in body["data"]]
    payload = json.dumps(body, ensure_ascii=False)

    assert roles.count("user") == 1, "只应有用户那一条提问"
    assert "子智能体的结论" not in payload
    assert "tool_use" not in payload


async def test_child_threads_are_not_in_the_users_thread_list(client_factory) -> None:
    parent = TurnModel(
        scripts=[[_task_call("干活", "coder", "c1")], [AIMessageChunk(content="好了")]]
    )
    client = await client_factory(parent, TurnModel(scripts=[[AIMessageChunk(content="ok")]]))

    thread_id = await setup_thread(client)
    await run_turn(client, thread_id, "干活")

    listed = (await client.get("/v1/threads")).json()["data"]
    assert [t["id"] for t in listed] == [thread_id]
    sub_id = (await sub_threads(thread_id))[0].thread_uuid
    detail = (await client.get(f"/v1/threads/{sub_id}")).json()
    assert detail["subagent_name"] == "coder"
    assert detail["parent_thread_id"] == thread_id


async def test_second_delegation_resumes_the_same_session(client_factory) -> None:
    seen_histories: list[int] = []

    class RecordingChild(TurnModel):
        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            seen_histories.append(len(messages))
            async for chunk in super()._astream(messages, stop, run_manager, **kwargs):
                yield chunk

    parent = TurnModel(
        scripts=[
            [_task_call("第一步：读代码", "coder", "c1")],
            [AIMessageChunk(content="第一步完成")],
            [_task_call("第二步：改那三处", "coder", "c2")],
            [AIMessageChunk(content="第二步完成")],
        ]
    )
    child = RecordingChild(
        scripts=[
            [AIMessageChunk(content="读完了，有三处要改")],
            [AIMessageChunk(content="三处都改好了")],
        ]
    )
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    assert (await run_turn(client, thread_id, "开始"))["status"] == "succeeded"
    assert (await run_turn(client, thread_id, "继续"))["status"] == "succeeded"

    subs = await sub_threads(thread_id)
    assert len(subs) == 1
    assert len(await runs_of(subs[0].thread_uuid)) == 2

    assert len(seen_histories) == 2
    assert seen_histories[1] > seen_histories[0], seen_histories


async def test_fresh_archives_the_old_session_instead_of_deleting_it(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_task_call("第一次", "coder", "c1")],
            [AIMessageChunk(content="一轮完成")],
            [_task_call("重来", "coder", "c2", fresh=True)],
            [AIMessageChunk(content="二轮完成")],
        ]
    )
    child = TurnModel(
        scripts=[[AIMessageChunk(content="结论 A")], [AIMessageChunk(content="结论 B")]]
    )
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    await run_turn(client, thread_id, "开始")
    await run_turn(client, thread_id, "重来")

    subs = await sub_threads(thread_id)
    assert len(subs) == 2, subs
    assert subs[0].status == "archived"
    assert subs[1].status == "active"
    assert [t.subagent_name for t in subs] == ["coder", "coder"]


async def test_ephemeral_subagent_gets_a_new_session_every_time(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_task_call("调研 A", "coder", "c1")],
            [AIMessageChunk(content="A 完成")],
            [_task_call("调研 B", "coder", "c2")],
            [AIMessageChunk(content="B 完成")],
        ]
    )
    child = TurnModel(
        scripts=[[AIMessageChunk(content="A 的结论")], [AIMessageChunk(content="B 的结论")]]
    )
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client, session_mode="ephemeral")
    await run_turn(client, thread_id, "调研 A")
    await run_turn(client, thread_id, "调研 B")

    subs = await sub_threads(thread_id)
    assert len(subs) == 2
    assert {t.status for t in subs} == {"ephemeral"}


async def test_the_final_text_reaches_the_parent_as_the_tool_result(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_task_call("算一下", "coder", "c1")],
            [AIMessageChunk(content="转述完毕")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="答案是 42")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    run = await run_turn(client, thread_id, "算一下")
    assert run["status"] == "succeeded"

    sub_id = (await sub_threads(thread_id))[0].thread_uuid
    assert "答案是 42" in await messages_blob(sub_id, role="assistant")


async def test_child_run_uses_the_subagents_own_config(client_factory) -> None:
    parent = TurnModel(
        scripts=[[_task_call("干活", "coder", "c1")], [AIMessageChunk(content="好了")]]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="ok")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    await run_turn(client, thread_id, "干活")

    sub = (await sub_threads(thread_id))[0]
    child_run = (await runs_of(sub.thread_uuid))[0]

    async with get_sessionmaker()() as session:
        stmt = (
            select(RunEvent)
            .where(RunEvent.run_uuid == child_run.run_uuid, RunEvent.type == "run.started")
            .limit(1)
        )
        started = (await session.execute(stmt)).scalars().one()

    assert started.data["agent_name"] == "coder"
    assert started.data["agent_slug"] == "delegator/coder"
    assert started.data["model"] == CHILD_MODEL
    assert "task" in started.data["tools"]


async def test_a_subagent_can_spawn_a_subagent(client_factory) -> None:
    parent = TurnModel(
        scripts=[[_task_call("干活", "coder", "c1")], [AIMessageChunk(content="好了")]]
    )
    child = TurnModel(
        scripts=[
            [_task_call("细分一下", "coder", "g1")],
            [AIMessageChunk(content="孙结论：x=1")],
            [AIMessageChunk(content="子结论：孙说 x=1")],
        ]
    )
    client = await client_factory(parent, child)
    thread_id = await setup_thread(client)
    result = await run_turn(client, thread_id, "干活")
    assert result["status"] == "succeeded", result

    runs = {r.depth: r for r in await child_runs()}
    assert set(runs) == {1, 2}
    root_id = UUID(result["id"])
    assert runs[1].parent_run_uuid == root_id and runs[1].root_run_uuid == root_id
    assert runs[2].parent_run_uuid == runs[1].run_uuid and runs[2].root_run_uuid == root_id

    child_thread = (await sub_threads(thread_id))[0]
    grandchild_thread = (await sub_threads(str(child_thread.thread_uuid)))[0]
    assert grandchild_thread.root_thread_uuid == UUID(thread_id)
    assert grandchild_thread.stream_thread_id == UUID(thread_id)

    async with get_sessionmaker()() as session:
        archived = list(
            (
                await session.execute(select(RunEvent).where(RunEvent.run_uuid == runs[2].run_uuid))
            ).scalars()
        )
    assert archived and all(e.thread_uuid == UUID(thread_id) for e in archived)
    assert all(e.depth == 2 for e in archived)

    assert "子结论：孙说 x=1" in await messages_blob(thread_id, kind="tool_result")


async def test_admission_limits_are_global_and_per_run(client_factory, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "subagent_max_per_run", 1, raising=False)

    parent = TurnModel(
        scripts=[
            [_task_call("第一次", "coder", "c1")],
            [_task_call("第二次", "coder", "c2")],
            [AIMessageChunk(content="收到上限提示，我自己来")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="第一次的结论")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    result = await run_turn(client, thread_id, "连着派两次")
    assert result["status"] == "succeeded", result

    assert len(await child_runs()) == 1

    async with get_sessionmaker()() as session:
        stmt = select(RunEvent).where(
            RunEvent.run_uuid == UUID(result["id"]), RunEvent.type == "subagent.finished"
        )
        finished = list((await session.execute(stmt)).scalars())
    blob = json.dumps([e.data for e in finished], ensure_ascii=False)
    assert "上限" in blob, blob


def _two_task_calls(name_a: str, name_b: str) -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        tool_call_chunks=[
            {
                "name": "task",
                "args": json.dumps({"description": "第一半", "subagent_type": name_a}),
                "id": "p1",
                "index": 0,
            },
            {
                "name": "task",
                "args": json.dumps({"description": "第二半", "subagent_type": name_b}),
                "id": "p2",
                "index": 1,
            },
        ],
    )


async def test_same_subagent_twice_in_one_turn_is_rejected(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_two_task_calls("coder", "coder")],
            [AIMessageChunk(content="一个成了，另一个改天")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="做完了")]])
    client = await client_factory(parent, child)

    thread_id = await setup_thread(client)
    result = await run_turn(client, thread_id, "并发派两次")
    assert result["status"] == "succeeded", result

    assert len(await child_runs()) == 1
    assert len(await sub_threads(thread_id)) == 1

    async with get_sessionmaker()() as session:
        stmt = select(RunEvent).where(
            RunEvent.run_uuid == UUID(result["id"]), RunEvent.type == "subagent.finished"
        )
        blob = json.dumps(
            [e.data for e in (await session.execute(stmt)).scalars()], ensure_ascii=False
        )
    assert "串行" in blob, blob


def test_batch_claims_reject_the_same_subagent_until_released() -> None:
    claims = BatchClaims()
    claims.claim("coder")
    claims.claim("researcher")
    with pytest.raises(SubAgentRejected, match=r"串行.*合并成一次"):
        claims.claim("coder")
    claims.release("coder")
    claims.claim("coder")


async def test_different_subagents_in_one_turn_run_in_parallel(client_factory) -> None:
    parent = TurnModel(
        scripts=[
            [_two_task_calls("coder", "researcher")],
            [AIMessageChunk(content="两边都回来了")],
        ]
    )
    child = TurnModel(scripts=[[AIMessageChunk(content="做完了")]])
    client = await client_factory(parent, child)

    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "two-subagents",
            "name": "双子",
            "spec": {
                "system_prompt": "p",
                "model": {"model": PARENT_MODEL},
                "tool_names": ["task"],
                "subagents": [
                    {
                        "name": n,
                        "description": n,
                        "system_prompt": n,
                        "model": {"model": CHILD_MODEL},
                    }
                    for n in ("coder", "researcher")
                ],
            },
        },
    )
    assert agent.status_code == 201, agent.text
    thread_id = (await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})).json()[
        "id"
    ]

    result = await run_turn(client, thread_id, "并发派给两个人")
    assert result["status"] == "succeeded", result

    subs = await sub_threads(thread_id)
    assert sorted(t.subagent_name for t in subs) == ["coder", "researcher"]
    assert len(await child_runs()) == 2


async def test_thread_detail_reports_how_many_subsessions_would_be_deleted(
    client_factory,
) -> None:
    parent = TurnModel(
        scripts=[[_task_call("干活", "coder", "c1")], [AIMessageChunk(content="好了")]]
    )
    client = await client_factory(parent, TurnModel(scripts=[[AIMessageChunk(content="ok")]]))

    thread_id = await setup_thread(client)
    before = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert before["subagent_thread_count"] == 0

    await run_turn(client, thread_id, "干活")

    after = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert after["subagent_thread_count"] == 1


async def test_thread_detail_exposes_the_running_run(client_factory) -> None:
    parent = TurnModel(scripts=[[AIMessageChunk(content="做完了")]])
    client = await client_factory(parent, TurnModel(scripts=[[AIMessageChunk(content="ok")]]))
    thread_id = await setup_thread(client)

    assert (await client.get(f"/v1/threads/{thread_id}")).json()["active_run_id"] is None

    run_id = (await run_turn(client, thread_id, "干活"))["id"]

    detail = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert detail["active_run_id"] is None, detail

    async with get_sessionmaker()() as session:
        run = await fetch_one(session, Run, Run.run_uuid == UUID(run_id))
        assert run is not None
        run.status = "suspended"
        await session.commit()

    detail = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert detail["active_run_id"] == str(run_id)


async def test_subagent_approvals_land_on_the_thread_stream(client_factory) -> None:
    from uuid import uuid4

    from atlas_agent.db.models import Approval
    from atlas_agent.redisx import make_redis
    from atlas_agent.stream.relay import EventRelay
    from atlas_engine.contracts.events import EventFactory, EventType

    parent = TurnModel(
        scripts=[
            [_task_call("写个报告", "coder", "c1")],
            [AIMessageChunk(content="coder 写完了。")],
        ]
    )
    client = await client_factory(parent, TurnModel(scripts=[[AIMessageChunk(content="ok")]]))
    thread_id = await setup_thread(client)
    await run_turn(client, thread_id, "干活")

    children = await child_runs()
    assert children, "应当有一个子 run"
    sub_run_id = children[0].run_uuid

    approval_id = uuid4()
    async with get_sessionmaker()() as session:
        session.add(
            Approval(
                approval_uuid=approval_id,
                run_uuid=sub_run_id,
                tool_name="Write /workspace/report.md",
                args={"file_path": "/workspace/report.md"},
                status="pending",
            )
        )
        await session.commit()

    redis = make_redis(get_settings())
    try:
        relay = EventRelay(redis, ttl_s=get_settings().run_events_ttl_s)
        async with get_sessionmaker()() as session:
            floor = await EventArchive(session).thread_seq_floor(UUID(thread_id))
        event = EventFactory(sub_run_id, _utcnow, base_depth=1).make(
            EventType.APPROVAL_REQUIRED,
            {
                "approval_id": str(approval_id),
                "tool_name": "Write /workspace/report.md",
                "args": {"file_path": "/workspace/report.md"},
                "reason": "子智能体请求执行该工具",
            },
        )
        stamped = await relay.publish(event, thread_id=UUID(thread_id), floor=floor)
        async with get_sessionmaker()() as session:
            await EventArchive(session).archive_events([stamped], thread_id=UUID(thread_id))
            await session.commit()
    finally:
        await redis.aclose()

    async with get_sessionmaker()() as session:
        rows = list(
            (
                await session.execute(
                    select(RunEvent).where(
                        RunEvent.thread_uuid == UUID(thread_id),
                        RunEvent.type == "approval.required",
                    )
                )
            ).scalars()
        )

    assert len(rows) == 1, rows
    row = rows[0]
    assert row.depth == 1, "没标成子智能体的事件，前端会把它当主 agent 的"
    assert row.run_uuid == sub_run_id, "决策会被提交到父 run 的端点，拿到 404"
    assert row.data["approval_id"] == str(approval_id)


def _utcnow():
    from datetime import UTC, datetime

    return datetime.now(UTC)


async def test_the_forwarding_machinery_is_gone(client_factory) -> None:
    from atlas_agent.services import subagent as subagent_mod

    assert not hasattr(subagent_mod.SubAgentService, "_forward_approvals")
    assert not hasattr(subagent_mod, "get_stream_writer")


async def test_admission_is_a_hard_limit_for_concurrent_spawns(client_factory, monkeypatch) -> None:
    from atlas_agent.redisx import make_redis
    from atlas_agent.services.subagent import SubAgentRejected, SubAgentService
    from atlas_agent.stream.relay import EventRelay
    from atlas_engine.contracts.spec import AgentSpec, ModelSpec, SubAgentSpec

    settings = get_settings()
    monkeypatch.setattr(settings, "subagent_max_running", 2, raising=False)
    client = await client_factory(TurnModel(scripts=[]), TurnModel(scripts=[]))
    thread_id = await setup_thread(client, session_mode="ephemeral")
    async with get_sessionmaker()() as session:
        thread = await fetch_one(session, Thread, Thread.thread_uuid == UUID(thread_id))
    assert thread is not None

    async def no_dispatch(_run_id: UUID) -> None:
        return None

    redis = make_redis(settings)
    try:
        service = SubAgentService(
            get_sessionmaker(),
            settings,
            no_dispatch,
            EventRelay(redis),
            parent_run_id=uuid4(),
            parent_thread=thread,
            parent_spec=AgentSpec(
                slug="delegator",
                name="委派者",
                system_prompt="",
                model=ModelSpec(model=PARENT_MODEL),
                subagents=(
                    SubAgentSpec(
                        name="coder",
                        description="写代码",
                        system_prompt="",
                        model=ModelSpec(model=CHILD_MODEL),
                        session_mode="ephemeral",
                    ),
                ),
            ),
            agent_version_id=uuid4(),
        )
        outcomes = await asyncio.gather(
            *(service.spawn("coder", f"第 {i} 份") for i in range(3)), return_exceptions=True
        )
    finally:
        await redis.aclose()

    rejected = [o for o in outcomes if isinstance(o, SubAgentRejected)]
    assert len(rejected) == 1 and "上限" in str(rejected[0]), outcomes
    runs = await child_runs()
    assert len(runs) == 2
    async with get_sessionmaker()() as session:
        for run in runs:
            briefs = (
                await session.execute(select(Message).where(Message.run_uuid == run.run_uuid))
            ).scalars()
            assert len(list(briefs)) == 1
        children = (
            await session.execute(
                select(Thread).where(Thread.parent_thread_uuid == UUID(thread_id))
            )
        ).scalars()
        assert len(list(children)) == 2
