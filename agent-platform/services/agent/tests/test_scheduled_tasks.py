from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import mock_pg
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.bots import MessageClient
from atlas_agent.db.models import (
    AgentBot,
    Device,
    Notification,
    NotificationDelivery,
    ReminderSetting,
    Run,
    RunEvent,
    ScheduledTask,
    TaskFire,
    Thread,
    ToldBefore,
)
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.device.gateway import DeviceGateway, GatewayUnavailable
from atlas_agent.executor.compose import build_executor
from atlas_agent.notifications import NotificationCleanupJob, NotificationJob, NotificationSender
from atlas_agent.schedules.conversation import TaskConversations
from atlas_agent.schedules.due import DueTasks
from atlas_agent.schedules.following import FireFollower
from atlas_agent.schedules.jobs import ScheduleCleanupJob, SchedulesJob
from atlas_agent.schedules.starting import FireStarter
from atlas_agent.settings import get_settings
from atlas_base import utcnow
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION, NOTIFY_ME, PROPOSE_TASK
from atlas_jobs import NoParams
from atlas_tenancy import TenantScope
from httpx import ASGITransport
from sqlalchemy import update

from tests.fake_uc import AS_USER, TEST_TENANT, TEST_USER, FakeUC
from tests.fakes import Chunk, TurnModel, raising_model, results_of, says, tool_call_chunk

WEB = "https://atlas.example.com/atlas-ui"
ME = UUID(TEST_USER)
EVERY_15 = {"kind": "interval", "minutes": 15}
QUESTION = {
    "questions": [
        {"question": "发吗？", "header": "回复", "options": [{"label": "发送"}, {"label": "不发"}]}
    ]
}


class FakeMessage:
    def __init__(self) -> None:
        self.ready: set[str] = set()
        self.sent: dict[str, dict[str, Any]] = {}
        self.told: dict[str, dict[str, Any]] = {}
        self.answer = 202

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-tenant-id"] == TEST_TENANT
        body = json.loads(request.content)
        match request.url.path:
            case "/v1/bots/batch":
                live = [{"id": i, "status": "ready"} for i in body["ids"] if i in self.ready]
                return httpx.Response(200, json=live)
            case "/v1/notices/batch":
                found = [{"id": i, **self.told.get(i, {"status": "sent"})} for i in body["ids"]]
                return httpx.Response(200, json=found)
        assert request.url.path == "/v1/notices"
        if self.answer != 202:
            return httpx.Response(self.answer, json={"code": "X", "message": "没绑定账号"})
        for n in body["notices"]:
            self.sent[n["id"]] = n
        return httpx.Response(202, json={"accepted": 1})

    @property
    def titles(self) -> list[str]:
        return [n["title"] for n in self.sent.values()]


def notifies(title: str, key: str = "", call: str = "c1") -> list[Chunk]:
    args = {"title": title, "body": f"{title}的正文", "key": key or title}
    return [tool_call_chunk(NOTIFY_ME, json.dumps(args), call)]


class World:
    def __init__(self, scripts: list[Any], fake: FakeMessage, model: Any = None) -> None:
        self.message = fake
        self.model = model or TurnModel(scripts=scripts)
        self.app = create_app()
        settings, sessions = get_settings(), get_sessionmaker()
        self.app.state.executor = build_executor(
            sessions, settings, model_builder=lambda *_a, **_k: self.model
        )
        conversations = TaskConversations(
            settings, self.app.state.uc, self.app.state.executor, None
        )
        self.starter = FireStarter(sessions, conversations)
        self.schedules = SchedulesJob(DueTasks(sessions), self.starter, FireFollower(sessions))
        self.sending = NotificationJob(
            sessions, NotificationSender(sessions, settings, self.app.state.runtime_config)
        )
        self.http = httpx.AsyncClient(
            transport=ASGITransport(app=self.app), base_url="http://test", headers=AS_USER
        )
        self.agent = ""

    async def setup(self, **spec: Any) -> World:
        body = {"system_prompt": "p", "model": {"model": "claude-opus-5"}, **spec}
        r = await self.http.post(
            "/v1/agents", json={"slug": "helper", "name": "助手", "spec": body}
        )
        assert r.status_code == 201, r.text
        self.agent = r.json()["id"]
        r = await self.http.post(f"/v1/agents/{self.agent}/status", json={"status": "enabled"})
        assert r.status_code == 200, r.text
        return self

    def form(self, **kw: Any) -> dict[str, Any]:
        base = {
            "name": "每日简报",
            "agent_id": self.agent,
            "instructions": "整理一份简报",
            "time": EVERY_15,
        }
        return {**base, **kw}

    async def call(self, method: str, path: str = "", ok: int = 200, **kw: Any) -> Any:
        r = await self.http.request(method, f"/v1/scheduled-tasks{path}", **kw)
        assert r.status_code == ok, r.text
        return r.json() if r.content else None

    async def task(self, **kw: Any) -> str:
        return (await self.call("POST", ok=201, json=self.form(**kw)))["id"]

    async def bot(self) -> str:
        bot = uuid4()
        row = AgentBot(
            bot_uuid=bot, agent_uuid=UUID(self.agent), channel="dingtalk", created_by_uuid=ME
        )
        await add(row)
        self.message.ready.add(str(bot))
        return str(bot)

    async def tick(self) -> None:
        with TenantScope.isolated():
            await self.schedules.execute(None, NoParams())  # type: ignore[arg-type]

    async def due(self, task: str, ago: timedelta = timedelta(seconds=1)) -> None:
        async with get_sessionmaker()() as session:
            await session.execute(
                update(ScheduledTask)
                .where(ScheduledTask.task_uuid == UUID(task))
                .values(next_at=utcnow() - ago)
            )
            await session.commit()

    async def until(self, status: str, count: int = 1) -> dict[str, Any]:
        async with asyncio.timeout(20):
            while True:
                await self.tick()
                found = [f for f in mock_pg.rows(TaskFire) if f["status"] == status]
                if len(found) >= count:
                    return found[-1]
                await asyncio.sleep(0.03)

    async def fire(self, task: str, status: str = "done", count: int = 1) -> dict[str, Any]:
        await self.due(task)
        return await self.until(status, count)

    async def send(self) -> None:
        async with get_sessionmaker()() as session:
            await session.execute(
                update(NotificationDelivery)
                .where(NotificationDelivery.next_at.is_not(None))
                .values(next_at=utcnow() - timedelta(seconds=1))
            )
            await session.commit()
        with TenantScope.isolated():
            await self.sending.execute(None, NoParams())  # type: ignore[arg-type]

    async def notes(self, **params: Any) -> list[dict[str, Any]]:
        r = await self.http.get("/v1/notifications", params=params)
        assert r.status_code == 200, r.text
        return r.json()["data"]


async def add(*rows: Any) -> None:
    async with get_sessionmaker()() as session:
        session.add_all(rows)
        await session.commit()


def fires() -> list[tuple[str, str | None]]:
    return [(f["status"], f["reason"]) for f in mock_pg.rows(TaskFire)]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeMessage:
    fake = FakeMessage()
    monkeypatch.setattr(MessageClient, "default_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(get_settings(), "message_url", "http://message.test")
    monkeypatch.setattr(get_settings(), "web_base_url", WEB)
    return fake


@pytest.fixture
async def make(fake: FakeMessage) -> AsyncIterator[Callable[..., World]]:
    worlds: list[World] = []

    def build(*scripts: Any, model: Any = None) -> World:
        worlds.append(World(list(scripts), fake, model))
        return worlds[-1]

    yield build
    for w in worlds:
        await w.app.state.executor.shutdown()
        await w.http.aclose()


async def test_a_task_is_kept_as_it_was_filled_in(make: Callable[..., World]) -> None:
    w = await make().setup()
    draft = str(uuid4())
    form = w.form(id=draft, notice={"channels": ["dingtalk"], "every_run": True})
    made = await w.call("POST", ok=201, json=form)
    assert (made["id"], made["enabled"], made["timezone"]) == (draft, True, "Asia/Shanghai")
    assert made["workspace_dir"] == "定时任务/每日简报"
    assert made["agent"]["name"] == "助手"
    assert made["notice"] == {"channels": ["dingtalk"], "on_failed": True, "every_run": True}
    assert (made["last"], made["paused_because"]) == (None, None)
    again = await w.call("POST", ok=201, json=form)
    assert (again["id"], len(mock_pg.rows(ScheduledTask))) == (draft, 1), "同一份草稿只建一个"
    other = await w.call("POST", ok=201, json=w.form(enabled=False))
    assert other["workspace_dir"] == "定时任务/每日简报 2"
    assert (other["enabled"], other["next_at"], other["paused_because"]) == (False, None, "owner")


async def test_renaming_keeps_the_folder_and_the_next_run(make: Callable[..., World]) -> None:
    w = await make().setup()
    made = await w.call("POST", ok=201, json=w.form())
    path = f"/{made['id']}"
    renamed = await w.call("PUT", path, json=w.form(name="晨报"))
    assert (renamed["name"], renamed["workspace_dir"]) == ("晨报", "定时任务/每日简报")
    assert renamed["next_at"] == made["next_at"]
    moved = await w.call(
        "PUT", path, json=w.form(time={"kind": "calendar", "at": ["08:30"], "day_of_month": 1})
    )
    assert moved["next_at"] != made["next_at"]
    assert (await w.call("POST", f"{path}/pause"))["next_at"] is None
    paused = await w.call("PUT", path, json=w.form())
    assert (paused["enabled"], paused["next_at"]) == (False, None), "改设置不会自己启用"
    assert (await w.call("POST", f"{path}/enable"))["next_at"] is not None


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"time": {"kind": "interval", "minutes": 3}}, 400, "INVALID_TASK_TIME"),
        ({"time": {"kind": "once", "at": "2020-01-01T09:00"}}, 400, "INVALID_TASK_TIME"),
        ({"time": {"kind": "cron", "expression": "每天早上九点"}}, 422, None),
        ({"time": {"kind": "cron", "expression": "0 9 * * * *"}}, 400, "INVALID_TASK_TIME"),
        ({"agent_id": str(uuid4())}, 404, "NOT_FOUND"),
        ({"name": "  "}, 422, None),
        ({"timezone": "Mars/Base"}, 422, None),
        ({"approval_mode": "plan"}, 400, "INVALID_APPROVAL_MODE"),
    ],
)
async def test_what_cannot_be_saved(
    make: Callable[..., World], change: dict[str, Any], status: int, code: str | None
) -> None:
    w = await make().setup(approval={"default_mode": "auto", "allowed_modes": ["auto"]})
    r = await w.http.post("/v1/scheduled-tasks", json=w.form(**change))
    assert r.status_code == status, r.text
    if code is not None:
        assert r.json()["code"] == code
    assert mock_pg.rows(ScheduledTask) == []


async def test_only_so_many_can_be_on(
    make: Callable[..., World], monkeypatch: pytest.MonkeyPatch
) -> None:
    w = await make().setup()
    monkeypatch.setattr(get_settings(), "schedule_max_enabled_per_user", 1)
    first = await w.task()
    refused = await w.call("POST", ok=409, json=w.form(name="另一个"))
    assert refused["code"] == "TOO_MANY_TASKS"
    second = await w.task(name="另一个", enabled=False)
    assert (await w.call("POST", f"/{second}/enable", ok=409))["code"] == "TOO_MANY_TASKS"
    await w.call("POST", f"/{first}/enable")
    await w.call("POST", f"/{first}/pause")
    await w.call("POST", f"/{second}/enable")


async def test_nobody_else_sees_my_tasks(
    make: Callable[..., World], fake_user_center: FakeUC
) -> None:
    w = await make().setup()
    task = await w.task()
    other = {"X-Uid": fake_user_center.add("other", ["agent:use"])}
    assert (await w.call("GET", headers=other))["total"] == 0
    for method, path in (
        ("GET", ""),
        ("DELETE", ""),
        ("POST", "/enable"),
        ("POST", "/pause"),
        ("POST", "/copy"),
        ("POST", "/run"),
        ("GET", "/fires"),
        ("GET", "/notifications"),
    ):
        await w.call(method, f"/{task}{path}", ok=404, headers=other)
    await w.call("PUT", f"/{task}", ok=404, headers=other, json=w.form())


async def test_the_next_times_are_shown_before_saving(make: Callable[..., World]) -> None:
    w = await make().setup()
    shown = await w.call("POST", "/preview", json={"time": EVERY_15})
    assert (len(shown["next"]), shown["timezone"], shown["wrong"]) == (5, "Asia/Shanghai", None)
    wrong = await w.call("POST", "/preview", json={"time": {"kind": "interval", "minutes": 1}})
    assert (wrong["next"], wrong["wrong"]) == ([], "最短每 5 分钟运行一次")


async def test_templates_speak_my_language(make: Callable[..., World]) -> None:
    w = await make().setup()
    here = await w.call("GET", "/templates")
    assert [t["id"] for t in here][:2] == ["boss-notify", "boss-draft"]
    assert here[0]["name"] == "新消息提醒"
    assert [t["id"] for t in here if t["acts_for_me"]] == ["boss-reply"]
    there = await w.call("GET", "/templates", headers={"Accept-Language": "en-US"})
    assert there[0]["name"] == "New message alerts"


async def test_due_task_opens_a_conversation_and_tells_what_it_found(
    make: Callable[..., World],
) -> None:
    w = await make(
        notifies("张三有新消息", "张三@14:21"),
        notifies("李四有新消息", "李四@14:26", "c2"),
        [says("两个会话有未读，都已通知你。")],
    ).setup()
    await w.bot()
    task = await w.task(notice={"channels": ["dingtalk"]})
    fire = await w.fire(task)

    [thread] = mock_pg.rows(Thread)
    assert thread["thread_uuid"] == fire["thread_uuid"]
    assert (thread["scheduled_task_uuid"], thread["status"]) == (UUID(task), "active")
    assert thread["title"].startswith("每日简报 · ")
    assert thread["workspace_dir"] == "定时任务/每日简报"
    assert (thread["created_by_uuid"], thread["source_app"]) == (ME, None)
    opened = (await w.http.get(f"/v1/threads/{thread['thread_uuid']}")).json()
    assert opened["scheduled_task"] == {"id": task, "name": "每日简报"}
    listed = await w.http.get("/v1/threads", params={"origin": "direct"})
    assert listed.json()["data"] == [], "定时运行的对话不进最近对话"

    [note] = await w.notes()
    assert (note["kind"], note["title"], note["read"]) == ("result", "每日简报", False)
    assert [i["title"] for i in note["items"]] == ["张三有新消息", "李四有新消息"]
    await w.send()
    [sent] = w.message.sent.values()
    assert (sent["title"], sent["to"]) == ("每日简报", [TEST_USER])
    assert "**张三有新消息**" in sent["text"] and "李四有新消息的正文" in sent["text"]
    assert sent["button"]["url"] == f"{WEB}/chat/{thread['thread_uuid']}"
    await w.send()
    [note] = await w.notes()
    assert note["deliveries"] == [
        {"channel": "dingtalk", "status": "delivered", "reason": None, "problem": None}
    ]

    shown = await w.call("GET", f"/{task}")
    assert (shown["last"]["status"], shown["last"]["notified"]) == ("done", 2)
    assert shown["last"]["said"] == "两个会话有未读，都已通知你。"
    assert shown["next_at"] is not None
    history = await w.call("GET", f"/{task}/notifications")
    assert history["total"] == 1


async def test_the_same_thing_is_told_once(make: Callable[..., World]) -> None:
    w = await make(
        notifies("张三有新消息", "张三@14:21"),
        [says("已通知。")],
        notifies("张三有新消息", "张三@14:21"),
        [says("没有新的。")],
    ).setup()
    task = await w.task()
    await w.fire(task)
    await w.fire(task, count=2)
    assert len(await w.notes()) == 1
    assert [f["notified"] for f in mock_pg.rows(TaskFire)] == [1, 0]
    assert len(mock_pg.rows(ToldBefore)) == 1
    quiet = await w.call("GET", f"/{task}/fires", params={"show": "notified"})
    assert quiet["total"] == 1


async def test_every_run_sends_a_summary_only_when_asked(make: Callable[..., World]) -> None:
    w = await make([says("昨天一切正常。")], [says("昨天一切正常。")]).setup()
    await w.fire(await w.task())
    assert await w.notes() == []
    await w.fire(await w.task(name="日报", notice={"every_run": True}), count=2)
    [note] = await w.notes()
    assert note["items"] == [{"title": "本次运行的结果", "body": "昨天一切正常。", "key": ""}]


async def test_missed_times_become_one_run(make: Callable[..., World]) -> None:
    w = await make([says("好")]).setup()
    task = await w.task()
    await w.due(task, timedelta(hours=1))
    fire = await w.until("done")
    assert (len(mock_pg.rows(TaskFire)), fire["merged"]) == (1, 4)
    assert mock_pg.rows(ScheduledTask)[0]["next_at"] > utcnow()


async def test_once_is_paused_after_it_runs(make: Callable[..., World]) -> None:
    w = await make([says("好")]).setup()
    soon = (utcnow() + timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M")
    task = await w.task(time={"kind": "once", "at": soon})
    await add_time(task, {"kind": "once", "at": "2026-01-01T09:00"})
    await w.fire(task)
    shown = await w.call("GET", f"/{task}")
    assert (shown["enabled"], shown["paused_because"]) == (False, "once_done")
    assert (await w.call("POST", f"/{task}/enable", ok=400))["code"] == "INVALID_TASK_TIME"


async def add_time(task: str, rule: dict[str, Any]) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(
            update(ScheduledTask)
            .where(ScheduledTask.task_uuid == UUID(task))
            .values(time_rule=rule)
        )
        await session.commit()


async def test_waiting_run_is_told_then_settled_and_blocks_the_next(
    make: Callable[..., World],
) -> None:
    w = await make(
        [tool_call_chunk(ASK_USER_QUESTION, json.dumps(QUESTION), "q1")], [says("好，不发。")]
    ).setup(tool_names=[ASK_USER_QUESTION])
    task = await w.task()
    fire = await w.fire(task, "waiting")
    [note] = await w.notes()
    assert (note["kind"], note["items"][0]["title"]) == ("waiting", "待回答")
    assert "发吗？" in note["items"][0]["body"]
    unread = await w.http.get("/v1/notifications/unread")
    assert unread.json() == {"unread": 1, "tasks_waiting": 1}
    found = await w.call("GET", params={"state": "attention"})
    assert [t["last"]["status"] for t in found["data"]] == ["waiting"]
    refused = await w.call("POST", f"/{task}/run", ok=409)
    assert (refused["code"], refused["message"]) == (
        "TASK_STILL_RUNNING",
        "上一次运行还在等你处理",
    )

    await w.fire(task, "skipped")
    assert fires()[-1] == ("skipped", "waiting")
    assert (await w.call("GET", f"/{task}"))["last"]["status"] == "waiting", "没完的那次在前"
    assert len(await w.notes()) == 1, "一直在等，不重复通知"

    pending = (await w.http.get(f"/v1/runs/{fire['run_uuid']}/approvals")).json()["data"]
    r = await w.http.post(
        f"/v1/runs/{fire['run_uuid']}/approvals/{pending[0]['id']}",
        json={"decision": "approved", "answers": [{"selected": ["不发"]}]},
    )
    assert r.status_code < 300, r.text
    await w.until("done")
    [note] = await w.notes()
    assert note["settled_at"] is not None
    assert (await w.http.get("/v1/notifications/unread")).json()["tasks_waiting"] == 0


async def test_failure_is_told_once_until_it_recovers(make: Callable[..., World]) -> None:
    w = await make(model=raising_model(RuntimeError("额度用完"))).setup()
    task = await w.task()
    await w.fire(task, "failed")
    await w.fire(task, "failed", 2)
    [note] = await w.notes()
    assert (note["kind"], note["items"][0]["title"]) == ("failed", "运行失败")
    assert note["items"][0]["body"]
    assert (await w.call("GET", params={"state": "attention"}))["total"] == 1
    w.model = TurnModel(scripts=[[says("好了")]])
    await w.fire(task)
    [note] = await w.notes()
    assert note["settled_at"] is not None
    assert mock_pg.rows(ScheduledTask)[0]["failed_notice_uuid"] is None


async def test_failures_can_be_kept_quiet(make: Callable[..., World]) -> None:
    w = await make(model=raising_model(RuntimeError("x"))).setup()
    await w.fire(await w.task(notice={"on_failed": False}), "failed")
    assert await w.notes() == []


async def test_archived_agent_pauses_the_task(make: Callable[..., World]) -> None:
    w = await make().setup()
    task = await w.task()
    await w.http.post(f"/v1/agents/{w.agent}/status", json={"status": "archived"})
    await w.fire(task, "not_started")
    shown = await w.call("GET", f"/{task}")
    assert (shown["enabled"], shown["paused_because"]) == (False, "agent_gone")
    [note] = await w.notes()
    assert (note["kind"], note["thread_id"], note["link"]) == ("paused", None, f"/tasks/{task}")
    assert (await w.call("GET", params={"state": "attention"}))["total"] == 1
    assert mock_pg.rows(Thread) == []


async def test_choices_the_agent_no_longer_offers(make: Callable[..., World]) -> None:
    w = await make().setup(approval={"default_mode": "auto", "allowed_modes": ["auto"]})
    task = await w.task()
    async with get_sessionmaker()() as session:
        await session.execute(update(ScheduledTask).values(approval_mode="plan"))
        await session.commit()
    await w.fire(task, "not_started")
    assert fires() == [("not_started", "bad_settings")]
    [note] = await w.notes()
    assert (note["kind"], note["items"][0]["title"]) == ("failed", "未能开始")


async def test_person_who_lost_access_is_skipped_quietly(
    make: Callable[..., World], fake_user_center: FakeUC
) -> None:
    w = await make().setup()
    task = await w.task()
    fake_user_center.snapshots[TEST_USER] = {
        "can_access": False,
        "roles": [],
        "permissions": [],
        "menus": [],
    }
    await w.fire(task, "skipped")
    assert fires() == [("skipped", "no_access")]
    assert mock_pg.rows(Notification) == []


async def test_outage_is_retried_and_then_given_up(
    make: Callable[..., World], monkeypatch: pytest.MonkeyPatch
) -> None:
    w = await make([says("好")]).setup()
    task = await w.task()
    down = AsyncBoom()
    monkeypatch.setattr("atlas_agent.schedules.checking.OwnerIdentity.of", down)
    await w.due(task)
    await w.tick()
    [fire] = mock_pg.rows(TaskFire)
    assert (fire["status"], fire["attempts"], fire["lease_until"]) == ("pending", 1, None)
    assert utcnow() < fire["next_at"] < utcnow() + timedelta(seconds=20)
    async with get_sessionmaker()() as session:
        old = utcnow() - timedelta(hours=2)
        await session.execute(update(TaskFire).values(created_at=old, next_at=old))
        await session.commit()
    await w.tick()
    assert fires() == [("not_started", "system_busy")]
    assert (await w.notes())[0]["items"][0]["title"] == "未能开始"
    assert down.calls == 2


class AsyncBoom:
    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, *_: Any) -> Any:
        self.calls += 1
        raise GatewayUnavailable("用户中心没有应答")


async def test_restart_between_sending_and_noting_does_not_run_twice(
    make: Callable[..., World],
) -> None:
    w = await make([says("好")]).setup()
    task = await w.task()
    fire = await w.fire(task)
    async with get_sessionmaker()() as session:
        now = utcnow()
        await session.execute(
            update(TaskFire).values(status="pending", run_uuid=None, next_at=now, finished_at=None)
        )
        await session.commit()
    again = await w.until("done")
    assert again["run_uuid"] == fire["run_uuid"]
    assert (len(mock_pg.rows(Run)), len(mock_pg.rows(Thread))) == (1, 1)


async def test_run_now_keeps_the_clock(make: Callable[..., World]) -> None:
    w = await make([says("好")]).setup()
    task = await w.task(enabled=False)
    fired = await w.call("POST", f"/{task}/run")
    assert (fired["trigger"], fired["status"]) == ("manual", "pending")
    assert (await w.call("POST", f"/{task}/run", ok=409))["message"] == "上一次运行还没有结束"
    await w.until("done")
    assert (await w.call("GET", f"/{task}"))["next_at"] is None


async def test_copy_is_paused_and_has_its_own_folder(make: Callable[..., World]) -> None:
    w = await make().setup()
    copied = await w.call("POST", f"/{await w.task()}/copy", ok=201)
    assert (copied["name"], copied["enabled"]) == ("每日简报（副本）", False)
    assert copied["workspace_dir"] == "定时任务/每日简报（副本）"
    assert (await w.call("GET", params={"q": "副本"}))["total"] == 1
    assert (await w.call("GET", params={"state": "enabled"}))["total"] == 1
    assert (await w.call("GET", params={"state": "paused"}))["total"] == 1


async def test_deleting_cancels_what_is_open_and_keeps_the_conversation(
    make: Callable[..., World],
) -> None:
    w = await make([tool_call_chunk(ASK_USER_QUESTION, json.dumps(QUESTION), "q1")]).setup(
        tool_names=[ASK_USER_QUESTION]
    )
    task = await w.task()
    fire = await w.fire(task, "waiting")
    await w.call("DELETE", f"/{task}", ok=204)
    async with asyncio.timeout(20):
        while [r["status"] for r in mock_pg.rows(Run)] != ["cancelled"]:
            await asyncio.sleep(0.03)
    assert (mock_pg.rows(ScheduledTask), mock_pg.rows(TaskFire)) == ([], [])
    thread = (await w.http.get(f"/v1/threads/{fire['thread_uuid']}")).json()
    assert thread["scheduled_task"] == {"id": task, "name": None}
    [note] = await w.notes()
    assert note["settled_at"] is not None


async def test_cancelled_run_is_followed(make: Callable[..., World]) -> None:
    w = await make([tool_call_chunk(ASK_USER_QUESTION, json.dumps(QUESTION), "q1")]).setup(
        tool_names=[ASK_USER_QUESTION]
    )
    fire = await w.fire(await w.task(), "waiting")
    r = await w.http.post(f"/v1/runs/{fire['run_uuid']}/cancel")
    assert r.status_code == 200, r.text
    await w.until("cancelled")
    [note] = await w.notes()
    assert note["settled_at"] is not None


async def test_trying_out_sends_nothing(make: Callable[..., World]) -> None:
    w = await make(
        notifies("张三有新消息"), [says("好")], notifies("张三有新消息"), [says("好")]
    ).setup()
    task = await w.task()
    tried = await w.call("POST", "/try", json=w.form(task_id=task, instructions="还没保存的指令"))
    assert (tried["trigger"], tried["status"]) == ("try", "running")
    await w.until("done")
    [thread] = mock_pg.rows(Thread)
    assert (str(thread["thread_uuid"]), thread["status"]) == (tried["thread_id"], "preview")
    assert thread["title"] == "试运行 · 每日简报"
    assert thread["workspace_dir"] == "定时任务/每日简报"
    assert (mock_pg.rows(Notification), mock_pg.rows(ToldBefore)) == ([], [])
    assert (await w.call("GET", f"/{task}/fires"))["total"] == 0
    await w.fire(task, count=2)
    assert len(await w.notes()) == 1, "试跑不算提醒过"


async def test_quiet_hours_are_merged_into_one(make: Callable[..., World]) -> None:
    w = await make(notifies("甲"), [says("好")], notifies("乙"), [says("好")]).setup()
    await w.bot()
    task = await w.task(notice={"channels": ["dingtalk"]})
    settings = "/v1/notifications/settings"
    quiet = {"start": "00:00", "end": "23:59"}
    body = {"waiting": True, "ended": True, "quiet_hours": quiet, "default_channels": ["dingtalk"]}
    r = await w.http.put(settings, json=body)
    assert r.json() == {**body, "enabled": True}
    await w.fire(task)
    await w.fire(task, count=2)
    await w.send()
    assert w.message.sent == {}
    rows = mock_pg.rows(NotificationDelivery)
    assert [(d["status"], d["reason"]) for d in rows] == [("pending", "quiet")] * 2
    assert len(await w.notes()) == 2, "站内照常有"
    async with get_sessionmaker()() as session:
        await session.execute(update(ReminderSetting).values(quiet_hours=None))
        await session.commit()
    await w.send()
    assert w.message.titles == ["免打扰期间的 2 条通知"]
    [sent] = w.message.sent.values()
    assert sent["button"]["url"] == f"{WEB}/notifications"
    assert [d["status"] for d in mock_pg.rows(NotificationDelivery)] == ["accepted", "merged"]


async def test_why_it_did_not_arrive(make: Callable[..., World]) -> None:
    w = await make(
        notifies("甲"), [says("好")], notifies("乙"), [says("好")], notifies("丙"), [says("好")]
    ).setup()
    task = await w.task(notice={"channels": ["dingtalk"]})
    await w.fire(task)
    await w.send()
    await w.bot()
    w.message.answer = 409
    await w.fire(task, count=2)
    await w.send()
    w.message.answer = 202
    await w.fire(task, count=3)
    await w.send()
    for key in w.message.sent:
        w.message.told[key] = {"status": "failed", "people": [{"reason": "对方没有加机器人"}]}
    await w.send()
    problems = [
        (n["deliveries"][0]["reason"], n["deliveries"][0]["problem"]) for n in await w.notes()
    ]
    assert problems == [
        ("undelivered", "对方没有加机器人"),
        ("refused", "没绑定账号"),
        ("no_bot", None),
    ]


async def test_read_before_it_was_sent_is_not_sent(make: Callable[..., World]) -> None:
    w = await make(notifies("甲"), [says("好")]).setup()
    await w.bot()
    await w.fire(await w.task(notice={"channels": ["dingtalk"]}))
    assert (await w.http.post("/v1/notifications/read", json={})).status_code == 204
    await w.send()
    assert w.message.sent == {}
    assert await w.notes(unread=True) == []
    [note] = await w.notes(kind="result")
    assert note["deliveries"][0]["reason"] == "seen"


async def test_message_service_down_is_retried(make: Callable[..., World]) -> None:
    w = await make(notifies("甲"), [says("好")]).setup()
    await w.bot()
    await w.fire(await w.task(notice={"channels": ["dingtalk"]}))
    w.message.answer = 503
    await w.send()
    [row] = mock_pg.rows(NotificationDelivery)
    assert (row["status"], row["attempts"]) == ("pending", 1)
    w.message.answer = 202
    await w.send()
    assert w.message.titles == ["每日简报"]


async def test_old_records_are_cleaned(make: Callable[..., World]) -> None:
    w = await make(notifies("甲"), [says("好")]).setup()
    await w.fire(await w.task(notice={"channels": ["dingtalk"]}))
    old = utcnow() - timedelta(days=91)
    async with get_sessionmaker()() as session:
        for model in (TaskFire, Notification, NotificationDelivery):
            await session.execute(update(model).values(created_at=old))
        await session.execute(update(ToldBefore).values(last_seen_at=old))
        await session.commit()
    for job in (ScheduleCleanupJob, NotificationCleanupJob):
        with TenantScope.isolated():
            await job(get_sessionmaker(), get_settings()).execute(None, NoParams())  # type: ignore[arg-type]
    for model in (TaskFire, Notification, NotificationDelivery, ToldBefore):
        assert mock_pg.rows(model) == []
    assert len(mock_pg.rows(Thread)) == 1, "对话不跟着清"


async def test_a_conversation_drafts_a_task(make: Callable[..., World]) -> None:
    asked = {
        "name": "新消息提醒",
        "instructions": "看有没有未读",
        "repeat": "every_minutes",
        "minutes": 15,
        "start": "09:00",
        "end": "21:00",
        "weekdays": [1, 2, 3, 4, 5],
        "assumed": ["你没说时段，先按 09:00–21:00"],
    }
    often = {**asked, "minutes": 1}
    w = await make(
        [tool_call_chunk(PROPOSE_TASK, json.dumps(often), "p1")],
        [tool_call_chunk(PROPOSE_TASK, json.dumps(asked), "p2")],
        [says("拟好了。")],
    ).setup()
    thread = (await w.http.post("/v1/threads", json={"agent_id": w.agent})).json()["id"]
    r = await w.http.post(
        f"/v1/threads/{thread}/runs", json={"content": [{"type": "text", "text": "以后帮我看"}]}
    )
    run = r.json()["run_id"]
    async with asyncio.timeout(20):
        while (await w.http.get(f"/v1/runs/{run}")).json()["status"] != "succeeded":
            await asyncio.sleep(0.03)
    assert "最短每 5 分钟运行一次" in results_of(w.model.seen[-1])["p1"]
    [draft] = [
        row["data"]["artifact"]["task_draft"]
        for row in mock_pg.rows(RunEvent)
        if "task_draft" in (row["data"].get("artifact") or {})
    ]
    assert draft["time"] == {
        "kind": "interval",
        "minutes": 15,
        "start": "09:00",
        "end": "21:00",
        "weekdays": [1, 2, 3, 4, 5],
    }
    assert (len(draft["next"]), draft["agent_id"]) == (3, w.agent)
    assert mock_pg.rows(ScheduledTask) == [], "没点创建就没有"
    kept = {k: draft[k] for k in ("id", "name", "instructions", "time", "timezone", "agent_id")}
    await w.call("GET", f"/{draft['id']}", ok=404)
    assert (await w.call("POST", ok=201, json=kept))["id"] == draft["id"]


async def test_device_task_runs_in_its_own_folder_on_that_computer(
    make: Callable[..., World], monkeypatch: pytest.MonkeyPatch
) -> None:
    w = await make().setup(
        kind="cli",
        cli={
            "cli_type": "claude-code",
            "placement": "device",
            "model_source": "local_login",
            "default_project_dir": "~/atlas-projects",
        },
    )
    online: set[str] = set()

    async def presence_of(_: Any, ids: Any) -> dict[str, Any]:
        return {i: object() for i in ids if i in online}

    monkeypatch.setattr(get_settings(), "device_gateway_url", "http://devicegw.test")
    monkeypatch.setattr(DeviceGateway, "presence_of", presence_of)
    device = uuid4()
    await add(
        Device(
            device_uuid=device,
            owner_uuid=ME,
            name="大阪云主机",
            token_hash="h",
            status="active",
            is_default=True,
            paired_at=utcnow(),
        )
    )
    task = await w.task()
    shown = await w.call("GET", f"/{task}")
    assert shown["device"]["name"] == "大阪云主机", "默认那台，建的时候就定下来"
    r = await w.call("POST", "/try", ok=409, json=w.form())
    assert r["code"] == "DEVICE_OFFLINE"
    await w.fire(task, "not_started")
    assert fires() == [("not_started", "device_offline")]
    [note] = await w.notes()
    assert note["items"][0]["body"] == "电脑「大阪云主机」不在线"
    online.add(str(device))
    await w.due(task)
    await w.tick()
    [thread] = mock_pg.rows(Thread)
    assert (thread["device_uuid"], thread["device_project_dir"]) == (
        device,
        "~/atlas-projects/定时任务/每日简报",
    )
    async with get_sessionmaker()() as session:
        await session.execute(update(Device).values(status="revoked"))
        await session.commit()
    await w.until("failed")
    await w.fire(task, "not_started", 2)
    assert (await w.call("GET", f"/{task}"))["paused_because"] == "device_gone"
