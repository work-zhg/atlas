from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import redis.asyncio as aioredis
from atlas_agent.api.app import create_app
from atlas_agent.db.session import fetch_one, get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.executor.segment import SegmentExecution
from atlas_agent.redisx import shared_events_redis
from atlas_agent.settings import get_settings
from atlas_agent.stream.relay import EventRelay
from atlas_jobs import JobContext, NoParams
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk

from tests.fake_uc import AS_USER
from tests.fakes import TurnModel, tool_call_chunk
from tests.test_runs_api import wait_for_status

GUARDED_SPEC = {
    "system_prompt": "p",
    "model": {"model": "claude-opus-5"},
    "tool_names": ["write_todos"],
    "approval": {"default_mode": "plan"},
}
APPROVE = {"decision": "approved", "approval_mode": "auto"}


def make_app():
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(),
        get_settings(),
        model_builder=lambda *_a, **_k: TurnModel(
            scripts=[
                [tool_call_chunk("exit_plan_mode", '{"plan":"先记待办"}', "c1")],
                [AIMessageChunk(content="办完了")],
            ]
        ),
    )
    return app


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


@pytest.fixture
async def redis() -> aioredis.Redis:
    client = aioredis.from_url(get_settings().redis_url, decode_responses=True)
    yield client
    await client.aclose()


async def _open_guarded_run(client: httpx.AsyncClient) -> str:
    agent = await client.post(
        "/v1/agents", json={"slug": "guarded", "name": "受管控", "spec": GUARDED_SPEC}
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"], "title": "t"})
    res = await client.post(
        f"/v1/threads/{thread.json()['id']}/runs",
        json={"content": [{"type": "text", "text": "记个待办"}]},
    )
    return str(res.json()["run_id"])


async def _start_guarded_run(client: httpx.AsyncClient) -> tuple[str, str]:
    run_id = await _open_guarded_run(client)
    for _ in range(60):
        pending = (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"]
        if pending:
            return run_id, pending[0]["id"]
        await asyncio.sleep(0.1)
    raise AssertionError("没等到待决的确认项")


async def _wait_suspended(client: httpx.AsyncClient, run_id: str) -> dict[str, Any]:
    run: dict[str, Any] = {}
    for _ in range(100):
        run = (await client.get(f"/v1/runs/{run_id}")).json()
        if run["status"] == "suspended":
            return run
        await asyncio.sleep(0.1)
    raise AssertionError(f"run 没有挂起：{run}")


async def test_run_waits_suspended_on_the_approval(client: httpx.AsyncClient) -> None:
    run_id, _ = await _start_guarded_run(client)

    run = await _wait_suspended(client, run_id)
    assert run["awaiting_user"] is False, run
    await asyncio.sleep(0.3)
    assert (await client.get(f"/v1/runs/{run_id}")).json()["status"] == "suspended"


async def test_approve_resumes_the_run(client: httpx.AsyncClient) -> None:
    run_id, approval_id = await _start_guarded_run(client)

    res = await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json=APPROVE)
    assert res.status_code == 200, res.text

    run = await wait_for_status(client, run_id)
    assert run["status"] == "succeeded", run
    thread = (await client.get(f"/v1/threads/{run['thread_id']}")).json()
    assert thread["approval_mode"] == "auto", thread
    assert thread["approval"]["mode"] == "auto"


async def test_approving_a_plan_requires_an_allowed_execution_mode(
    client: httpx.AsyncClient,
) -> None:
    run_id, approval_id = await _start_guarded_run(client)
    url = f"/v1/runs/{run_id}/approvals/{approval_id}"
    missing = await client.post(url, json={"decision": "approved"})
    assert missing.status_code == 400, missing.text
    assert (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"], "被错误地消费了"


async def test_the_allowed_modes_are_the_ones_registered_with_the_plan(
    client: httpx.AsyncClient,
) -> None:
    from atlas_agent.db.models import Approval
    from sqlalchemy import update

    run_id, approval_id = await _start_guarded_run(client)
    (pending,) = (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"]
    assert pending["kind"] == "plan" and pending["execution_modes"] == ["manual", "auto"]

    async with get_sessionmaker()() as session:
        await session.execute(
            update(Approval)
            .where(Approval.approval_uuid == UUID(approval_id))
            .values(execution_modes=["manual"])
        )
        await session.commit()
    url = f"/v1/runs/{run_id}/approvals/{approval_id}"
    assert (await client.post(url, json=APPROVE)).status_code == 400
    ok = await client.post(url, json={"decision": "approved", "approval_mode": "manual"})
    assert ok.status_code == 200, ok.text
    await wait_for_status(client, run_id)


async def test_a_mode_outside_the_allowed_range_is_refused(client: httpx.AsyncClient) -> None:
    spec = {**GUARDED_SPEC, "approval": {"default_mode": "auto", "allowed_modes": ["auto"]}}
    agent = await client.post(
        "/v1/agents", json={"slug": "auto-only", "name": "只许自动", "spec": spec}
    )
    thread = (await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})).json()
    bad = await client.post(
        f"/v1/threads/{thread['id']}/runs",
        json={"content": [{"type": "text", "text": "x"}], "approval_mode": "manual"},
    )
    assert bad.status_code == 400, bad.text
    detail = (await client.get(f"/v1/threads/{thread['id']}")).json()
    assert detail["approval"] == {"mode": "auto", "default_mode": "auto", "allowed_modes": ["auto"]}


async def test_reject_lets_the_run_finish(client: httpx.AsyncClient) -> None:
    run_id, approval_id = await _start_guarded_run(client)

    await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json={"decision": "rejected"})
    run = await wait_for_status(client, run_id)
    assert run["status"] == "succeeded", "拒绝把整轮弄失败了"


async def test_second_decision_conflicts(client: httpx.AsyncClient) -> None:
    run_id, approval_id = await _start_guarded_run(client)

    first = await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json=APPROVE)
    second = await client.post(
        f"/v1/runs/{run_id}/approvals/{approval_id}", json={"decision": "rejected"}
    )

    assert first.status_code == 200
    assert second.status_code == 409, "重复决策没被拒"
    await wait_for_status(client, run_id)


async def test_an_approval_survives_a_process_restart(client: httpx.AsyncClient) -> None:
    run_id, approval_id = await _start_guarded_run(client)

    await _wait_suspended(client, run_id)

    old = client._transport.app.state.executor  # type: ignore[attr-defined]
    await old.shutdown()
    fresh = build_executor(
        get_sessionmaker(),
        get_settings(),
        model_builder=lambda *_a, **_k: TurnModel(
            scripts=[
                [tool_call_chunk("exit_plan_mode", '{"plan":"先记待办"}', "c1")],
                [AIMessageChunk(content="重启后办完了")],
            ]
        ),
    )
    client._transport.app.state.executor = fresh  # type: ignore[attr-defined]

    still = (await client.get(f"/v1/runs/{run_id}")).json()
    assert still["status"] == "suspended", f"被孤儿回收误杀了：{still}"

    res = await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json=APPROVE)
    assert res.status_code == 200, res.text

    final = await wait_for_status(client, run_id)
    assert final["status"] == "succeeded", final


async def test_a_pending_approval_does_not_resume_early(client: httpx.AsyncClient) -> None:
    run_id, _approval_id = await _start_guarded_run(client)
    await _wait_suspended(client, run_id)
    executor = client._transport.app.state.executor  # type: ignore[attr-defined]

    assert await executor.resume_if_ready(run_id) is False, "没决策就被续跑了"
    await _recover(executor)

    run = (await client.get(f"/v1/runs/{run_id}")).json()
    assert run["status"] == "suspended", run


async def test_an_old_approval_never_expires(client: httpx.AsyncClient) -> None:
    from datetime import UTC, datetime, timedelta

    from atlas_agent.db.models import Approval
    from sqlalchemy import update

    run_id, approval_id = await _start_guarded_run(client)
    await _wait_suspended(client, run_id)
    executor = client._transport.app.state.executor  # type: ignore[attr-defined]

    long_ago = datetime.now(UTC) - timedelta(days=30)
    async with get_sessionmaker()() as session:
        await session.execute(
            update(Approval)
            .where(Approval.approval_uuid == UUID(approval_id))
            .values(created_at=long_ago)
        )
        await session.commit()

    await _recover(executor)
    assert (await client.get(f"/v1/runs/{run_id}")).json()["status"] == "suspended"
    async with get_sessionmaker()() as session:
        row = await fetch_one(session, Approval, Approval.approval_uuid == UUID(approval_id))
        assert row is not None and row.status == "pending", row.status if row else None

    res = await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json=APPROVE)
    assert res.status_code == 200, res.text
    final = await wait_for_status(client, run_id)
    assert final["status"] == "succeeded", final
    thread_id = (await client.get(f"/v1/runs/{run_id}")).json()["thread_id"]
    again = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={"content": [{"type": "text", "text": "换个思路"}]},
    )
    assert again.status_code == 202, again.text


async def test_an_online_wait_is_not_mistaken_for_a_suspension(
    client: httpx.AsyncClient,
) -> None:
    from atlas_agent.db.models import Run
    from sqlalchemy import update

    run_id, _approval_id = await _start_guarded_run(client)
    await _wait_suspended(client, run_id)
    executor = client._transport.app.state.executor  # type: ignore[attr-defined]

    async with get_sessionmaker()() as session:
        await session.execute(
            update(Run)
            .where(Run.run_uuid == UUID(run_id))
            .values(status="running", awaiting_user=True, waiting_on=None, owner="elsewhere")
        )
        await session.commit()

    await _recover(executor)
    assert await executor.resume_if_ready(UUID(run_id)) is False

    run = (await client.get(f"/v1/runs/{run_id}")).json()
    assert run["status"] == "running" and run["awaiting_user"] is True, run


async def test_cli_approvals_mark_the_run_awaiting_user(
    client: httpx.AsyncClient, redis: aioredis.Redis
) -> None:
    from atlas_agent.approval import OnlineApprovals
    from atlas_agent.cli.runtime import _awaiting_sync
    from atlas_agent.db.models import Approval
    from atlas_agent.redisx import shared_notices
    from sqlalchemy import update

    run_id, _approval_id = await _start_guarded_run(client)
    await _wait_suspended(client, run_id)
    async with get_sessionmaker()() as session:
        await session.execute(update(Approval).values(status="expired"))
        await session.commit()

    approvals = OnlineApprovals(get_sessionmaker(), shared_notices(), UUID(run_id))
    sync = _awaiting_sync(get_sessionmaker(), UUID(run_id))
    cli_approval = str(uuid4())
    assert await approvals.check(approval_id=cli_approval, tool_name="Bash", args={}) == "pending"
    await sync()
    assert (await client.get(f"/v1/runs/{run_id}")).json()["awaiting_user"] is True

    waiting = asyncio.create_task(approvals.wait(cli_approval))
    await asyncio.sleep(0.2)
    decided = await client.post(
        f"/v1/runs/{run_id}/approvals/{cli_approval}", json={"decision": "approved"}
    )
    assert decided.status_code == 200, decided.text
    assert await asyncio.wait_for(waiting, 5) == "approved"
    await sync()
    assert (await client.get(f"/v1/runs/{run_id}")).json()["awaiting_user"] is False


async def test_a_very_long_tool_name_still_registers(
    client: httpx.AsyncClient, redis: aioredis.Redis
) -> None:
    from atlas_agent.approval import RunApprovalGate
    from atlas_agent.db.models import Approval
    from atlas_agent.repositories.approval import _TOOL_NAME_MAX

    run_id, _ = await _start_guarded_run(client)

    long_name = "`" + " && ".join(f"cat /workspace/file-{i}.txt" for i in range(20)) + "`"
    assert len(long_name) > _TOOL_NAME_MAX, "这条测试的前提是名字真的超长"

    gate = RunApprovalGate(get_sessionmaker(), UUID(run_id))
    approval_id = str(uuid4())
    state = await gate.check(approval_id=approval_id, tool_name=long_name, args={"x": 1})

    assert state == "pending", f"长工具名没能登记，退化成了 {state!r}"

    async with get_sessionmaker()() as session:
        row = await fetch_one(session, Approval, Approval.approval_uuid == UUID(approval_id))
        assert row is not None, "approval 没落库 —— 事务回滚了"
        assert len(row.tool_name) <= _TOOL_NAME_MAX
        assert row.tool_name.startswith("`cat /workspace/file-0.txt")


async def test_cancelling_a_suspended_run_expires_its_approvals(client: httpx.AsyncClient) -> None:
    from atlas_agent.db.models import Approval

    run_id, approval_id = await _start_guarded_run(client)
    await _wait_suspended(client, run_id)

    assert (await client.post(f"/v1/runs/{run_id}/cancel")).status_code == 200
    assert (await client.get(f"/v1/runs/{run_id}")).json()["status"] == "cancelled"
    assert (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"] == []
    async with get_sessionmaker()() as session:
        row = await fetch_one(session, Approval, Approval.approval_uuid == UUID(approval_id))
        assert row is not None and row.status == "expired", row.status if row else None

    late = await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json=APPROVE)
    assert late.status_code == 409, late.text


async def test_stopping_just_as_it_suspends_still_cancels(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    persist = SegmentExecution._persist

    async def stopped_meanwhile(self: SegmentExecution, *, run_id: UUID, **rest: Any) -> None:
        await persist(self, run_id=run_id, **rest)
        await EventRelay(shared_events_redis()).request_cancel(run_id)

    monkeypatch.setattr(SegmentExecution, "_persist", stopped_meanwhile)
    run_id = await _open_guarded_run(client)
    assert (await wait_for_status(client, run_id))["status"] == "cancelled"
    assert (await client.get(f"/v1/runs/{run_id}/approvals")).json()["data"] == []


async def _recover(executor: Any) -> None:
    await executor.recovery.execute(
        JobContext(job_name="test", fired_at=datetime.now(UTC)), NoParams()
    )


async def test_what_was_decided_is_still_known_after_a_reload(client: httpx.AsyncClient) -> None:
    run_id, approval_id = await _start_guarded_run(client)
    url = f"/v1/runs/{run_id}/decisions"
    assert (await client.get(url)).json()["data"] == []
    done = await client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json=APPROVE)
    assert done.status_code == 200, done.text
    await wait_for_status(client, run_id)
    assert (await client.get(url)).json()["data"] == [
        {"approval_id": approval_id, "decision": "approved", "approval_mode": "auto"}
    ]
    stranger = {"X-Uid": str(uuid4())}
    assert (await client.get(url, headers=stranger)).status_code in (401, 403, 404)
