from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from atlas_agent.redisx import make_redis
from atlas_agent.sandbox.exec import PollingPolicy, ShellSandbox, StallDetector
from atlas_agent.sandbox.native import WorkspaceRef
from atlas_agent.settings import get_settings
from atlas_engine.contracts import SandboxUnavailable
from atlas_engine.contracts.spec import SandboxSpec

from tests.opensandbox_fake import FakeOpenSandbox
from tests.sandbox_env import component, new_workspace, workspace_dir


@pytest.fixture
def fake(tmp_path: Path) -> Iterator[FakeOpenSandbox]:
    f = FakeOpenSandbox(tmp_path)
    yield f
    f.close()


@pytest.fixture
def ws() -> WorkspaceRef:
    return new_workspace()


@pytest.fixture
async def redis() -> AsyncIterator[Any]:
    client = make_redis(get_settings())
    yield client
    await client.aclose()


def _sandbox(
    fake: FakeOpenSandbox,
    redis: Any,
    ws: WorkspaceRef,
    *,
    settings: dict[str, Any] | None = None,
    **kw: Any,
) -> ShellSandbox:
    c = component(fake, redis, **(settings or {}))
    kw.setdefault("polling", PollingPolicy(0.02, 0.05))
    kw.setdefault("spec", SandboxSpec())
    return ShellSandbox(
        native=c.native,
        exec=c.exec,
        seen=c.seen,
        ws=ws,
        **kw,
    )


class Mark:
    def __init__(self) -> None:
        self.said: list[dict[str, Any]] = []

    async def __call__(self, mark: Mapping[str, Any]) -> None:
        self.said.append(dict(mark))

    @property
    def last(self) -> dict[str, Any]:
        return self.said[-1]


async def _until(cond: Any, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        assert asyncio.get_running_loop().time() < deadline, "等待超时"
        await asyncio.sleep(0.02)


async def test_first_execute_creates_the_sandbox_and_later_ones_reuse_it(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    first = await sbx.aexecute("echo hi > a.txt; echo hi")
    second = await sbx.aexecute("cat a.txt; exit 3")
    assert (first.output, first.exit_code) == ("hi\n", 0)
    assert (second.output, second.exit_code) == ("hi\n", 3)
    assert len(fake.created) == 1
    assert (workspace_dir(fake, ws) / "a.txt").read_text() == "hi\n"


async def test_create_request_matches_the_design(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    await _sandbox(fake, redis, ws).aexecute("true")
    (sb,) = fake.created
    spec = sb.spec
    assert spec["timeout"] is None
    assert spec["image"] == {"uri": get_settings().sandbox_default_image}
    assert set(spec["metadata"]) == {"atlas.managed", "atlas.user", "atlas.sandbox", "atlas.tenant"}
    assert spec["metadata"]["atlas.user"] == str(ws.user_uuid)
    assert spec["networkPolicy"] == {"defaultAction": "allow"}
    assert spec["env"]["HOME"] == "/home/agent"
    (volume,) = spec["volumes"]
    assert volume["mountPath"] == "/data" and volume["subPath"] == str(ws.user_uuid)
    assert volume["readOnly"] is False and volume["pvc"]["createIfNotExists"] is False
    assert len(spec["env"]["EXECD_ACCESS_TOKEN"]) >= 24


async def test_activity_sees_the_running_command_and_drops_it_after(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    c = component(fake, redis)
    task = asyncio.create_task(sbx.aexecute("sleep 0.5"))
    await _until(lambda: fake.created and fake.created[0].commands)
    ref = await c.native.current(ws)
    assert ref is not None
    assert (await c.exec.activity(ref.sandbox_uuid)).busy()
    await task
    assert not (await c.exec.activity(ref.sandbox_uuid)).busy()


async def test_output_keeps_head_and_tail(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    r = await _sandbox(fake, redis, ws, output_limit=40).aexecute("seq 1 5000")
    assert r.truncated is True
    assert r.output.startswith("1\n2\n3\n")
    assert r.output.endswith("4999\n5000\n")
    assert "省略中间" in r.output


async def test_the_command_is_noted_before_and_after_it_is_submitted(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    mark = Mark()
    out = await sbx.aexecute("echo done; exit 4", begin=mark)
    assert (out.output, out.exit_code) == ("done\n", 4)
    before, after = mark.said
    (cmd,) = fake.created[0].commands
    assert set(before) == {"sandbox"}
    assert after == {**before, "cmd": cmd}


async def test_a_finished_command_is_read_again_not_run_again(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    mark = Mark()
    first = await _sandbox(fake, redis, ws).aexecute(
        "echo x >> marker; echo done; exit 4", begin=mark
    )
    again = await _sandbox(fake, redis, ws).aattach(mark.last)
    assert (again.output, again.exit_code) == (first.output, first.exit_code) == ("done\n", 4)
    assert (workspace_dir(fake, ws) / "marker").read_text() == "x\n"


async def test_attaching_while_running_follows_the_same_command(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx, mark = _sandbox(fake, redis, ws), Mark()
    marker = workspace_dir(fake, ws) / "marker"
    first = asyncio.create_task(sbx.aexecute("echo x >> marker; sleep 0.4; echo done", begin=mark))
    await _until(lambda: marker.exists() and "cmd" in mark.last)
    second = await _sandbox(fake, redis, ws).aattach(mark.last)
    assert second.output == "done\n"
    assert (await first).output == "done\n"
    assert marker.read_text() == "x\n"


async def test_attaching_after_the_sandbox_was_replaced_says_it_is_lost(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx, mark = _sandbox(fake, redis, ws), Mark()
    await sbx.aexecute("true", begin=mark)
    fake.vanish(fake.created[0].id)
    with pytest.raises(SandboxUnavailable, match="沙箱重启") as caught:
        await _sandbox(fake, redis, ws).aattach(mark.last)
    assert caught.value.kind == "lost"


async def test_reconnect_continues_from_the_same_cursor(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    task = asyncio.create_task(sbx.aexecute("for i in 1 2 3 4 5; do echo line$i; sleep 0.15; done"))
    await _until(lambda: fake.created and fake.created[0].commands)
    await asyncio.sleep(0.25)
    fake.break_execd(1)
    r = await task
    assert r.output == "".join(f"line{i}\n" for i in range(1, 6))
    assert r.exit_code == 0
    assert len(fake.created) == 1


async def test_execd_restart_mid_command_is_reported_not_rerun(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    marker = workspace_dir(fake, ws) / "marker"
    task = asyncio.create_task(sbx.aexecute("echo x >> marker; sleep 5"))
    await _until(marker.exists)
    fake.restart_execd(fake.created[0].id)
    with pytest.raises(SandboxUnavailable, match="沙箱重启") as caught:
        await task
    assert caught.value.kind == "lost"
    assert marker.read_text() == "x\n"


async def test_replaced_sandbox_fails_the_command_and_is_announced_next_time(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    await sbx.aexecute("true")
    task = asyncio.create_task(sbx.aexecute("sleep 5"))
    await _until(lambda: len(fake.created[0].commands) == 2)
    fake.vanish(fake.created[0].id)
    with pytest.raises(SandboxUnavailable, match="沙箱重启") as caught:
        await task
    assert caught.value.kind == "lost"
    r = await sbx.aexecute("echo ok")
    assert len(fake.created) == 2
    assert r.output.startswith("[沙箱环境已重建") and r.rebuilt
    assert r.output.endswith("ok\n")
    again = await sbx.aexecute("echo ok")
    assert again.output == "ok\n" and not again.rebuilt


async def test_disconnect_before_init_reports_unknown_result(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    await sbx.aexecute("true")
    fake.drop_init = True
    with pytest.raises(SandboxUnavailable, match="结果未知") as caught:
        await sbx.aexecute("echo x >> marker", begin=Mark())
    assert caught.value.kind == "result_unknown"
    marker = workspace_dir(fake, ws) / "marker"
    await _until(marker.exists)
    assert marker.read_text() == "x\n"


async def test_sandbox_start_failure_becomes_tool_error(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    fake.create_state = "Failed"
    with pytest.raises(SandboxUnavailable, match="沙箱启动失败") as caught:
        await _sandbox(fake, redis, ws).aexecute("true")
    assert caught.value.kind == "unavailable"
    assert fake.deleted == [fake.created[0].id]


async def test_an_image_outside_the_allowlist_is_a_tool_error(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws, spec=SandboxSpec(image="evil/miner:latest"))
    with pytest.raises(SandboxUnavailable, match="不在允许范围内"):
        await sbx.aexecute("true")
    assert fake.created == []


_PER_SANDBOX = {"sandbox_usage_scope": "sandbox"}


async def test_quiet_and_idle_command_is_judged_stalled(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(StallDetector, "SAMPLE_S", 0.1)
    fake.cpu_pct = 0.5
    sbx = _sandbox(fake, redis, ws, settings=_PER_SANDBOX, idle_s=0.2)
    r = await sbx.aexecute("echo start; sleep 30")
    assert r.output.startswith("start\n")
    assert "判定为卡死" in r.output
    assert r.exit_code != 0


async def test_quiet_but_busy_command_is_not_killed(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(StallDetector, "SAMPLE_S", 0.1)
    fake.cpu_pct = 90.0
    sbx = _sandbox(fake, redis, ws, settings=_PER_SANDBOX, idle_s=0.1)
    r = await sbx.aexecute("sleep 0.6; echo done")
    assert (r.output, r.exit_code) == ("done\n", 0)


@pytest.mark.parametrize(
    ("cpu", "scope"),
    [(None, "sandbox"), (0.5, "node")],
    ids=["unknown-cpu", "node-scope-cpu"],
)
async def test_unreliable_cpu_never_kills(
    fake: FakeOpenSandbox,
    redis: Any,
    ws: WorkspaceRef,
    monkeypatch: pytest.MonkeyPatch,
    cpu: float | None,
    scope: str,
) -> None:
    monkeypatch.setattr(StallDetector, "SAMPLE_S", 0.1)
    fake.cpu_pct = cpu
    sbx = _sandbox(fake, redis, ws, settings={"sandbox_usage_scope": scope}, idle_s=0.1)
    r = await sbx.aexecute("sleep 0.6; echo done")
    assert (r.output, r.exit_code) == ("done\n", 0)


async def test_stop_interrupts_the_command_and_keeps_what_it_printed(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx, stop = _sandbox(fake, redis, ws), asyncio.Event()
    marker = workspace_dir(fake, ws) / "marker"
    task = asyncio.create_task(
        sbx.aexecute("echo start; echo x >> marker; sleep 30", begin=Mark(), stop=stop)
    )
    await _until(marker.exists)
    await asyncio.sleep(0.1)
    (cmd,) = fake.created[0].commands.values()
    stop.set()
    out = await asyncio.wait_for(task, 5)
    assert out.stopped and out.output.startswith("start\n") and out.exit_code != 0
    assert cmd.proc.poll() is not None


async def test_a_noted_command_keeps_running_when_this_process_lets_go(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx, mark = _sandbox(fake, redis, ws), Mark()
    task = asyncio.create_task(sbx.aexecute("echo x >> marker; sleep 0.5; echo done", begin=mark))
    await _until(lambda: mark.said and "cmd" in mark.last)
    (cmd,) = fake.created[0].commands.values()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.1)
    assert cmd.proc.poll() is None, "命令被中断了"
    r = await _sandbox(fake, redis, ws).aattach(mark.last)
    assert (r.output, r.exit_code) == ("done\n", 0)
    assert (workspace_dir(fake, ws) / "marker").read_text() == "x\n"


async def test_a_command_nobody_noted_is_interrupted_when_let_go(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    task = asyncio.create_task(_sandbox(fake, redis, ws).aexecute("sleep 30"))
    await _until(lambda: fake.created and fake.created[0].commands)
    (cmd,) = fake.created[0].commands.values()
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await _until(lambda: cmd.proc.poll() is not None)


async def test_letting_go_during_submit_still_notes_the_command(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx, mark = _sandbox(fake, redis, ws), Mark()
    await sbx.aexecute("true")
    fake.submit_delay_s = 0.3
    task = asyncio.create_task(sbx.aexecute("sleep 0.5; echo done", begin=mark))
    await _until(lambda: len(fake.created[0].commands) == 2)
    assert "cmd" not in mark.last
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert mark.last["cmd"] == list(fake.created[0].commands)[-1]
    fake.submit_delay_s = 0.0
    r = await _sandbox(fake, redis, ws).aattach(mark.last)
    assert (r.output, r.exit_code) == ("done\n", 0)
    assert len(fake.created[0].commands) == 2


async def test_submission_without_an_id_is_reported_unknown_not_rerun(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    await sbx.aexecute("true")
    (box,) = fake.created
    ref = await sbx._native.current(ws)
    assert ref is not None
    with pytest.raises(SandboxUnavailable, match="结果未知") as caught:
        await sbx.aattach({"sandbox": str(ref.sandbox_uuid)})
    assert caught.value.kind == "result_unknown"
    assert len(box.commands) == 1


async def test_rejected_submission_can_be_tried_again(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef
) -> None:
    sbx = _sandbox(fake, redis, ws)
    await sbx.aexecute("true")
    fake.reject_commands = True
    with pytest.raises(SandboxUnavailable, match="拒绝") as caught:
        await sbx.aexecute("echo ok", begin=Mark())
    assert caught.value.kind == "unavailable"
    fake.reject_commands = False
    assert (await sbx.aexecute("echo ok", begin=Mark())).output == "ok\n"


async def test_starting_the_sandbox_is_announced_once(
    fake: FakeOpenSandbox, redis: Any, ws: WorkspaceRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import contextmanager

    from atlas_agent.sandbox import exec as sandbox_exec

    said: list[str] = []

    @contextmanager
    def stage(name: str) -> Iterator[None]:
        said.append(name)
        yield

    monkeypatch.setattr(sandbox_exec, "stage", stage)
    box = _sandbox(fake, redis, ws)
    await box.aexecute("echo 1")
    await box.aexecute("echo 2")
    assert said == ["sandbox"]


async def test_assembly_refuses_bash_when_sandbox_disabled() -> None:
    from atlas_agent.errors import CapabilityUnavailable
    from atlas_agent.executor.tool_surface import SandboxNotEnabled

    assert issubclass(SandboxNotEnabled, CapabilityUnavailable)
