from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_agent.cli import link as link_mod
from atlas_agent.errors import InvalidApprovalMode
from atlas_agent.services.run import ApprovalModePolicy
from atlas_bridge.testing.fake_agent import Script
from atlas_engine.contracts.events import EventType, TraceEvent

from tests.test_cli_runtime import Env, prepared
from tests.test_cli_runtime import env as _cli_env  # noqa: F401

ANSWER = "第 1 段第 2 段"


def _text(events: list[TraceEvent]) -> str:
    done = [e for e in events if e.type is EventType.MESSAGE_COMPLETED]
    content = done[-1].data["content"] if done else []
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


async def _collect(e: Env, segment: Any, run_id: UUID, out: list[TraceEvent]) -> None:
    async for event in e.runtime.run_turn(segment, run_id=run_id, redis=None, relay=e.relay):
        out.append(event)


async def _until(events: list[TraceEvent], kind: EventType, timeout: float = 10.0) -> None:
    async def wait() -> None:
        while not any(x.type is kind for x in events):
            await asyncio.sleep(0.02)

    await asyncio.wait_for(wait(), timeout)


async def _takeover(e: Env) -> tuple[list[TraceEvent], list[TraceEvent]]:
    e.approvals.after_polls = 10_000
    run_id = uuid4()
    first: list[TraceEvent] = []
    old = asyncio.create_task(_collect(e, prepared(e.thread), run_id, first))
    await _until(first, EventType.APPROVAL_REQUIRED)
    old.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await old

    segment = prepared(
        e.thread,
        cli_session_id=e.sessions.remembered[-1][1],
        cli_bridge_instance=e.sessions.instance,
        cli_acked_seq=e.sessions.acked_seq,
    )
    segment.takeover = SimpleNamespace(reason="expired")
    segment.start_seq = max(x.seq for x in first)
    second: list[TraceEvent] = []
    new = asyncio.create_task(_collect(e, segment, run_id, second))
    await asyncio.sleep(1.0)
    e.approvals.after_polls = 0
    await asyncio.wait_for(new, 20)
    return first, second


def _count(events: list[TraceEvent], kind: EventType, **where: Any) -> int:
    return sum(
        1 for x in events if x.type is kind and all(x.data.get(k) == v for k, v in where.items())
    )


@pytest.mark.xfail(strict=True, reason="CD3 接手实例的翻译器从空开始，落库的回答缺接管前流出的段落")
async def test_cd3_the_answer_saved_after_a_takeover_keeps_what_was_said_before(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_mod, "_ACK_INTERVAL_S", 0.0)
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e)
    assert _count(first, EventType.MESSAGE_DELTA) == 2
    assert second[-1].type is EventType.RUN_FINISHED
    assert ANSWER in _text(second)


@pytest.mark.xfail(strict=True, reason="CD4 确认点之后、旧实例已发布的消息，接管后又发布一遍")
async def test_cd4_events_published_before_a_takeover_are_not_published_again(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_mod, "_ACK_INTERVAL_S", 3600.0)
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e)
    assert second[-1].type is EventType.RUN_FINISHED
    both = first + second
    assert _count(both, EventType.TOOL_STARTED, call_id="call-1") == 1
    assert _count(both, EventType.MESSAGE_DELTA) == 2


@pytest.mark.xfail(strict=True, reason="CD6 接手实例不记得已经发过，approval.required 再发一次")
async def test_cd6_a_takeover_does_not_raise_the_same_approval_again(env: Any) -> None:
    e = await env(Script(ask_permission=True))
    first, second = await _takeover(e)
    assert second[-1].type is EventType.RUN_FINISHED
    assert len(e.approvals.polls) == 1
    assert _count(first + second, EventType.APPROVAL_REQUIRED) == 1


@pytest.mark.xfail(strict=True, reason="CD10 被拒的调用两条终态：平台挡下一条，CLI 终态一条")
async def test_cd10_a_rejected_call_has_exactly_one_terminal_event(env: Any) -> None:
    e = await env(Script(ask_permission=True))
    e.approvals.decision = "rejected"
    events = await e.run()
    assert events[-1].type is EventType.RUN_FINISHED
    assert _count(events, EventType.TOOL_FAILED, result="用户拒绝了这次调用。") == 1
    terminal = [x for x in events if x.type in (EventType.TOOL_FAILED, EventType.TOOL_COMPLETED)]
    assert len(terminal) == 1


def test_prm08_a_cli_agent_takes_no_approval_mode() -> None:
    spec = {
        "kind": "cli",
        "system_prompt": "x",
        "model": {"model": "m", "provider": "anthropic"},
        "cli": {"cli_type": "claude-code", "adapter": "a", "image": "i"},
    }
    assert ApprovalModePolicy.resolve(spec, None, None) is None
    assert ApprovalModePolicy.resolve(spec, "manual", None) is None
    with pytest.raises(InvalidApprovalMode) as raised:
        ApprovalModePolicy.resolve(spec, None, "manual")
    assert raised.value.status_code == 400
