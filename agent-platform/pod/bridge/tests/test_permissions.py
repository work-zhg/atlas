from __future__ import annotations

import asyncio
from typing import Any

import pytest
from atlas_bridge.permission.broker import AnswerPolicy
from atlas_bridge.testing.fake_agent import Script
from atlas_bridge.testing.harness import SessionHarness, until
from atlas_host import TurnLimits

ASKING = Script(ask_permission=True)


async def asked(h: SessionHarness, n: int = 1) -> list[Any]:
    await until(lambda: len(h.outbox.of("permission.ask")) >= n)
    return [(m.request_id, m.wire) for m in h.outbox.messages if m.method == "permission.ask"]


def tool_result(h: SessionHarness) -> str:
    last = h.outbox.of("agent.update")[-1]["update"]["update"]
    assert last["sessionUpdate"] == "tool_call_update"
    return last["status"]


async def test_ask_goes_up_and_the_chosen_option_goes_back(make: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, params)] = await asked(h)
    assert params["turnId"] == "t1"
    assert params["request"]["options"][0] == {
        "optionId": "allow",
        "name": "允许",
        "kind": "allow_once",
    }
    assert "expiresInS" not in params and "expiresAt" not in params
    assert h.outbox.turn_states("t1") == ["running", "awaiting_permission"]

    h.host.answer_permission(ask_id, {"optionId": "allow"})
    assert (await h.turn_over())["outcome"]["kind"] == "completed"
    assert tool_result(h) == "completed"
    assert h.outbox.turn_states("t1") == ["running", "awaiting_permission", "running", "ended"]
    assert h.outbox.of("permission.withdraw") == []


@pytest.mark.parametrize(
    "answer",
    [
        {"reject": True},
        {"optionId": "no-such-option"},
        {"optionId": "allow", "reject": True},
        "garbage",
    ],
)
async def test_anything_but_a_valid_choice_is_a_rejection(make: Any, answer: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.host.answer_permission(ask_id, answer)
    await h.turn_over()
    assert tool_result(h) == "failed"


async def test_server_error_is_a_rejection(make: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.host.answer_permission(ask_id, error={"code": -32603, "message": "boom"})
    await h.turn_over()
    assert tool_result(h) == "failed"


async def test_late_and_unknown_answers_are_ignored(make: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.host.answer_permission(ask_id, {"reject": True})
    h.host.answer_permission(ask_id, {"optionId": "allow"})
    h.host.answer_permission(999, {"optionId": "allow"})
    await h.turn_over()
    assert tool_result(h) == "failed"


def test_reject_result_prefers_reject_once_then_reject_always_then_cancelled() -> None:
    def opts(*kinds: str) -> dict[str, Any]:
        return {"options": [{"optionId": k, "kind": k} for k in kinds]}

    assert AnswerPolicy.reject(opts("allow_once", "reject_always", "reject_once"))["outcome"] == {
        "outcome": "selected",
        "optionId": "reject_once",
    }
    assert AnswerPolicy.reject(opts("reject_always"))["outcome"]["optionId"] == "reject_always"
    assert AnswerPolicy.reject(opts("allow_once", "allow_always")) == {
        "outcome": {"outcome": "cancelled"}
    }
    assert AnswerPolicy.reject("garbage") == {"outcome": {"outcome": "cancelled"}}


async def test_idle_is_paused_while_waiting_for_a_human(make: Any) -> None:
    h = make(Script(ask_permission=True, updates_per_turn=0))
    await h.open(defaults=TurnLimits(idle_s=5, permission_wait_s=1000))
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.clock.advance(500)
    assert h.outbox.turn_states("t1") == ["running", "awaiting_permission"]
    h.host.answer_permission(ask_id, {"optionId": "allow"})
    ended = await h.turn_over()
    assert ended["stats"]["awaitingPermissionS"] == 500


async def test_by_default_an_ask_waits_for_a_human_however_long_it_takes(make: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.clock.advance(10 * 86_400)
    assert h.outbox.of("permission.withdraw") == []
    assert h.outbox.turn_states("t1") == ["running", "awaiting_permission"]
    h.host.answer_permission(ask_id, {"optionId": "allow"})
    assert (await h.turn_over())["outcome"]["kind"] == "completed"
    assert tool_result(h) == "completed"


async def test_expired_ask_is_rejected_and_withdrawn(make: Any) -> None:
    h = make(ASKING)
    await h.open(defaults=TurnLimits(permission_wait_s=60))
    await h.start()
    [(ask_id, params)] = await asked(h)
    assert params["expiresInS"] == 60
    h.clock.advance(60)
    await h.turn_over()
    assert h.outbox.of("permission.withdraw") == [
        {"seq": h.outbox.of("permission.withdraw")[0]["seq"], "askId": ask_id, "reason": "expired"}
    ]
    assert tool_result(h) == "failed"
    assert h.ended()["outcome"]["kind"] == "completed"


async def test_deadline_before_expiry_cancels_the_turn(make: Any) -> None:
    h = make(ASKING)
    await h.open(defaults=TurnLimits(permission_wait_s=600, deadline_s=100))
    await h.start()
    [(_, params)] = await asked(h)
    assert params["expiresInS"] == 100
    h.clock.advance(100)
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "cancelled", "cause": "deadline"}
    assert [w["reason"] for w in h.outbox.of("permission.withdraw")] == ["turn_ended"]


async def test_cancel_answers_pending_asks_with_cancelled(make: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.clock.advance(30)
    h.host.cancel_turn("t1")
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "cancelled", "cause": "requested"}
    assert ended["stats"]["awaitingPermissionS"] == 30
    assert [(w["askId"], w["reason"]) for w in h.outbox.of("permission.withdraw")] == [
        (ask_id, "turn_ended")
    ]
    methods = [m.method for m in h.outbox.messages]
    assert methods.index("permission.withdraw") < len(methods) - 1
    h.host.answer_permission(ask_id, {"optionId": "allow"})


async def test_ask_during_cancelling_is_not_reported(make: Any) -> None:
    h = make(Script(on_prompt="silent", on_cancel="ignore"))
    await h.open()
    await h.start()
    h.host.cancel_turn("t1")
    result = await h.host.on_permission_request(
        {"options": [{"optionId": "a", "kind": "allow_once"}]}
    )
    assert result == {"outcome": {"outcome": "cancelled"}}
    assert h.outbox.of("permission.ask") == []


async def test_ask_without_a_turn_is_rejected(make: Any) -> None:
    h = make()
    await h.open()
    request = {"options": [{"optionId": "no", "kind": "reject_once"}]}
    assert (await h.host.on_permission_request(request))["outcome"]["optionId"] == "no"
    assert h.outbox.of("permission.ask") == []


async def test_too_many_pending_asks_are_rejected(make: Any) -> None:
    h = make(Script(on_prompt="silent"), max_pending_asks=2)
    await h.open()
    await h.start()
    request = {
        "options": [
            {"optionId": "y", "kind": "allow_once"},
            {"optionId": "n", "kind": "reject_once"},
        ]
    }
    tasks = [asyncio.create_task(h.host.on_permission_request(request)) for _ in range(2)]
    await asked(h, 2)
    third = await asyncio.wait_for(h.host.on_permission_request(request), 1)
    assert third["outcome"]["optionId"] == "n"
    assert len(h.outbox.of("permission.ask")) == 2
    h.host.cancel_turn("t1")
    results = await asyncio.wait_for(asyncio.gather(*tasks), 1)
    assert results == [{"outcome": {"outcome": "cancelled"}}] * 2


async def test_agent_exit_while_asking_withdraws_once(make: Any) -> None:
    h = make(ASKING)
    await h.open()
    await h.start()
    [(ask_id, _)] = await asked(h)
    h.agent.crash()
    ended = await h.turn_over()
    assert ended["outcome"] == {"kind": "failed", "cause": "agent_exited"}
    await until(lambda: len(h.outbox.of("permission.withdraw")) >= 1)
    await asyncio.sleep(0.01)
    assert [w["askId"] for w in h.outbox.of("permission.withdraw")] == [ask_id]
    assert h.host.permissions.asks == {}
