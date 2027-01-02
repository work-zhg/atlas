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
from atlas_agent.db.models import (
    Agent,
    AgentBot,
    BotConversation,
    BotInbox,
    PendingInput,
    Run,
    Thread,
)
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.redisx import get_redis_component
from atlas_agent.settings import get_settings
from atlas_agent.stream.relay import EventRelay
from atlas_base import utcnow
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION
from atlas_jobs import NoParams
from atlas_tenancy import TenantScope
from httpx import ASGITransport
from sqlalchemy import update

from tests.fake_uc import AS_USER, TEST_TENANT, TEST_USER, FakeUC
from tests.fakes import Chunk, TurnModel, says, told, tool_call_chunk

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
                group = {"code": "dingtalk_group", "name": "钉钉群机器人", "kind": "group"}
                ding = {"code": "dingtalk", "name": "钉钉", "kind": "app"}
                return httpx.Response(200, json=[ding, group])
            case "GET", "/bots/selectable":
                query = dict(request.url.params)
                assert (query["kind"], query["channel"]) == ("app", "dingtalk")
                found = [b for b in self.bots.values() if query["q"] in b["name"]]
                return httpx.Response(200, json={"items": found, "total": len(found)})
            case "POST", "/bots/batch":
                return httpx.Response(
                    200, json=[self.bots[i] for i in body["ids"] if i in self.bots]
                )
            case "PUT", "/messages/live":
                if self.streams:
                    self.live.setdefault(body["id"], []).append(body["text"])
                return httpx.Response(200, json={"live": self.streams, "wait_s": 0.01})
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

    def create(self, name: str = "报销助手") -> str:
        bot = str(uuid4())
        ready = {"status": "ready", "connected": True, "channel": "dingtalk"}
        self.bots[bot] = {"id": bot, "name": name, **ready}
        return bot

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
        self.job = BotConversationsJob(
            get_sessionmaker(), self.conversations, EventRelay(get_redis_component().event_streams)
        )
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
        self.bot = self.message.create()
        r = await self.select(self.bot)
        assert r.status_code == 200, r.text
        return self

    async def act_as_itself(self) -> None:
        async with get_sessionmaker()() as session:
            await session.execute(update(Agent).values(auth_subject="agent"))
            await session.commit()

    async def another(self) -> str:
        spec = {"system_prompt": "p", "model": {"model": "claude-opus-5"}}
        r = await self.http.post(
            "/v1/agents", json={"slug": "other", "name": "差旅助手", "spec": spec}
        )
        agent = r.json()["id"]
        await self.http.post(f"/v1/agents/{agent}/status", json={"status": "enabled"})
        return agent

    async def select(self, bot: str, agent: str = "", **headers: str) -> httpx.Response:
        return await self.http.put(
            f"/v1/agents/{agent or self.agent}/bots/dingtalk",
            json={"bot_id": bot},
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
        await w.job.stop()
        await w.app.state.executor.shutdown()
        await w.http.aclose()


def _says(*texts: str) -> list[list[Chunk]]:
    return [[says(t)] for t in texts]


async def test_owner_selects_changes_and_removes(make: Callable[..., World]) -> None:
    w = await make().setup()
    url = f"/v1/agents/{w.agent}/bots"
    view = (await w.http.get(url)).json()
    assert view["enabled"] and view["can_manage"]
    [ding] = view["channels"]
    assert (ding["name"], ding["bot"]["name"], ding["bot"]["connected"]) == (
        "钉钉",
        "报销助手",
        True,
    )
    spare = w.message.create("备用")
    r = await w.select(spare)
    assert r.json()["channels"][0]["bot"]["id"] == spare
    assert _count(AgentBot) == 1
    assert (await w.http.delete(f"{url}/dingtalk")).status_code == 204
    assert (await w.http.delete(f"{url}/dingtalk")).status_code == 404
    assert (len(w.message.bots), _count(AgentBot)) == (2, 0), "机器人还在消息服务"


async def test_candidates_say_which_are_taken(make: Callable[..., World]) -> None:
    w = await make().setup()
    spare, other = w.message.create("备用"), await w.another()
    url = f"/v1/agents/{other}/bots/dingtalk/candidates"
    found = (await w.http.get(url)).json()
    assert {b["id"]: b["taken"] for b in found["items"]} == {w.bot: True, spare: False}
    assert found["total"] == 2
    mine = await w.http.get(f"/v1/agents/{w.agent}/bots/dingtalk/candidates")
    assert not any(b["taken"] for b in mine.json()["items"])
    found = (await w.http.get(url, params={"q": "备用"})).json()
    assert [b["id"] for b in found["items"]] == [spare]
    r = await w.select(w.bot, other)
    assert (r.status_code, r.json()["code"]) == (409, "BOT_TAKEN")


async def test_only_usable_bots_can_be_selected(make: Callable[..., World]) -> None:
    w = await make().setup()
    stopped, group = w.message.create(), w.message.create()
    w.message.bots[stopped]["status"] = "disabled"
    w.message.bots[group]["channel"] = "dingtalk_group"
    for bot in (stopped, group, str(uuid4())):
        r = await w.select(bot)
        assert (r.status_code, r.json()["code"]) == (409, "BOT_UNAVAILABLE")


async def test_deleted_in_the_message_center_is_shown(make: Callable[..., World]) -> None:
    w = await make().setup()
    w.message.bots.clear()
    [ding] = (await w.http.get(f"/v1/agents/{w.agent}/bots")).json()["channels"]
    assert (ding["bot"]["status"], ding["bot"]["name"]) == ("missing", None)


async def test_a_bot_given_to_another_agent_starts_over(make: Callable[..., World]) -> None:
    w = await make(*_says("一", "二")).setup()
    await w.hear("第一句")
    await w.told("一")
    other = await w.another()
    await w.http.delete(f"/v1/agents/{w.agent}/bots/dingtalk")
    assert (await w.select(w.bot, other)).status_code == 200
    await w.hear("第二句")
    await w.told("二")
    assert [str(t["agent_uuid"]) for t in mock_pg.rows(Thread)] == [w.agent, other]


async def test_only_owner_can_change(make: Callable[..., World], fake_user_center: FakeUC) -> None:
    w = await make().setup()
    reader = fake_user_center.add("reader", ["agent:use"])
    fake_user_center.share("AtlasAgent", w.agent, reader, "READ")
    who = {"X-Uid": reader}
    assert (await w.http.get(f"/v1/agents/{w.agent}/bots", headers=who)).json()[
        "can_manage"
    ] is False
    assert (await w.select(w.bot, **who)).status_code == 403
    r = await w.http.get(f"/v1/agents/{w.agent}/bots/dingtalk/candidates", headers=who)
    assert r.status_code == 403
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
    assert any("帮我请假\\n明天一天" in told(request) for request in w.model.seen)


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
        async def speak(self, request: Any) -> AsyncIterator[Any]:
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


async def test_answer_is_written_into_a_card(make: Callable[..., World]) -> None:
    gate = asyncio.Event()

    class Slow(TurnModel):
        async def speak(self, request: Any) -> AsyncIterator[Any]:
            yield says("三天")
            await gate.wait()
            yield says("内到账。")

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


async def test_news_moves_it_on_without_waiting_for_the_next_look(
    make: Callable[..., World],
) -> None:
    gate = asyncio.Event()

    class Slow(TurnModel):
        async def speak(self, request: Any) -> AsyncIterator[Any]:
            await gate.wait()
            yield says("三天")
            await asyncio.sleep(0.6)
            yield says("内到账。")

    w = await make().setup()
    w.message.streams = True
    w.model = Slow(scripts=[])
    await w.hear("多久到账")
    await w.tick()
    [written] = w.message.live.values()
    assert written == [""]
    gate.set()
    async with asyncio.timeout(3):
        while not w.message.closed:
            await asyncio.sleep(0.02)
    assert written[:2] == ["", "三天"]
    assert list(w.message.closed.values()) == ["三天内到账。"]


async def test_the_end_is_told_at_once_without_a_card(make: Callable[..., World]) -> None:
    gate = asyncio.Event()

    class Slow(TurnModel):
        async def speak(self, request: Any) -> AsyncIterator[Any]:
            await gate.wait()
            yield says("三天内到账。")

    w = await make().setup()
    w.model = Slow(scripts=[])
    await w.hear("多久到账")
    await w.tick()
    gate.set()
    async with asyncio.timeout(3):
        while not w.message.texts:
            await asyncio.sleep(0.02)
    assert w.message.texts == ["三天内到账。"]


async def test_stopping_keeps_what_was_written(make: Callable[..., World]) -> None:
    class Endless(TurnModel):
        async def speak(self, request: Any) -> AsyncIterator[Any]:
            yield says("写到一半")
            while True:
                await asyncio.sleep(0.05)
                yield says("。")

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


class Held(TurnModel):
    def __init__(self, *texts: str) -> None:
        super().__init__(scripts=_says(*texts))
        self.go_on = asyncio.Event()

    async def speak(self, request: Any) -> AsyncIterator[Any]:
        async for chunk in super().speak(request):
            await self.go_on.wait()
            yield chunk


async def _held(w: World, *texts: str) -> Held:
    w.model = model = Held(*texts)
    return model


async def test_same_person_talking_on_is_heard_in_the_same_run(make: Callable[..., World]) -> None:
    w = await make().setup()
    model = await _held(w, "发给张三。", "改发李四。")
    await w.hear("把周报发给张三")
    await w.until(lambda: bool(model.seen))
    await w.hear("不对")
    await w.hear("发给李四")
    await w.until(lambda: _count(PendingInput) == 1)
    assert {r["text"] for r in mock_pg.rows(BotInbox)} == {""}
    model.go_on.set()
    await w.told("改发李四")
    assert "不对\\n发给李四" in told(model.seen[1])
    assert (_count(Run), _count(PendingInput)) == (1, 0)


async def test_others_in_the_group_wait_for_their_turn(
    make: Callable[..., World], fake_user_center: FakeUC
) -> None:
    w = await make().setup()
    other = fake_user_center.add("other", ["chat:use"])
    fake_user_center.share("AtlasAgent", w.agent, other, "READ")
    await w.act_as_itself()
    model = await _held(w, "在查。", "补上了。", "轮到你了。")
    await w.hear("进度如何", chat_kind="group")
    await w.until(lambda: bool(model.seen))
    await w.hear("顺便查下我的", uid=other, chat_kind="group")
    await w.hear("只看本周", chat_kind="group")
    await w.until(lambda: _count(PendingInput) == 1)
    model.go_on.set()
    await w.told("轮到你了")
    assert "只看本周" in told(model.seen[1]) and "顺便查下我的" not in told(model.seen[1])
    assert "顺便查下我的" in told(model.seen[2])
    assert _count(Run) == 2


async def test_unheard_words_are_handed_back_on_stop(make: Callable[..., World]) -> None:
    w = await make().setup()
    model = await _held(w, "不该看到")
    await w.hear("把周报发给张三")
    await w.until(lambda: bool(model.seen))
    await w.hear("不对，发给李四")
    await w.hear("停止")
    await w.told("已停止")
    [text] = [t for t in w.message.texts if "已停止" in t]
    assert "不对，发给李四" in text
    await w.tick()
    assert (_count(Run), _count(PendingInput)) == (1, 0)


async def test_new_chat_waits_for_the_running_one(make: Callable[..., World]) -> None:
    w = await make().setup()
    model = await _held(w, "第一件做完。", "第二件做完。")
    await w.hear("第一件事")
    await w.until(lambda: bool(model.seen))
    await w.hear("新对话")
    await w.hear("第二件事")
    await w.tick()
    assert _count(PendingInput) == 0
    model.go_on.set()
    await w.told("第二件做完")
    assert (_count(Thread), _count(Run)) == (2, 2)


async def test_pictures_sent_while_running_are_told_apart(make: Callable[..., World]) -> None:
    w = await make().setup()
    model = await _held(w, "好。")
    await w.hear("看看这个")
    await w.until(lambda: bool(model.seen))
    await w.hear("", skipped=["picture"])
    await w.told("暂时只能看文字")
    assert _count(PendingInput) == 0
    model.go_on.set()
    await w.told("好。")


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
    seen = "\n".join(told(request) for request in w.model.seen)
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


async def test_speaks_the_language_of_the_person(
    make: Callable[..., World], fake_user_center: FakeUC
) -> None:
    fake_user_center.speak(TEST_USER, "en-US")
    w = await make(*_asks()).setup(tool_names=[ASK_USER_QUESTION])
    await w.hear("build a workflow")
    await w.told("(1/2) 做哪类？")
    assert any("Reply with a number." in text for text in w.message.texts)
    await w.hear("Stop")
    await w.told("Stopped.")
    assert mock_pg.rows(Run)[0]["status"] == "cancelled"
    assert mock_pg.rows(Run)[0]["locale"] == "en-US"
    await w.hear("New Chat")
    await w.told("OK, starting a new chat.")
    await w.hear("", skipped=["picture"])
    await w.told("I skipped the pictures.")
    await w.hear("新对话")
    await w.until(lambda: sum("OK, starting a new chat." in x for x in w.message.texts) == 2)
