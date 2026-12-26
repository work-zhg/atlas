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
from atlas_agent.bots import BotConversationsJob, BotInboxCleanupJob, MessageClient
from atlas_agent.bots import conversation as conversation_module
from atlas_agent.bots.conversation import BotConversations
from atlas_agent.bots.questions import parse_answer, question_text
from atlas_agent.db.models import AgentBot, BotConversation, BotInbox, Run, Thread
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import get_settings
from atlas_base import utcnow
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION
from atlas_jobs import NoParams
from atlas_tenancy import TenantScope
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from sqlalchemy import update

from tests.fake_uc import AS_USER, TEST_TENANT, TEST_USER, FakeUC
from tests.fakes import TurnModel, tool_call_chunk

CHAT = str(uuid4())
QUESTIONS = [
    {
        "question": "做哪类？",
        "header": "场景",
        "options": [{"label": "审批流", "recommended": True}, {"label": "工单"}],
    },
    {
        "question": "给谁用？",
        "header": "用户",
        "options": [{"label": "员工"}, {"label": "客户"}, {"label": "供应商"}],
        "multi_select": True,
    },
]


class FakeMessage:
    def __init__(self) -> None:
        self.bots: dict[str, dict[str, Any]] = {}
        self.sent: dict[str, str] = {}
        self.refuse: tuple[int, str] | None = None
        self.gone = False
        self.streams = False
        self.live: dict[str, list[str]] = {}
        self.closed: dict[str, str] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-caller-app"] == "atlas"
        assert request.headers["x-tenant-id"] == TEST_TENANT
        body = json.loads(request.content) if request.content else None
        path = request.url.path.removeprefix("/v1")
        match request.method, path:
            case "GET", "/channels":
                fields = [{"code": "client_secret", "label": "Client Secret", "secret": True}]
                ding = {"code": "dingtalk", "name": "钉钉", "fields": fields, "steps": ["建应用"]}
                ding["options"] = [{"code": "card_template", "label": "模板", "hint": ""}]
                return httpx.Response(200, json=[ding])
            case "POST", "/bots":
                if self.refuse:
                    status, code = self.refuse
                    return httpx.Response(status, json={"code": code, "message": "凭据不对"})
                self.bots[body["id"]] = {
                    "id": body["id"],
                    "status": "ready",
                    "connected": True,
                    "options": body["options"],
                }
                return httpx.Response(201, json=self.bots[body["id"]])
            case "POST", "/bots/batch":
                return httpx.Response(
                    200, json=[self.bots[i] for i in body["ids"] if i in self.bots]
                )
            case "DELETE", _:
                found = self.bots.pop(path.removeprefix("/bots/"), None)
                return httpx.Response(204 if found else 404, json=None if found else {"code": "X"})
            case "PUT", "/messages/live":
                if self.streams:
                    self.live.setdefault(body["id"], []).append(body["text"])
                return httpx.Response(200, json={"live": self.streams, "wait_s": 0.01})
            case "PUT", _:
                bot = self.bots[path.split("/")[2]]
                bot["options"] = body["options"]
                return httpx.Response(200, json=bot)
            case "POST", "/messages":
                if self.gone:
                    return httpx.Response(404, json={"code": "CHAT_NOT_FOUND", "message": "没有"})
                for m in body["messages"]:
                    button = m["button"]
                    said = (
                        f"{m['text']}\n[{button['text']}]({button['url']})" if button else m["text"]
                    )
                    self.sent.setdefault(m["id"], said)
                    if m["live"] in self.live:
                        assert m["live"] not in self.closed
                        self.closed[m["live"]] = m["text"]
                return httpx.Response(202, json={"accepted": 1})
        raise AssertionError(f"没想到会调 {request.method} {path}")

    @property
    def texts(self) -> list[str]:
        return list(self.sent.values())


class World:
    def __init__(self, scripts: list[Any], fake: FakeMessage) -> None:
        self.message = fake
        self.model = TurnModel(scripts=scripts)
        self.app = create_app()
        settings = get_settings()
        self.app.state.executor = build_executor(
            get_sessionmaker(), settings, model_builder=lambda *_a, **_k: self.model
        )
        self.conversations = BotConversations(
            get_sessionmaker(), settings, self.app.state.uc, self.app.state.executor, None
        )
        self.job = BotConversationsJob(get_sessionmaker(), self.conversations)
        self.http = httpx.AsyncClient(
            transport=ASGITransport(app=self.app), base_url="http://test", headers=AS_USER
        )
        self.agent = ""
        self.bot = ""

    async def setup(self, **spec: Any) -> World:
        body = {"system_prompt": "p", "model": {"model": "claude-opus-5"}, **spec}
        r = await self.http.post(
            "/v1/agents", json={"slug": "helper", "name": "报销助手", "spec": body}
        )
        assert r.status_code == 201, r.text
        self.agent = r.json()["id"]
        r = await self.http.post(f"/v1/agents/{self.agent}/status", json={"status": "enabled"})
        assert r.status_code == 200, r.text
        r = await self.add_bot()
        assert r.status_code == 201, r.text
        self.bot = next(iter(self.message.bots))
        return self

    async def add_bot(self, **headers: str) -> httpx.Response:
        return await self.http.post(
            f"/v1/agents/{self.agent}/bots",
            json={"channel": "dingtalk", "credential": {"client_secret": "demo_secret"}},
            headers=headers,
        )

    async def hear(self, text: str, uid: str = TEST_USER, **kw: Any) -> str:
        body = {
            "id": str(uuid4()),
            "type": "message",
            "bot_id": self.bot,
            "chat_id": CHAT,
            "chat_kind": "single",
            "from": {"uid": uid, "name": "小明"},
            "text": text,
            **kw,
        }
        r = await self.http.post(
            "/internal/bots/events",
            json=body,
            headers={"X-Caller-App": "message", "X-Tenant-Id": TEST_TENANT},
        )
        assert r.status_code == 204, r.text
        return body["id"]

    async def tick(self) -> None:
        async with get_sessionmaker()() as session:
            await session.execute(
                update(BotConversation)
                .where(BotConversation.next_at.is_not(None))
                .values(next_at=utcnow() - timedelta(seconds=1))
            )
            await session.commit()
        with TenantScope.isolated():
            await self.job.execute(None, NoParams())  # type: ignore[arg-type]

    async def until(self, done: Callable[[], bool]) -> None:
        async with asyncio.timeout(20):
            while not done():
                await self.tick()
                await asyncio.sleep(0.03)

    async def told(self, part: str) -> None:
        await self.until(lambda: any(part in t for t in self.message.texts))


def _count(model: Any) -> int:
    return len(mock_pg.rows(model))


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeMessage:
    fake = FakeMessage()
    monkeypatch.setattr(MessageClient, "default_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(get_settings(), "message_url", "http://message.test")
    monkeypatch.setattr(get_settings(), "web_base_url", "https://atlas.example.com/atlas-ui")
    monkeypatch.setattr(conversation_module, "_QUIET_S", 0.0)
    return fake


@pytest.fixture
async def make(fake: FakeMessage) -> AsyncIterator[Callable[..., World]]:
    worlds: list[World] = []

    def build(*scripts: Any) -> World:
        worlds.append(World(list(scripts), fake))
        return worlds[-1]

    yield build
    for w in worlds:
        await w.app.state.executor.shutdown()
        await w.http.aclose()


def _says(*texts: str) -> list[list[AIMessageChunk]]:
    return [[AIMessageChunk(content=t)] for t in texts]


async def test_owner_adds_and_removes(make: Callable[..., World]) -> None:
    w = await make().setup()
    url = f"/v1/agents/{w.agent}/bots"
    view = (await w.http.get(url)).json()
    assert view["enabled"] and view["can_manage"]
    [ding] = view["channels"]
    assert (ding["name"], ding["bot"]["status"], ding["bot"]["connected"]) == (
        "钉钉",
        "ready",
        True,
    )
    again = await w.add_bot()
    assert (again.status_code, again.json()["code"]) == (409, "BOT_EXISTS")
    assert (await w.http.delete(f"{url}/dingtalk")).status_code == 204
    assert (w.message.bots, _count(AgentBot)) == ({}, 0)


async def test_refused_credential_leaves_nothing(make: Callable[..., World]) -> None:
    w = await make().setup()
    await w.http.delete(f"/v1/agents/{w.agent}/bots/dingtalk")
    w.message.refuse = (422, "CREDENTIAL_REJECTED")
    r = await w.add_bot()
    assert (r.status_code, r.json()["message"]) == (400, "凭据不对")
    assert r.json()["details"]["code"] == "CREDENTIAL_REJECTED"
    assert _count(AgentBot) == 0


async def test_only_owner_can_change(make: Callable[..., World], fake_user_center: FakeUC) -> None:
    w = await make().setup()
    reader = fake_user_center.add("reader", ["agent:use"])
    fake_user_center.share("AtlasAgent", w.agent, reader, "READ")
    who = {"X-Uid": reader}
    assert (await w.http.get(f"/v1/agents/{w.agent}/bots", headers=who)).json()[
        "can_manage"
    ] is False
    assert (await w.add_bot(**who)).status_code == 403
    r = await w.http.delete(f"/v1/agents/{w.agent}/bots/dingtalk", headers=who)
    assert r.status_code == 403


async def test_hidden_when_not_connected(
    make: Callable[..., World], monkeypatch: pytest.MonkeyPatch
) -> None:
    w = await make().setup()
    monkeypatch.setattr(get_settings(), "message_url", "")
    assert (await w.http.get(f"/v1/agents/{w.agent}/bots")).json()["enabled"] is False


async def test_message_runs_and_answer_comes_back(make: Callable[..., World]) -> None:
    w = await make(*_says("走财务系统提交。", "三天内到账。")).setup()
    await w.hear("报销怎么走")
    await w.told("走财务系统提交")
    [thread] = mock_pg.rows(Thread)
    assert (thread["source_app"], thread["memory"]) == ("message", "on")
    assert str(thread["created_by_uuid"]) == TEST_USER
    await w.hear("多久到账")
    await w.told("三天内到账")
    assert (_count(Thread), _count(Run)) == (1, 2)
    assert {r["text"] for r in mock_pg.rows(BotInbox)} == {""}


async def test_redelivered_message_runs_once(make: Callable[..., World]) -> None:
    w = await make(*_says("好。", "又一遍")).setup()
    event = await w.hear("你好")
    await w.told("好。")
    await w.hear("你好", id=event)
    await w.tick()
    assert _count(Run) == 1


async def test_lines_said_in_a_row_become_one_turn(make: Callable[..., World]) -> None:
    w = await make(*_says("收到。")).setup()
    await w.hear("帮我请假")
    await w.hear("明天一天")
    await w.told("收到。")
    assert _count(Run) == 1
    assert any("帮我请假\\n明天一天" in str(m.content) for call in w.model.seen for m in call)


async def test_waits_a_moment_for_more(
    make: Callable[..., World], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conversation_module, "_QUIET_S", 2.0)
    w = await make(*_says("收到。")).setup()
    await w.hear("帮我请假")
    await w.tick()
    assert _count(Run) == 0


async def test_new_conversation_and_idle(make: Callable[..., World]) -> None:
    w = await make(*_says("一", "二", "三")).setup()
    await w.hear("第一句")
    await w.told("一")
    await w.hear("新对话")
    await w.told("开始一段新对话")
    await w.hear("第二句")
    await w.told("二")
    assert _count(Thread) == 2
    async with get_sessionmaker()() as session:
        await session.execute(
            update(BotConversation).values(last_at=utcnow() - timedelta(hours=25))
        )
        await session.commit()
    await w.hear("第三句")
    await w.told("三")
    assert _count(Thread) == 3


async def test_without_permission_is_told_why(
    make: Callable[..., World], fake_user_center: FakeUC
) -> None:
    w = await make(*_says("不该看到")).setup()
    stranger = fake_user_center.add("stranger", ["agent:use"])
    await w.hear("你好", uid=stranger)
    await w.told("没有使用这个智能体的权限")
    assert (_count(Run), _count(Thread)) == (0, 0)


async def test_pictures_are_not_read_yet(make: Callable[..., World]) -> None:
    w = await make().setup()
    await w.hear("", skipped=["图片"])
    await w.told("图片没有处理")
    assert _count(Run) == 0


async def test_group_needs_an_agent_acting_as_itself(make: Callable[..., World]) -> None:
    w = await make(*_says("不该看到")).setup()
    await w.hear("进度如何", chat_kind="group")
    await w.told("请单独找我")
    assert _count(Run) == 0


async def test_failure_is_told_with_a_link(make: Callable[..., World]) -> None:
    class Broken(TurnModel):
        async def _astream(self, *_: Any, **__: Any) -> AsyncIterator[Any]:
            raise RuntimeError("内部细节")
            yield

    w = await make().setup()
    w.model = Broken(scripts=[])
    await w.hear("你好")
    await w.told("没有做成")
    [text] = [t for t in w.message.texts if "没有做成" in t]
    assert "https://atlas.example.com/atlas-ui/chat/" in text
    assert "内部细节" not in text


async def test_stops_when_the_bot_is_gone(make: Callable[..., World]) -> None:
    w = await make(*_says("好。")).setup()
    w.message.gone = True
    await w.hear("停止")
    await w.tick()
    [row] = mock_pg.rows(BotConversation)
    assert (row["next_at"], row["lease_until"]) == (None, None)
    assert all(r["handled_at"] for r in mock_pg.rows(BotInbox))


async def test_options_are_kept_with_the_bot(make: Callable[..., World]) -> None:
    w = await make().setup()
    url = f"/v1/agents/{w.agent}/bots"
    r = await w.http.put(f"{url}/dingtalk/options", json={"options": {"card_template": "t1"}})
    [ding] = r.json()["channels"]
    assert ding["bot"]["options"] == {"card_template": "t1"}
    assert ding["options"][0]["code"] == "card_template"


async def test_answer_is_written_into_a_card(make: Callable[..., World]) -> None:
    gate = asyncio.Event()

    class Slow(TurnModel):
        async def _astream(self, *_: Any, **__: Any) -> AsyncIterator[Any]:
            yield ChatGenerationChunk(message=AIMessageChunk(content="三天"))
            await gate.wait()
            yield ChatGenerationChunk(message=AIMessageChunk(content="内到账。"))

    w = await make().setup()
    w.message.streams = True
    w.model = Slow(scripts=[])
    await w.hear("多久到账")
    await w.until(lambda: any("三天" in texts for texts in w.message.live.values()))
    assert w.message.texts == []
    gate.set()
    await w.told("三天内到账。")
    [(key, _)] = w.message.live.items()
    assert w.message.closed == {key: "三天内到账。"}
    assert not any("正在处理" in t for t in w.message.texts)


async def test_stopping_keeps_what_was_written(make: Callable[..., World]) -> None:
    class Endless(TurnModel):
        async def _astream(self, *_: Any, **__: Any) -> AsyncIterator[Any]:
            yield ChatGenerationChunk(message=AIMessageChunk(content="写到一半"))
            while True:
                await asyncio.sleep(0.05)
                yield ChatGenerationChunk(message=AIMessageChunk(content="。"))

    w = await make().setup()
    w.message.streams = True
    w.model = Endless(scripts=[])
    await w.hear("写长文")
    await w.until(lambda: any("写到一半" in t for v in w.message.live.values() for t in v))
    await w.hear("停止")
    await w.told("已停止。")
    [text] = w.message.closed.values()
    assert text.startswith("写到一半") and text.endswith("\n\n已停止。")


async def test_each_question_ends_the_card_before_it(make: Callable[..., World]) -> None:
    w = await make(*_asks()).setup(tool_names=[ASK_USER_QUESTION])
    w.message.streams = True
    await w.hear("做个工作流")
    await w.told("（1/2）做哪类？")
    await w.hear("2")
    await w.told("（2/2）给谁用？")
    await w.hear("1、3")
    await w.told("需求摘要")
    assert w.message.live and set(w.message.closed) == set(w.message.live)
    assert "（1/2）做哪类？" in next(iter(w.message.closed.values()))


def _asks() -> list[Any]:
    call = tool_call_chunk(ASK_USER_QUESTION, json.dumps({"questions": QUESTIONS}), "c1")
    return [[call], *_says("需求摘要")]


async def test_questions_are_asked_one_by_one(make: Callable[..., World]) -> None:
    w = await make(*_asks()).setup(tool_names=[ASK_USER_QUESTION])
    await w.hear("做个工作流")
    await w.told("（1/2）做哪类？")
    await w.hear("2")
    await w.told("（2/2）给谁用？")
    await w.hear("1、3")
    await w.told("需求摘要")
    seen = "\n".join(str(m.content) for call in w.model.seen for m in call)
    assert "→ 工单" in seen
    assert "→ 员工、供应商" in seen
    assert _count(Run) == 1


async def test_stop_while_waiting_for_an_answer(make: Callable[..., World]) -> None:
    w = await make(*_asks()).setup(tool_names=[ASK_USER_QUESTION])
    await w.hear("做个工作流")
    await w.told("（1/2）做哪类？")
    await w.hear("停止")
    await w.told("已停止")
    assert mock_pg.rows(Run)[0]["status"] == "cancelled"


async def test_answered_on_the_web_goes_on(make: Callable[..., World]) -> None:
    w = await make(*_asks()).setup(tool_names=[ASK_USER_QUESTION])
    await w.hear("做个工作流")
    await w.told("（1/2）做哪类？")
    run = mock_pg.rows(Run)[0]["run_uuid"]
    [a] = (await w.http.get(f"/v1/runs/{run}/approvals")).json()["data"]
    r = await w.http.post(f"/v1/runs/{run}/approvals/{a['id']}", json={"decision": "approved"})
    assert r.status_code == 200, r.text
    await w.told("需求摘要")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1", (["员工"], None)),
        ("1 3", (["员工", "供应商"], None)),
        ("客户、供应商", (["客户", "供应商"], None)),
        ("4", ([], "4")),
        ("都可以", ([], "都可以")),
    ],
)
def test_parse_answer(text: str, expected: tuple[list[str], str | None]) -> None:
    got = parse_answer(QUESTIONS[1], text)
    assert (got["selected"], got["other"]) == expected


def test_single_choice_takes_only_one() -> None:
    assert parse_answer(QUESTIONS[0], "1 2") == {"selected": [], "other": "1 2"}
    assert "（推荐）" in question_text(QUESTIONS[0], 1, 1)


async def test_run_opened_but_not_recorded_is_picked_up(make: Callable[..., World]) -> None:
    w = await make(*_says("好。", "多跑的一遍")).setup()
    await w.hear("你好")
    create = w.app.state.executor.dispatch
    died = False

    async def die_once(run_id: UUID) -> None:
        nonlocal died
        await create(run_id)
        if not died:
            died = True
            raise RuntimeError("进程停了")

    w.app.state.executor.dispatch = die_once
    await w.told("好。")
    assert died
    assert _count(Run) == 1


async def test_dead_replica_is_taken_over(make: Callable[..., World]) -> None:
    w = await make(*_says("好。")).setup()
    await w.hear("你好")
    async with get_sessionmaker()() as session:
        await session.execute(
            update(BotConversation).values(
                next_at=None, lease_until=utcnow() - timedelta(seconds=1)
            )
        )
        await session.commit()
    await w.told("好。")


async def test_only_message_service_can_deliver(make: Callable[..., World]) -> None:
    w = await make().setup()
    r = await w.http.post(
        "/internal/bots/events",
        json={"id": str(uuid4()), "type": "message", "bot_id": w.bot},
        headers={"X-Caller-App": "teamflow", "X-Tenant-Id": TEST_TENANT},
    )
    assert r.status_code == 403


async def test_old_inbox_is_removed(make: Callable[..., World]) -> None:
    w = await make().setup()
    await w.hear("停止")
    await w.told("没有正在处理的事")
    async with get_sessionmaker()() as session:
        await session.execute(update(BotInbox).values(handled_at=utcnow() - timedelta(days=4)))
        await session.commit()
    await BotInboxCleanupJob(get_sessionmaker()).execute(None, NoParams())  # type: ignore[arg-type]
    assert _count(BotInbox) == 0
