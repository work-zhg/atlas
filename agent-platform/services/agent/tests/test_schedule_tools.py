from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import mock_pg
import pytest
from atlas_agent.cli import permission as permission_module
from atlas_agent.cli.capabilities import CliCapabilityAssembly
from atlas_agent.cli.permission import PermissionAsk, PermissionDesk
from atlas_agent.cli.runtime import call_here
from atlas_agent.db.models import Notification, ScheduledTask, TaskFire
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.schedules.tools import ScheduleTools
from atlas_agent.settings import get_settings
from atlas_base import utcnow
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION, NOTIFY_ME, PROPOSE_TASK

from tests.fake_uc import TEST_USER
from tests.fakes import invoke
from tests.test_cli_runtime import Approvals

ME = UUID(TEST_USER)
QUESTIONS = [
    {"question": "发吗？", "header": "回复", "options": [{"label": "发送"}, {"label": "不发"}]}
]


def conversation(**kw: Any) -> Any:
    base = {
        "thread_uuid": uuid4(),
        "agent_uuid": uuid4(),
        "parent_thread_uuid": None,
        "scheduled_task_uuid": None,
        "status": "active",
        "source_app": None,
        "device_uuid": None,
    }
    return SimpleNamespace(**{**base, **kw})


def segment(thread: Any) -> Any:
    return SimpleNamespace(thread=thread, timezone="Asia/Shanghai", locale="zh-CN")


async def offered(thread: Any) -> dict[str, Any]:
    tools = await ScheduleTools(get_sessionmaker(), get_settings()).for_segment(segment(thread))
    return {t.name: t for t in tools}


async def on_duty(status: str = "running", **kw: Any) -> Any:
    task, thread = uuid4(), conversation(scheduled_task_uuid=uuid4())
    async with get_sessionmaker()() as session:
        session.add(
            ScheduledTask(
                task_uuid=task,
                user_uuid=ME,
                name="每日简报",
                agent_uuid=thread.agent_uuid,
                workspace_dir="w",
                instructions="看",
                time_rule={"kind": "interval", "minutes": 15},
                timezone="Asia/Shanghai",
                notice={},
                enabled=True,
            )
        )
        session.add(
            TaskFire(
                task_uuid=task,
                user_uuid=ME,
                trigger="due",
                due_at=utcnow(),
                status=status,
                thread_uuid=thread.thread_uuid,
            )
        )
        await session.commit()
    return thread


async def test_who_gets_which_tool() -> None:
    assert list(await offered(conversation())) == [PROPOSE_TASK]
    assert list(await offered(await on_duty())) == [NOTIFY_ME]
    for thread in (
        conversation(parent_thread_uuid=uuid4()),
        conversation(source_app="teamflow"),
        conversation(status="preview"),
        await on_duty("done"),
    ):
        assert await offered(thread) == {}


async def test_what_the_agent_hears_back(monkeypatch: pytest.MonkeyPatch) -> None:
    thread = await on_duty()
    notify = (await offered(thread))[NOTIFY_ME]
    first = await call_here(notify, {"title": "甲", "body": "正文"})
    assert first.artifact == {
        "notice": {"title": "甲", "body": "正文", "key": "甲", "state": "kept"}
    }
    assert (await call_here(notify, {"title": "甲"})).artifact["notice"]["state"] == "told"
    monkeypatch.setattr("atlas_agent.schedules.notices._MOST", 1)
    full = await call_here(notify, {"title": "乙"})
    assert (full.artifact["notice"]["state"], full.is_error) == ("full", False)
    assert [len(n["items"]) for n in mock_pg.rows(Notification)] == [1]
    for wrong in ({}, {"title": ""}, "不是对象"):
        assert (await call_here(notify, wrong)).is_error


@pytest.mark.parametrize(
    ("time", "rule"),
    [
        (
            {"repeat": "daily", "at": ["08:30"]},
            {"at": ["08:30"], "weekdays": [1, 2, 3, 4, 5, 6, 7]},
        ),
        ({"repeat": "weekly", "at": ["17:00"], "weekdays": [5]}, {"weekdays": [5]}),
        ({"repeat": "monthly", "at": ["09:00"], "day": 1}, {"day_of_month": 1}),
        ({"repeat": "once", "at": ["09:00"], "date": "2999-01-02"}, {"at": "2999-01-02T09:00"}),
        ({"repeat": "cron", "cron": "0 9 * * 1-5"}, {"expression": "0 9 * * 1-5"}),
        ({"repeat": "every_minutes", "minutes": 30}, {"minutes": 30, "start": "00:00"}),
    ],
)
async def test_every_kind_of_time_can_be_drafted(
    time: dict[str, Any], rule: dict[str, Any]
) -> None:
    propose = (await offered(conversation()))[PROPOSE_TASK]
    made = await call_here(propose, {"name": "任务", "instructions": "看", **time})
    assert not made.is_error, made.content
    assert rule.items() <= made.artifact["task_draft"]["time"].items()


@pytest.mark.parametrize(
    "time",
    [
        {"repeat": "daily"},
        {"repeat": "weekly", "at": ["9点"]},
        {"repeat": "monthly", "at": ["09:00"], "day": 31},
        {"repeat": "once", "at": ["09:00"], "date": "2020-01-02"},
        {"repeat": "once"},
        {"repeat": "cron", "cron": "* * * * *"},
    ],
)
async def test_a_wrong_time_goes_back_to_the_agent(time: dict[str, Any]) -> None:
    propose = (await offered(conversation()))[PROPOSE_TASK]
    made = await invoke(propose, name="任务", instructions="看", **time)
    assert getattr(made, "status", "error") == "error"


async def test_cli_gets_the_same_tools_and_a_way_to_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    async def nothing(*_: Any) -> None:
        return None

    assembly = CliCapabilityAssembly(get_settings(), get_sessionmaker())
    monkeypatch.setattr(assembly, "_browser", nothing)
    monkeypatch.setattr(assembly, "_credentials", nothing)
    monkeypatch.setattr(assembly, "_model", nothing)

    async def no_servers(*_: Any) -> Any:
        return [], [], ""

    monkeypatch.setattr(assembly._handoff, "mcp_servers", no_servers)

    async def names(thread: Any) -> list[str]:
        s = segment(thread)
        s.spec = SimpleNamespace(name="CLI", tool_names=(), cli=None)
        caps = await assembly.resolve(s, None)  # type: ignore[arg-type]
        assert all(tool["inputSchema"]["type"] == "object" for tool in caps.platform_tools)
        return [tool["name"] for tool in caps.platform_tools]

    assert await names(conversation()) == [PROPOSE_TASK]
    assert await names(await on_duty()) == [NOTIFY_ME, ASK_USER_QUESTION]


class Answers(Approvals):
    def __init__(self, decision: str, outcome: dict[str, Any]) -> None:
        super().__init__(decision, after_polls=1)
        self._outcome = {"status": decision, **outcome}
        self.asked: dict[str, Any] = {}

    async def check(self, *, approval_id: str, tool_name: str, args: Any, **kw: Any) -> str:
        if kw.get("kind"):
            self.asked = {"tool_name": tool_name, **kw}
        return await super().check(approval_id=approval_id, tool_name=tool_name, args=args)

    async def outcome(self, approval_id: str) -> dict[str, Any]:
        return self._outcome


@pytest.mark.parametrize(
    ("decision", "outcome", "part", "answered"),
    [
        (
            "approved",
            {"answers": [{"selected": ["发送"], "other": None, "by": "user"}]},
            "→ 发送",
            1,
        ),
        ("rejected", {"feedback": "先放着"}, "先放着", 0),
        ("expired", {}, "已失效", None),
    ],
)
async def test_cli_question_waits_for_the_person(
    monkeypatch: pytest.MonkeyPatch,
    decision: str,
    outcome: dict[str, Any],
    part: str,
    answered: int | None,
) -> None:
    monkeypatch.setattr(permission_module, "current_request_id", lambda: "r1")
    events: list[tuple[EventType, dict[str, Any]]] = []
    approvals = Answers(decision, outcome)
    desk = PermissionDesk(approvals, lambda k, d: events.append((k, d)), run_id=uuid4())  # type: ignore[arg-type]
    params = {"name": ASK_USER_QUESTION, "callId": "t1", "arguments": {"questions": QUESTIONS}}
    result = await asyncio.wait_for(desk.call_tool(params), 5)
    assert part in result["content"]
    assert result["isError"] is (answered is None)
    assert (approvals.asked["kind"], approvals.asked["source"]) == ("question", "ask_user")
    kind, required = events[0]
    assert (kind, required["approval_kind"]) == (EventType.APPROVAL_REQUIRED, "question")
    told = [d for k, d in events if k is EventType.QUESTION_ANSWERED]
    assert [len(d["answers"]) for d in told] == ([] if answered is None else [answered])
    wrong = await desk.call_tool({**params, "arguments": {"questions": []}})
    assert wrong["isError"] and "参数不合法" in wrong["content"]


async def test_platform_tools_need_no_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(permission_module, "current_request_id", lambda: "r1")
    approvals = Approvals("rejected")
    desk = PermissionDesk(approvals, lambda *_: None, run_id=uuid4())  # type: ignore[arg-type]
    options = ({"kind": "allow_once", "optionId": "yes"},)
    for name in (NOTIFY_ME, PROPOSE_TASK, ASK_USER_QUESTION):
        ask = PermissionAsk("t", {"toolCallId": "c", "title": f"mcp__atlas__{name}"}, options)
        assert await desk.ask(ask) == {"optionId": "yes"}
    assert approvals.polls == {}
