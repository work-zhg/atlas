from __future__ import annotations

from typing import Any

from atlas_bridge.session.host import Phase
from atlas_bridge.testing.fake_agent import Script
from atlas_bridge.testing.harness import SessionHarness, until


def running_mode(h: SessionHarness, turn_id: str = "t1") -> dict[str, Any] | None:
    for p in h.outbox.of("turn.state"):
        if p["turnId"] == turn_id and p["state"] == "running":
            return p.get("mode")
    return None


def methods(h: SessionHarness) -> list[str]:
    return [m for m, _ in h.agent.fake.received]


async def test_mode_is_set_before_the_prompt_and_reported(make: Any) -> None:
    h = make()
    await h.open()
    await h.start(mode="auto")
    assert (await h.turn_over())["outcome"]["kind"] == "completed"
    seen = methods(h)
    assert seen.index("session/set_mode") < seen.index("session/prompt")
    assert h.agent.fake.session_mode[h.host.session.agent_session_id] == "auto"
    assert running_mode(h) == {
        "requested": "auto",
        "effective": "auto",
        "available": ["default", "acceptEdits", "plan", "auto"],
        "degraded": False,
    }


async def test_same_mode_is_not_set_again(make: Any) -> None:
    h = make()
    await h.open()
    await h.start("t1", mode="auto")
    await h.turn_over("t1")
    await h.start("t2", mode="auto")
    await h.turn_over("t2")
    assert methods(h).count("session/set_mode") == 1
    assert running_mode(h, "t2")["effective"] == "auto"  # type: ignore[index]


async def test_no_mode_means_no_set_mode(make: Any) -> None:
    h = make()
    await h.open()
    await h.start()
    await h.turn_over()
    assert "session/set_mode" not in methods(h)
    assert running_mode(h) is None


async def test_agent_degrading_auto_is_reported_and_the_turn_runs(make: Any) -> None:
    h = make(Script(mode_fallback={"auto": "acceptEdits"}))
    await h.open()
    await h.start(mode="auto")
    assert (await h.turn_over())["outcome"]["kind"] == "completed"
    mode = running_mode(h)
    assert mode is not None
    assert (mode["requested"], mode["effective"], mode["degraded"]) == ("auto", "acceptEdits", True)


async def test_failing_to_loosen_runs_with_the_stricter_mode(make: Any) -> None:
    h = make(Script(set_mode_fails=True))
    await h.open()
    await h.start(mode="auto")
    assert (await h.turn_over())["outcome"]["kind"] == "completed"
    mode = running_mode(h)
    assert mode is not None and (mode["effective"], mode["degraded"]) == ("default", True)


async def test_failing_to_tighten_fails_the_turn_without_prompting(make: Any) -> None:
    h = make(Script(initial_mode="acceptEdits", set_mode_fails=True))
    await h.open()
    await h.start(mode="plan")
    ended = await h.turn_over()
    assert ended["outcome"]["kind"] == "failed"
    assert ended["outcome"]["cause"] == "mode_unavailable"
    assert "session/prompt" not in methods(h)
    assert h.outbox.turn_states("t1") == ["ended"]
    assert h.host.session.phase is Phase.READY

    h.agent.fake.script = Script()
    await h.start("t2", mode="plan")
    assert (await h.turn_over("t2"))["outcome"]["kind"] == "completed"


async def test_agent_without_modes(make: Any) -> None:
    h = make(Script(modes=[]))
    await h.open()
    await h.start(mode="auto")
    assert (await h.turn_over())["outcome"]["kind"] == "completed"
    assert "session/set_mode" not in methods(h)
    mode = running_mode(h)
    assert mode is not None and mode["degraded"] is True and "effective" not in mode


async def test_mode_is_reapplied_after_the_agent_restarts(make: Any) -> None:
    h = make(Script(on_prompt="crash"))
    h.agent.script_after_restart = Script()
    await h.open()
    sid = h.host.session.agent_session_id
    await h.start(mode="auto")
    await h.turn_over()
    await until(
        lambda: h.host.session.phase is Phase.READY and len(h.outbox.of("session.state")) == 2
    )

    assert h.agent.fake.session_mode[sid] == "auto"
    ready = h.outbox.of("session.state")[-1]
    assert ready["agent"]["mode"]["effective"] == "auto"
    seen = methods(h)
    assert seen.index("session/resume") < len(seen) - 1 - seen[::-1].index("session/set_mode")


async def test_agent_switching_mode_by_itself_is_tracked(make: Any) -> None:
    h = make()
    await h.open()
    await h.start("t1", mode="auto")
    await h.turn_over("t1")
    sid = h.host.session.agent_session_id
    await h.host.on_update(
        {
            "sessionId": sid,
            "update": {"sessionUpdate": "current_mode_update", "currentModeId": "plan"},
        }
    )
    await h.start("t2", mode="auto")
    await h.turn_over("t2")
    assert methods(h).count("session/set_mode") == 2
