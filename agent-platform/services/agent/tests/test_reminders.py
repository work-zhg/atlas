from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import mock_pg
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.bots import MessageClient
from atlas_agent.db.models import Agent, AgentBot, Approval, AppUser, Reminder, Run, Thread
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.redisx import shared_redis
from atlas_agent.reminders import (
    ReminderCleanupJob,
    ReminderDelivery,
    ReminderFinder,
    RemindersJob,
    Viewing,
)
from atlas_agent.reminders.viewing import viewed_key
from atlas_agent.settings import get_settings
from atlas_base import utcnow
from atlas_jobs import NoParams
from atlas_tenancy import TenantScope
from httpx import ASGITransport
from sqlalchemy import update

from tests.fake_uc import AS_USER, TEST_TENANT, TEST_USER

WEB = "https://atlas.example.com/atlas-ui"


class FakeMessage:
    def __init__(self) -> None:
        self.status: dict[str, str] = {}
        self.sent: dict[str, dict[str, Any]] = {}
        self.answer = 202

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-caller-app"] == "atlas"
        assert request.headers["x-tenant-id"] == TEST_TENANT
        body = json.loads(request.content)
        if request.url.path == "/v1/bots/batch":
            found = [{"id": i, "status": self.status[i]} for i in body["ids"] if i in self.status]
            return httpx.Response(200, json=found)
        assert (request.method, request.url.path) == ("POST", "/v1/notices")
        if self.answer != 202:
            return httpx.Response(self.answer, json={"code": "X", "message": "不行"})
        for n in body["notices"]:
            self.sent[n["id"]] = n
        return httpx.Response(202, json={"accepted": 1})

    @property
    def titles(self) -> list[str]:
        return [n["title"] for n in self.sent.values()]


class World:
    def __init__(self, fake: FakeMessage) -> None:
        self.message = fake
        self.app = create_app()
        self.http = httpx.AsyncClient(
            transport=ASGITransport(app=self.app), base_url="http://test", headers=AS_USER
        )
        self.agent = uuid4()
        self.config = self.app.state.runtime_config
        sessions, settings = get_sessionmaker(), get_settings()
        self.job = RemindersJob(
            sessions,
            ReminderFinder(sessions, settings),
            ReminderDelivery(sessions, settings, self.config, Viewing(shared_redis())),
        )

    async def add(self, *rows: Any) -> None:
        async with get_sessionmaker()() as session:
            session.add_all(rows)
            await session.commit()

    async def add_agent(self, agent: UUID, name: str) -> None:
        await self.add(
            Agent(
                agent_uuid=agent,
                slug=f"a-{agent.hex[:8]}",
                name=name,
                status="enabled",
                created_by_uuid=UUID(TEST_USER),
            )
        )

    async def add_bot(self, agent: UUID, status: str = "ready") -> str:
        bot = uuid4()
        await self.add(
            AgentBot(
                bot_uuid=bot,
                agent_uuid=agent,
                channel="dingtalk",
                created_by_uuid=UUID(TEST_USER),
            )
        )
        self.message.status[str(bot)] = status
        return str(bot)

    async def thread(self, title: str = "整理昨天的报错", **kw: Any) -> UUID:
        key = uuid4()
        values = {
            "thread_uuid": key,
            "agent_uuid": self.agent,
            "title": title,
            "title_source": "generated",
            "workspace_dir": "w",
            "created_by_uuid": UUID(TEST_USER),
            "owner_uuid": UUID(TEST_USER),
            **kw,
        }
        await self.add(Thread(**values))
        return key

    async def run(
        self, thread: UUID, status: str, *, minutes: float = 6, ago_s: float = 90, **kw: Any
    ) -> UUID:
        key, now = uuid4(), utcnow()
        ended: datetime | None = now - timedelta(seconds=ago_s)
        if status in ("queued", "running", "suspended"):
            ended = None
        await self.add(
            Run(
                run_uuid=key,
                thread_uuid=thread,
                agent_version_uuid=uuid4(),
                status=status,
                started_at=(ended or now) - timedelta(minutes=minutes),
                finished_at=ended,
                **kw,
            )
        )
        return key

    async def ask(self, run: UUID, *, ago_s: float = 90, **kw: Any) -> UUID:
        key = uuid4()
        values = {
            "approval_uuid": key,
            "run_uuid": run,
            "tool_name": "send_message",
            "args": {},
            "kind": "tool",
            "status": "pending",
            "reason": "申请发送一条消息到值班群",
            "created_at": utcnow() - timedelta(seconds=ago_s),
            **kw,
        }
        await self.add(Approval(**values))
        return key

    async def tick(self) -> None:
        with TenantScope.isolated():
            await self.job.execute(None, NoParams())  # type: ignore[arg-type]

    @property
    def outcomes(self) -> list[tuple[str, str | None]]:
        return [(r["status"], r["reason"]) for r in mock_pg.rows(Reminder)]


@pytest.fixture
async def world(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[World]:
    fake = FakeMessage()
    monkeypatch.setattr(MessageClient, "default_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(get_settings(), "message_url", "http://message.test")
    monkeypatch.setattr(get_settings(), "web_base_url", WEB)
    w = World(fake)
    await w.add_agent(w.agent, "日志助手")
    yield w
    await w.http.aclose()


async def test_waiting_for_approval_is_told_once(world: World) -> None:
    bot = await world.add_bot(world.agent)
    thread = await world.thread()
    await world.ask(await world.run(thread, "suspended"))
    await world.tick()
    await world.tick()
    [notice] = world.message.sent.values()
    assert (notice["bot_id"], notice["to"]) == (bot, [TEST_USER])
    assert notice["title"] == "待批准：整理昨天的报错"
    assert notice["text"] == "智能体「日志助手」：申请发送一条消息到值班群"
    assert notice["button"] == {"text": "去批准", "url": f"{WEB}/chat/{thread}"}


async def test_handled_or_recent_waits_are_quiet(world: World) -> None:
    await world.add_bot(world.agent)
    thread = await world.thread()
    run = await world.run(thread, "suspended")
    await world.ask(run, status="approved")
    await world.ask(run, ago_s=20)
    await world.tick()
    assert world.outcomes == []


async def test_question_and_several_waits_become_one(world: World) -> None:
    await world.add_bot(world.agent)
    run = await world.run(await world.thread(), "suspended")
    asked = {"questions": [{"question": "查哪几天的日志？", "options": []}]}
    await world.ask(run, kind="question", args=asked, reason=None)
    await world.ask(run)
    await world.tick()
    [notice] = world.message.sent.values()
    assert notice["title"] == "待回答：整理昨天的报错"
    assert "查哪几天的日志？" in notice["text"]
    assert "共 2 项待处理" in notice["text"]
    assert sorted(world.outcomes, key=str) == [("sent", None), ("skipped", "merged")]


async def test_subagent_waits_for_the_outer_conversation(world: World) -> None:
    await world.add_bot(world.agent)
    outer = await world.thread()
    root = await world.run(outer, "suspended")
    inner = await world.thread("子任务", parent_thread_uuid=outer, root_thread_uuid=outer)
    child = await world.run(inner, "suspended", parent_run_uuid=root, root_run_uuid=root, depth=1)
    await world.ask(child)
    await world.tick()
    [notice] = world.message.sent.values()
    assert notice["title"] == "待批准：整理昨天的报错"
    assert notice["button"]["url"].endswith(f"/chat/{outer}")


async def test_long_runs_tell_how_they_ended(world: World) -> None:
    await world.add_bot(world.agent)
    await world.run(await world.thread("导出上月订单"), "succeeded")
    await world.run(await world.thread("汇总报销单"), "failed", minutes=125)
    await world.tick()
    assert world.message.titles == ["已完成：导出上月订单", "未完成：汇总报销单"]
    texts = [n["text"] for n in world.message.sent.values()]
    assert "用时 6 分钟" in texts[0]
    assert "用时 2 小时 5 分钟" in texts[1]
    buttons = [n["button"]["text"] for n in world.message.sent.values()]
    assert buttons == ["查看", "查看原因"]


@pytest.mark.parametrize(
    ("status", "run", "thread"),
    [
        ("succeeded", {"minutes": 2}, {}),
        ("succeeded", {"ago_s": 20}, {}),
        ("cancelled", {}, {}),
        ("succeeded", {}, {"source_app": "teamflow"}),
        ("succeeded", {}, {"source_app": "message"}),
        ("succeeded", {"parent_run_uuid": uuid4(), "depth": 1}, {}),
        ("succeeded", {}, {"parent_thread_uuid": uuid4()}),
        ("succeeded", {}, {"status": "archived"}),
        ("succeeded", {}, {"status": "preview"}),
    ],
)
async def test_what_is_never_told(
    world: World, status: str, run: dict[str, Any], thread: dict[str, Any]
) -> None:
    await world.add_bot(world.agent)
    await world.run(await world.thread(**thread), status, **run)
    await world.tick()
    assert (world.outcomes, world.message.sent) == ([], {})


async def test_scheduled_conversations_have_their_own_notices(world: World) -> None:
    await world.add_bot(world.agent)
    thread = await world.thread(scheduled_task_uuid=uuid4())
    await world.run(thread, "succeeded")
    await world.ask(await world.run(thread, "suspended"))
    await world.tick()
    assert world.outcomes == []


async def test_whoever_is_watching_is_left_alone(world: World) -> None:
    await world.add_bot(world.agent)
    thread = await world.thread()
    await world.run(thread, "succeeded")
    r = await world.http.put(f"/v1/threads/{thread}/viewed")
    assert r.status_code == 204
    await world.tick()
    assert (world.outcomes, world.message.sent) == ([("skipped", "seen")], {})


async def test_looking_before_the_end_does_not_count(world: World) -> None:
    await world.add_bot(world.agent)
    thread = await world.thread()
    earlier = utcnow() - timedelta(minutes=4)
    await shared_redis().set(viewed_key(thread, UUID(TEST_USER)), str(earlier.timestamp()))
    await world.run(thread, "succeeded")
    await world.tick()
    assert world.message.titles == ["已完成：整理昨天的报错"]


async def test_default_agent_bot_steps_in(world: World) -> None:
    default = uuid4()
    await world.add_agent(default, "通用助手")
    spare = await world.add_bot(default)
    await world.config.config.register()
    await world.config.set_default_agent(str(default), by=TEST_USER)
    await world.add_bot(world.agent, "disabled")
    await world.run(await world.thread(), "succeeded")
    await world.tick()
    [notice] = world.message.sent.values()
    assert notice["bot_id"] == spare
    assert "日志助手" in notice["text"]


async def test_no_bot_is_recorded(world: World) -> None:
    await world.run(await world.thread(), "succeeded")
    await world.tick()
    assert world.outcomes == [("skipped", "no_bot")]


async def test_each_kind_can_be_turned_off(world: World) -> None:
    await world.add_bot(world.agent)
    url = "/v1/notifications/settings"
    assert (await world.http.get(url)).json() == {
        "waiting": True,
        "ended": True,
        "default_channels": None,
        "quiet_hours": None,
        "enabled": True,
    }
    for ended in (True, False):
        r = await world.http.put(url, json={"waiting": True, "ended": ended})
        assert r.status_code == 200, r.text
    assert (await world.http.get(url)).json()["ended"] is False
    await world.run(await world.thread(), "succeeded")
    await world.ask(await world.run(await world.thread("要批准的"), "suspended"))
    await world.tick()
    assert world.message.titles == ["待批准：要批准的"]


async def test_quiet_hours_put_reminders_off(world: World) -> None:
    await world.add_bot(world.agent)
    url = "/v1/notifications/settings"
    quiet = {"start": "00:00", "end": "23:59"}
    r = await world.http.put(url, json={"waiting": True, "ended": True, "quiet_hours": quiet})
    assert r.json()["quiet_hours"] == quiet
    await world.run(await world.thread(), "succeeded")
    await world.tick()
    assert (world.message.titles, world.outcomes) == ([], [("pending", None)])
    [row] = mock_pg.rows(Reminder)
    assert row["next_at"] > utcnow()


async def test_message_service_down_is_retried_then_dropped(world: World) -> None:
    await world.add_bot(world.agent)
    await world.run(await world.thread(), "succeeded")
    world.message.answer = 503
    await world.tick()
    [row] = mock_pg.rows(Reminder)
    assert (row["status"], row["attempts"], row["lease_until"]) == ("pending", 1, None)

    async def again(**values: Any) -> None:
        async with get_sessionmaker()() as session:
            await session.execute(
                update(Reminder).values(next_at=utcnow() - timedelta(seconds=1), **values)
            )
            await session.commit()
        await world.tick()

    await again(created_at=utcnow() - timedelta(days=2))
    assert world.outcomes == [("skipped", "expired")]
    await again(created_at=utcnow(), status="pending", reason=None)
    world.message.answer = 202
    await again()
    assert world.outcomes == [("sent", None)]


async def test_refused_is_not_repeated(world: World) -> None:
    await world.add_bot(world.agent)
    await world.run(await world.thread(), "succeeded")
    world.message.answer = 422
    await world.tick()
    assert world.outcomes == [("skipped", "refused")]


async def test_old_rows_are_cleaned(world: World) -> None:
    await world.run(await world.thread(), "succeeded")
    await world.tick()
    async with get_sessionmaker()() as session:
        await session.execute(update(Reminder).values(created_at=utcnow() - timedelta(days=8)))
        await session.commit()
    await ReminderCleanupJob(get_sessionmaker()).execute(None, NoParams())  # type: ignore[arg-type]
    assert world.outcomes == []


async def test_told_in_the_language_of_the_person(world: World) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(
            update(AppUser).where(AppUser.user_uuid == UUID(TEST_USER)).values(locale="en-US")
        )
        await session.commit()
    await world.add_bot(world.agent)
    thread = await world.thread("Fix the login page")
    await world.ask(await world.run(thread, "suspended"), reason=None)
    await world.run(await world.thread("Weekly report"), "succeeded", minutes=72)
    await world.tick()
    told = {n["title"]: n for n in world.message.sent.values()}
    assert set(told) == {"Waiting for your approval: Fix the login page", "Done: Weekly report"}
    first = told["Waiting for your approval: Fix the login page"]
    assert first["text"] == "Agent “日志助手”: wants to use send_message"
    assert first["button"]["text"] == "Review"
    assert told["Done: Weekly report"]["text"].endswith("took 1 h 12 min")
