from __future__ import annotations

import asyncio
from typing import Any

import pytest
from atlas_bridge.errors import (
    AcpRequestTimeout,
    AgentUnavailable,
    BridgeError,
    SessionAlreadyOpen,
    SessionNotOpen,
    TurnBusy,
    TurnNotFound,
)
from atlas_bridge.session.host import Phase
from atlas_bridge.testing.fake_agent import Script
from atlas_bridge.testing.harness import until
from atlas_host import OpenParams, ResumeSpec, TurnLimits


async def test_open_new_session(make: Any) -> None:
    h = make()
    await h.host.boot()
    assert h.host.session.phase is Phase.IDLE
    result = await h.host.open(OpenParams(defaults=TurnLimits(deadline_s=900)))
    assert h.host.session.phase is Phase.READY
    assert result.agent_session_id == h.host.session.agent_session_id
    assert result.resumed is False and result.replayed == "none"
    assert result.acp.protocol_version == 1
    assert result.acp.agent_capabilities["loadSession"] is True
    assert result.bridge.instance == "b-1"
    assert h.host.session.defaults.deadline_s == 900 and h.host.session.defaults.idle_s == 120


async def test_open_twice_and_turn_before_open_are_rejected(make: Any) -> None:
    h = make()
    await h.host.boot()
    with pytest.raises(SessionNotOpen) as info:
        await h.start()
    assert info.value.cause == "not_opened"
    await h.host.open(OpenParams())
    with pytest.raises(SessionAlreadyOpen):
        await h.host.open(OpenParams())


async def test_resume_with_full_replay_sends_history_before_responding(make: Any) -> None:
    h = make()
    h.agent.fake.history["old-1"] = ["q1"]
    await h.host.boot()
    result = await h.host.open(
        OpenParams(resume=ResumeSpec(agent_session_id="old-1", replay="full"))
    )
    assert (result.agent_session_id, result.resumed, result.replayed) == ("old-1", True, "full")
    replays = h.outbox.of("agent.update")
    assert [u["origin"] for u in replays] == ["replay", "replay"]
    assert all("turnId" not in u for u in replays)
    assert h.agent_calls("session/load")


async def test_resume_without_replay_uses_session_resume(make: Any) -> None:
    h = make()
    h.agent.fake.history["old-1"] = ["q1"]
    await h.host.boot()
    result = await h.host.open(OpenParams(resume=ResumeSpec(agent_session_id="old-1")))
    assert (result.resumed, result.replayed) == (True, "none")
    assert h.agent_calls("session/resume") and not h.agent_calls("session/load")
    assert h.outbox.of("agent.update") == []


async def test_resume_of_unknown_session_falls_back_to_new_and_says_so(make: Any) -> None:
    h = make()
    await h.host.boot()
    result = await h.host.open(
        OpenParams(resume=ResumeSpec(agent_session_id="gone", replay="full"))
    )
    assert result.resumed is False and result.replayed == "none"
    assert result.agent_session_id != "gone"
    assert h.host.session.phase is Phase.READY


async def test_background_updates_are_stray(make: Any) -> None:
    h = make(Script(background_updates=2))
    await h.open()
    await until(lambda: len(h.outbox.of("agent.update")) == 2)
    assert {u["origin"] for u in h.outbox.of("agent.update")} == {"stray"}


async def test_open_timeout_reboots_the_agent_and_open_can_be_retried(make: Any) -> None:
    h = make(Script(on_open="silent"), open_timeout_s=0.1)
    h.agent.script_after_restart = Script()
    await h.host.boot()
    with pytest.raises(AcpRequestTimeout):
        await h.host.open(OpenParams())
    await until(lambda: h.agent.restarts == 1 and h.host.session.phase is Phase.IDLE)
    await h.host.open(OpenParams())
    assert h.host.session.phase is Phase.READY
    assert h.outbox.of("session.state") == []


async def test_agent_exit_during_open_is_agent_unavailable_and_reboots(make: Any) -> None:
    h = make(Script(on_open="crash"))
    h.agent.script_after_restart = Script()
    await h.host.boot()
    with pytest.raises(AgentUnavailable) as info:
        await h.host.open(OpenParams())
    assert info.value.cause == "agent_exited"
    await until(lambda: h.agent.restarts == 1 and h.host.session.phase is Phase.IDLE)
    await h.host.open(OpenParams())
    assert h.host.session.phase is Phase.READY


async def test_close_during_open_never_reaches_ready(make: Any) -> None:
    h = make(Script(on_open="silent"))
    await h.host.boot()
    opening = asyncio.create_task(h.host.open(OpenParams()))
    await until(
        lambda: h.host.session.phase is Phase.OPENING and bool(h.agent_calls("session/new"))
    )
    await asyncio.wait_for(h.host.close(), 2)
    with pytest.raises(BridgeError):
        await asyncio.wait_for(opening, 2)
    assert h.host.session.phase is Phase.ENDED and h.host.ended.is_set()
    assert h.host.session.agent_session_id is None
    assert h.agent.restarts == 0
    assert h.outbox.of("session.state") == [] and h.outbox.of("session.ended") == []


async def test_a_full_turn(make: Any) -> None:
    h = make()
    await h.open()
    await h.start(trace="00-abc-def-01")
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "completed", "stopReason": "end_turn"}
    assert ended["response"] == {"stopReason": "end_turn"}
    assert h.host.session.phase is Phase.READY and h.host.session.turn is None

    sequence = [(m.method, m.wire.get("state") or m.wire.get("origin")) for m in h.outbox.messages]
    assert sequence == [
        ("turn.state", "running"),
        ("agent.update", "turn"),
        ("agent.update", "turn"),
        ("turn.state", "ended"),
    ]
    seqs = [m.seq for m in h.outbox.messages]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert [m.kind for m in h.outbox.messages] == ["control", "data", "data", "control"]

    update = h.outbox.of("agent.update")[0]
    assert update["turnId"] == "t1"
    assert update["update"] == {
        "sessionId": h.host.session.agent_session_id,
        "update": {
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": "第 1 段"},
        },
    }
    assert h.agent_calls("session/prompt")[0]["_meta"] == {"traceparent": "00-abc-def-01"}


async def test_turn_start_is_idempotent(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open()
    await h.start("t1")
    await h.start("t1")
    await until(lambda: len(h.agent_calls("session/prompt")) == 1)
    with pytest.raises(TurnBusy):
        await h.start("t2")
    h.host.cancel_turn("t1")
    await h.turn_over()
    await h.start("t1")
    assert h.outbox.turn_states("t1").count("ended") == 2
    assert len(h.agent_calls("session/prompt")) == 1


async def test_next_turn_after_the_previous_one(make: Any) -> None:
    h = make()
    await h.open()
    await h.start("t1")
    await h.turn_over("t1")
    await h.start("t2")
    assert (await h.turn_over("t2"))["outcome"]["kind"] == "completed"


async def test_cancel_requested(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open()
    await h.start()
    assert h.host.cancel_turn("t1").state == "cancelling"
    assert h.host.cancel_turn("t1").state == "cancelling"
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "cancelled", "cause": "requested"}
    assert h.outbox.turn_states("t1") == ["running", "cancelling", "ended"]
    assert h.host.cancel_turn("t1").state == "ended"
    with pytest.raises(TurnNotFound):
        h.host.cancel_turn("nope")


async def test_cancel_racing_with_completion_reports_completed(make: Any) -> None:
    h = make(Script(on_prompt="silent", on_cancel="finish"))
    await h.open()
    await h.start()
    h.host.cancel_turn("t1")
    assert (await h.turn_over())["outcome"] == {"kind": "completed", "stopReason": "end_turn"}


async def test_error_on_cancel_still_counts_as_cancelled(make: Any) -> None:
    h = make(Script(on_prompt="silent", on_cancel="error"))
    await h.open()
    await h.start()
    h.host.cancel_turn("t1")
    assert (await h.turn_over())["outcome"] == {"kind": "cancelled", "cause": "requested"}


async def test_by_default_a_turn_has_no_deadline(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open(defaults=TurnLimits(idle_s=10**9, tool_idle_s=10**9))
    await h.start()
    h.clock.advance(10 * 86_400)
    assert h.outbox.turn_states("t1") == ["running"]
    h.host.cancel_turn("t1")
    assert (await h.turn_over())["outcome"] == {"kind": "cancelled", "cause": "requested"}


async def test_by_default_a_disconnect_never_cancels_the_turn(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open(defaults=TurnLimits(idle_s=10**9, tool_idle_s=10**9))
    h.host.upstream_changed(True)
    await h.start()
    h.host.upstream_changed(False)
    h.clock.advance(10 * 86_400)
    assert h.outbox.turn_states("t1") == ["running"]
    h.host.upstream_changed(True)
    h.host.cancel_turn("t1")
    assert (await h.turn_over())["outcome"]["cause"] == "requested"


async def test_a_given_reconnect_window_cancels_the_turn_as_upstream_lost(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open(defaults=TurnLimits(idle_s=10**9, tool_idle_s=10**9))
    h.host.upstream_changed(True)
    await h.start(limits=TurnLimits(reconnect_window_s=60))
    h.host.upstream_changed(False)
    h.clock.advance(30)
    h.host.upstream_changed(True)
    h.clock.advance(120)
    assert h.outbox.turn_states("t1") == ["running"]
    h.host.upstream_changed(False)
    h.clock.advance(61)
    outcome = (await h.turn_over())["outcome"]
    assert outcome == {"kind": "cancelled", "cause": "upstream_lost"}


async def test_deadline(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open()
    await h.start(limits=TurnLimits(deadline_s=10))
    h.clock.advance(9.9)
    assert h.outbox.turn_states("t1") == ["running"]
    h.clock.advance(0.1)
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "cancelled", "cause": "deadline"}
    assert ended["stats"]["elapsedS"] == 10


async def test_idle_uses_the_tool_threshold_while_a_tool_runs(make: Any) -> None:
    h = make(Script(on_prompt="silent", updates_per_turn=0))
    await h.open(defaults=TurnLimits(idle_s=5, tool_idle_s=50))
    await h.start()
    sid = h.host.session.agent_session_id
    running = {"sessionUpdate": "tool_call", "toolCallId": "c1", "status": "in_progress"}
    await h.host.on_update({"sessionId": sid, "update": running})
    h.clock.advance(49)
    assert h.outbox.turn_states("t1") == ["running"]
    done = {"sessionUpdate": "tool_call_update", "toolCallId": "c1", "status": "completed"}
    await h.host.on_update({"sessionId": sid, "update": done})
    h.clock.advance(4.9)
    assert h.outbox.turn_states("t1") == ["running"]
    h.clock.advance(0.1)
    assert (await h.turn_over())["outcome"] == {"kind": "cancelled", "cause": "idle"}


async def test_cancel_unanswered_kills_the_agent(make: Any) -> None:
    h = make(Script(on_prompt="silent", on_cancel="ignore"))
    await h.open()
    await h.start()
    h.host.cancel_turn("t1")
    h.clock.advance(14.9)
    assert "t1" not in h.host.ledger
    h.clock.advance(0.1)
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "failed", "cause": "cancel_unanswered"}
    await until(lambda: h.host.session.phase is Phase.READY)
    assert h.agent.restarts == 1
    assert h.outbox.of("session.state")[0]["agent"]["cause"] == "cancel_unanswered"


async def test_agent_crash_mid_turn(make: Any) -> None:
    h = make(Script(on_prompt="crash"))
    await h.open()
    await h.start()
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "failed", "cause": "agent_exited"}
    await until(lambda: h.host.session.phase is Phase.READY)
    assert h.outbox.turn_states("t1").count("ended") == 1


async def test_prompt_error_fails_the_turn_without_restarting_the_agent(make: Any) -> None:
    h = make(Script(on_prompt="error"))
    await h.open()
    await h.start()
    ended = await h.turn_over()
    assert ended["outcome"]["kind"] == "failed"
    assert ended["outcome"]["cause"] == "agent_error"
    assert ended["outcome"]["error"]["acp"]["message"] == "fake agent 出错了"
    assert h.host.session.phase is Phase.READY
    assert h.agent.restarts == 0 and h.outbox.of("session.state") == []

    h.agent.fake.script = Script()
    await h.start("t2")
    assert (await h.turn_over("t2"))["outcome"]["kind"] == "completed"


async def test_prompt_response_without_stop_reason_is_an_agent_error(make: Any) -> None:
    h = make(Script(on_prompt="no_stop_reason"))
    await h.open()
    await h.start()
    ended = await h.turn_over()
    assert ended["outcome"]["kind"] == "failed"
    assert ended["outcome"]["cause"] == "agent_error"
    assert ended["outcome"]["error"]["cause"] == "invalid_response"
    assert h.host.session.phase is Phase.READY and h.agent.restarts == 0


async def test_close_cancels_the_running_turn_first(make: Any) -> None:
    h = make(Script(on_prompt="silent"))
    await h.open()
    await h.start()
    await asyncio.wait_for(h.host.close(), 2)
    assert h.ended()["outcome"] == {"kind": "cancelled", "cause": "session_closing"}
    assert h.agent_calls("session/close")
    assert h.host.session.phase is Phase.ENDED and h.host.ended.is_set()
    assert h.agent.shutdowns == 1
    assert h.outbox.of("session.ended") == []
    await asyncio.wait_for(h.host.close(), 1)


async def test_close_without_open(make: Any) -> None:
    h = make()
    await h.host.boot()
    await asyncio.wait_for(h.host.close(), 2)
    assert h.host.session.phase is Phase.ENDED
    assert not h.agent_calls("session/close")
