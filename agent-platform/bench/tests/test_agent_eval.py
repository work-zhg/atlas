from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from atlas_bench.agent.platforms.atlas import AtlasAgentPlatform, AtlasError
from atlas_bench.agent.report import write_agent_report
from atlas_bench.agent.schema import AgentExperimentConfig, Task, TrialResult, VariantConfig
from atlas_bench.agent.tasks import load_suite
from atlas_bench.agent.trajectory import metrics_from_trace
from atlas_bench.agent.verify import verify_workspace
from fake_docker import FakeDocker

BENCH_HEADERS = {"X-Uid": "00000000-0000-0000-0000-0000000000be", "X-Caller-App": "bench"}


def test_demo_suite_loads() -> None:
    tasks = load_suite("demo")
    assert len(tasks) == 7
    ids = {t.id for t in tasks}
    assert "demo/fix-bug" in ids and "demo/wordfreq" in ids
    fix = next(t for t in tasks if t.id == "demo/fix-bug")
    assert set(fix.files) == {"calc.py", "test_calc.py"}
    for t in tasks:
        assert (Path(t.dir) / "verifier" / "verify.py").exists(), t.id
        assert not any(p.startswith(("verifier/", "solution/")) for p in t.files)


@pytest.mark.parametrize(
    "task",
    [
        *load_suite("demo"),
        *load_suite("atlas-eng"),
        *load_suite("clarify"),
        *load_suite("language"),
        *load_suite("sandbox-eng"),
        *load_suite("cli-eng"),
    ],
    ids=lambda t: t.id,
)
def test_verifier_rejects_initial_and_accepts_solution(task: Task, docker: FakeDocker) -> None:
    initial = {k: v.encode() if isinstance(v, str) else v for k, v in task.files.items()}
    bad = asyncio.run(verify_workspace(task, initial))
    assert bad.infra_error is None, bad.output
    if "no-output" in task.tags:
        assert bad.passed, bad.output
        return
    assert not bad.passed, bad.output

    sol_dir = Path(task.dir) / "solution"
    solved = dict(initial)
    for p in sol_dir.rglob("*"):
        if p.is_file():
            solved[p.relative_to(sol_dir).as_posix()] = p.read_bytes()
    t = task
    if (sol_dir / "make.py").exists():
        cmd = f"python make.py && {task.verifier.command}"
        t = task.model_copy(update={"verifier": task.verifier.model_copy(update={"command": cmd})})
    good = asyncio.run(verify_workspace(t, solved))
    assert good.passed and good.score == 1.0, good.output


def test_metrics_from_trace() -> None:
    ev = [
        {"type": "tool.started", "data": {"name": "execute", "args": {"command": "ls"}}},
        {"type": "approval.required", "data": {}},
        {
            "type": "tool.completed",
            "data": {"name": "execute", "result": "x\n[Command failed with exit code 2]"},
        },
        {"type": "tool.started", "data": {"name": "execute", "args": {"command": "ls"}}},
        {"type": "tool.completed", "data": {"name": "execute", "result": "ok"}},
        {"type": "tool.started", "data": {"name": "read_file", "args": {"path": "a"}}},
        {"type": "tool.failed", "data": {"name": "read_file"}},
        {"type": "context.compacted", "data": {}},
    ]  # fmt: skip
    m = metrics_from_trace(ev, [{"total_tokens": 100, "input_tokens": 80}, {"total_tokens": 50}])
    assert m["tool_calls"] == 3 and m["shell_calls"] == 2 and m["shell_failures"] == 1
    assert m["tool_errors"] == 1 and m["repeated_calls"] == 1 and m["approvals"] == 1
    assert m["compactions"] == 1 and m["total_tokens"] == 150 and m["runs"] == 2
    assert m["by_tool"] == {"execute": 2, "read_file": 1}


def _cfg() -> AgentExperimentConfig:
    return AgentExperimentConfig(
        name="t",
        suites=["demo"],
        trials=2,
        variants={
            "a": VariantConfig(agent={"model": {"model": "m"}, "tool_names": ["bash"]}),
            "b": VariantConfig(agent={"model": {"model": "m"}}),
        },
        comparisons=[("a", "b")],
    )


def test_report_counts_infra_errors_separately(tmp_path: Path) -> None:
    cfg = _cfg()
    tasks = [
        {"id": "demo/x", "category": "code", "tags": []},
        {"id": "demo/y", "category": "data", "tags": []},
    ]
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "config": cfg.model_dump(mode="json"),
                "git_commit": "abc",
                "started_at": "now",
                "tasks": tasks,
                "agents": {"a": {"slug": "bench-a"}, "b": {"slug": "bench-b"}},
            }
        )
    )
    rows = {
        "a": [
            ("demo/x", 1, "success"),
            ("demo/x", 2, "success"),
            ("demo/y", 1, "failure"),
            ("demo/y", 2, "infra_error"),
        ],
        "b": [
            ("demo/x", 1, "failure"),
            ("demo/x", 2, "failure"),
            ("demo/y", 1, "failure"),
            ("demo/y", 2, "failure"),
        ],
    }
    (tmp_path / "trials").mkdir()
    for v, rs in rows.items():
        lines = [
            TrialResult(
                task_id=t, variant=v, trial=n, outcome=o, passed=o == "success",
                score=1.0 if o == "success" else 0.0, metrics={"tool_calls": 4, "tool_errors": 1},
            ).model_dump_json()
            for t, n, o in rs
        ]  # fmt: skip
        (tmp_path / "trials" / f"{v}.jsonl").write_text("\n".join(lines) + "\n")
    md, page = write_agent_report(tmp_path)
    summary = json.loads((tmp_path / "summary.json").read_text())
    a = summary["variants"]["a"]
    assert a["success"]["mean"] == 0.5 and a["outcomes"]["infra_error"] == 1
    assert a["pass_all_k"] == 0.5 and a["tool_error_rate"] == 0.25
    assert summary["comparisons"][0]["diff"]["mean"] == -0.5
    text = md.read_text()
    assert "主要结果" in text and "失败明细" in text and "平台错误" in text
    assert page.exists()


class _FakeAtlas:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.uploads: dict[str, bytes] = {}
        self.approved: list[str] = []
        self.polls = 0
        self.threads: list[dict] = []
        self.removed_dirs: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        m, p = request.method, request.url.path
        assert "authorization" not in request.headers
        assert request.headers.get("x-caller-app") == "bench" and request.headers.get("x-uid")
        self.calls.append((m, p))
        if (m, p) == ("GET", "/v1/me"):
            return httpx.Response(200, json={"name": "atlas-bench", "account": "atlas-bench"})
        if (m, p) == ("GET", "/v1/agents"):
            return httpx.Response(200, json={"data": []})
        if (m, p) == ("POST", "/v1/agents"):
            body = json.loads(request.content)
            return httpx.Response(201, json={"id": "ag-1", "slug": body["slug"], "version": 1})
        if (m, p) == ("POST", "/v1/agents/ag-1/status"):
            assert json.loads(request.content) == {"status": "enabled"}
            return httpx.Response(
                200, json={"id": "ag-1", "slug": "bench-native-x", "status": "enabled"}
            )
        if (m, p) == ("POST", "/v1/threads"):
            self.threads.append(json.loads(request.content))
            return httpx.Response(201, json={"id": "th-1"})
        if (m, p) == ("POST", "/v1/workspace/delete"):
            self.removed_dirs += json.loads(request.content)["paths"]
            return httpx.Response(204)
        if m == "PUT" and p == "/v1/threads/th-1/files":
            self.uploads[request.url.params["path"]] = request.content
            return httpx.Response(201, json={})
        if (m, p) == ("POST", "/v1/threads/th-1/runs"):
            assert request.headers.get("Idempotency-Key")
            return httpx.Response(
                202, json={"run_id": "run-1", "message_id": "m", "status": "queued"}
            )
        if (m, p) == ("GET", "/v1/threads/th-1/events"):
            ev = {
                "type": "approval.required",
                "run_id": "run-1",
                "data": {"approval_id": "ap-1", "tool_name": "execute"},
            }
            return httpx.Response(200, text=f"id: 3\ndata: {json.dumps(ev)}\n\n")
        if m == "POST" and p == "/v1/runs/run-1/approvals/ap-1":
            self.approved.append(json.loads(request.content)["decision"])
            return httpx.Response(200, json={})
        if (m, p) == ("GET", "/v1/runs/run-1"):
            self.polls += 1
            status = "succeeded" if self.polls >= 2 else "running"
            return httpx.Response(
                200, json={"status": status, "total_tokens": 10, "input_tokens": 8}
            )
        if (m, p) == ("GET", "/v1/runs/run-1/trace"):
            done = {"run_id": "run-1", "type": "message.completed", "depth": 0}
            return httpx.Response(200, json={"data": [{**done, "data": {"content": "done"}}]})
        if (m, p) == ("GET", "/v1/threads/th-1/files"):
            listing = [{"path": "out.txt", "size": 2}, {"path": "huge.bin", "size": 10**8}]
            return httpx.Response(200, json={"data": listing})
        if (m, p) == ("GET", "/v1/threads/th-1/files/download"):
            return httpx.Response(200, content=b"hi")
        return httpx.Response(404, json={"message": f"unexpected {m} {p}"})


async def test_atlas_adapter_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_POLL_S", 0.05)
    fake = _FakeAtlas()
    plat = AtlasAgentPlatform(
        "http://atlas", BENCH_HEADERS, transport=httpx.MockTransport(fake.handler)
    )
    try:
        agent = await plat.prepare("native", VariantConfig(agent={"model": {"model": "m"}}))
        assert agent["slug"].startswith("bench-native-")
        task = Task(id="demo/x", suite="demo", instruction="do it", files={"a.py": "print(1)"})
        tr = await plat.run_trial(agent, task, trial=1, approval_policy="approve_all")
        trace, runs = await plat.collect(tr)
        files, skipped = await plat.download_workspace(tr)
    finally:
        await plat.aclose()
    assert ("POST", "/v1/agents/ag-1/status") in fake.calls
    assert tr.status == "succeeded" and tr.run_id == "run-1"
    assert fake.uploads == {"a.py": b"print(1)"}
    assert fake.approved == ["approved"] and tr.approvals[0]["tool"] == "execute"
    assert trace[0]["data"]["content"] == "done" and runs[0]["total_tokens"] == 10
    assert files == {"out.txt": b"hi"} and skipped == ["huge.bin"]


async def test_each_trial_gets_its_own_workspace_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_POLL_S", 0.05)
    fake = _FakeAtlas()
    plat = AtlasAgentPlatform(
        "http://atlas", BENCH_HEADERS, transport=httpx.MockTransport(fake.handler)
    )
    try:
        agent = await plat.prepare("native", VariantConfig(agent={"model": {"model": "m"}}))
        task = Task(id="demo/x", suite="demo", instruction="do it")
        trials = []
        for n in (1, 1):
            fake.polls = 0
            trials.append(await plat.run_trial(agent, task, trial=n, approval_policy="approve_all"))
        await plat.remove_workspaces(trials[0])
    finally:
        await plat.aclose()
    dirs = [body["workspace_dir"] for body in fake.threads]
    assert len(set(dirs)) == 2
    assert all(d.startswith(f"bench/{agent['slug']}/demo/x-1-") for d in dirs)
    assert trials[0].workspace_dirs == [dirs[0]] and fake.removed_dirs == [dirs[0]]


async def test_budget_exceeded_cancels_run(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_POLL_S", 0.05)
    fake = _FakeAtlas()
    fake.polls = -(10**6)
    seen: list[Any] = []
    orig = fake.handler

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/runs/run-1/cancel":
            seen.append("cancel")
            return httpx.Response(200, json={})
        return orig(req)

    plat = AtlasAgentPlatform("http://atlas", BENCH_HEADERS, transport=httpx.MockTransport(handler))
    try:
        agent = await plat.prepare("v", VariantConfig(agent={}))
        task = Task(id="demo/x", suite="demo", instruction="x", budget={"wall_s": 0.2})
        tr = await plat.run_trial(agent, task, trial=1, approval_policy="approve_all")
    finally:
        await plat.aclose()
    assert tr.budget_exceeded and seen == ["cancel"]


async def test_token_budget_excludes_cache_hits(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_POLL_S", 0.05)
    task = Task(id="demo/x", suite="demo", instruction="x", budget={"max_tokens": 1_000})

    async def run_with(cache_read: int) -> Any:
        fake = _FakeAtlas()
        orig = fake.handler

        def handler(req: httpx.Request) -> httpx.Response:
            if (req.method, req.url.path) == ("GET", "/v1/runs/run-1"):
                fake.polls += 1
                status = "succeeded" if fake.polls >= 3 else "running"
                usage = {"total_tokens": 5_000, "cache_read_tokens": cache_read}
                return httpx.Response(200, json={"status": status, **usage})
            if req.url.path == "/v1/runs/run-1/cancel":
                return httpx.Response(200, json={})
            return orig(req)

        plat = AtlasAgentPlatform(
            "http://atlas", BENCH_HEADERS, transport=httpx.MockTransport(handler)
        )
        try:
            agent = await plat.prepare("v", VariantConfig(agent={}))
            return await plat.run_trial(agent, task, trial=1, approval_policy="approve_all")
        finally:
            await plat.aclose()

    assert (await run_with(cache_read=4_500)).budget_exceeded is None
    assert "token 预算" in str((await run_with(cache_read=0)).budget_exceeded)


async def test_poll_survives_port_forward_reconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_bench.agent.platforms.atlas as mod

    monkeypatch.setattr(mod, "_POLL_S", 0.05)
    monkeypatch.setattr(mod, "_GET_RETRY_S", 0.01)
    fake = _FakeAtlas()
    drops = iter([True, True, False])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/runs/run-1" and next(drops, False):
            raise httpx.ReadError("connection reset", request=req)
        return fake.handler(req)

    plat = AtlasAgentPlatform("http://atlas", BENCH_HEADERS, transport=httpx.MockTransport(handler))
    try:
        agent = await plat.prepare("v", VariantConfig(agent={}))
        task = Task(id="demo/x", suite="demo", instruction="x")
        tr = await plat.run_trial(agent, task, trial=1, approval_policy="approve_all")
    finally:
        await plat.aclose()
    assert tr.status == "succeeded"


async def test_non_get_is_not_resent_after_connection_drop() -> None:
    sent: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(req.method)
        raise httpx.ReadError("connection reset", request=req)

    plat = AtlasAgentPlatform("http://atlas", BENCH_HEADERS, transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(AtlasError, match="连接失败"):
            await plat._req("POST", "/v1/threads/th-1/runs", json={})
    finally:
        await plat.aclose()
    assert sent == ["POST"]


def test_deep_merge_recurses_dicts_and_replaces_lists() -> None:
    from atlas_bench.agent.runner import deep_merge

    base = {"model": {"model": "m", "provider": "p"}, "tool_names": ["a"], "limits": {"x": 1}}
    out = deep_merge(base, {"model": {"model": "n"}, "tool_names": ["b"], "limits": {"y": 2}})
    assert out == {
        "model": {"model": "n", "provider": "p"},
        "tool_names": ["b"],
        "limits": {"x": 1, "y": 2},
    }
    assert base["model"]["model"] == "m"


def test_approval_policies() -> None:
    from atlas_bench.agent.platforms.atlas import _decide

    assert [_decide("deny_first", i) for i in range(3)] == ["rejected", "approved", "approved"]
    assert _decide("deny_all", 5) == "rejected" and _decide("delay:30", 0) == "approved"


def test_max_parallel_subagents_and_sandbox_down() -> None:
    from atlas_bench.agent.trajectory import metrics_from_trace

    ev = [
        {"type": "subagent.started", "depth": 0, "data": {"subagent_run_id": "a"}},
        {"type": "subagent.started", "depth": 0, "data": {"subagent_run_id": "b"}},
        {
            "type": "subagent.finished",
            "depth": 0,
            "data": {"subagent_run_id": "a", "suspended": True},
        },
        {"type": "subagent.started", "depth": 0, "data": {"subagent_run_id": "c"}},
        {"type": "subagent.finished", "depth": 0, "data": {"subagent_run_id": "a"}},
        {
            "type": "tool.failed",
            "data": {"name": "execute", "result": "Error: Sandbox unavailable. 配额满"},
        },
    ]
    m = metrics_from_trace(ev, [])
    assert m["max_parallel_subagents"] == 3
    assert m["sandbox_unavailable"] == 1


def test_check_expectations() -> None:
    from atlas_bench.agent.schema import Expectation
    from atlas_bench.agent.trajectory import check_expectations

    ev = [
        {"type": "tool.started", "data": {"name": "tool_search"}},
        {"type": "tool.started", "data": {"name": "read_file"}},
        {"type": "context.compacted", "data": {}},
    ]
    exp = [
        Expectation(event="context.compacted", count=">=1"),
        Expectation(desc="用了 tool_search", event="tool.started", where={"name": "tool_search"}),
        Expectation(metric="max_parallel_subagents", count=">=2"),
    ]
    res, ok = check_expectations(exp, ev, {"max_parallel_subagents": 1})
    assert [r["ok"] for r in res] == [True, True, False] and ok is False
    assert res[1]["desc"] == "用了 tool_search" and res[2]["actual"] == 1
    assert check_expectations([], ev, {}) == ([], None)


def test_outcome_classification() -> None:
    from atlas_bench.agent.platforms.atlas import TrialRun
    from atlas_bench.agent.runner import _classify

    def tr(status: str, kind: str | None = None) -> TrialRun:
        return TrialRun(thread_id="t", status=status, error_kind=kind)

    assert _classify(tr("succeeded"), True, {}) == "success"
    assert _classify(tr("failed", "model_unavailable"), False, {}) == "platform_error"
    assert _classify(tr("failed", "limit_exceeded"), False, {}) == "agent_error"
    assert _classify(tr("succeeded"), False, {"sandbox_unavailable": 1}) == "platform_error"
    assert _classify(tr("succeeded"), False, {}) == "failure"


def test_sse_metrics_counts_gaps_and_duplicates_within_the_window() -> None:
    from atlas_bench.agent.platforms.atlas import TrialRun
    from atlas_bench.agent.runner import sse_metrics

    trace = [{"run_id": "r", "thread_seq": s} for s in (1, 2, 5, 6, 9, 12)]
    tr = TrialRun(thread_id="t", run_id="r", sse_ids=[2, 3, 4, 6, 6, 9], sse_reconnects=1)
    m = sse_metrics(tr, trace)
    assert m == {"sse_received": 6, "sse_missing": 1, "sse_duplicates": 1, "sse_reconnects": 1}


def test_compare_runs_flags_a_significant_drop(tmp_path: Path) -> None:
    from atlas_bench.agent.report import compare_runs

    def run_dir(name: str, passed: dict[str, list[bool]]) -> Path:
        d = tmp_path / name
        (d / "trials").mkdir(parents=True)
        tasks = [{"id": t, "category": "eng", "tags": []} for t in passed]
        cfg = {
            "name": name,
            "trials": 3,
            "approval_policy": "approve_all",
            "variants": {"v": {"agent": {}}},
        }
        manifest = {
            "config": cfg,
            "tasks": tasks,
            "agents": {"v": {"slug": "s"}},
            "git_commit": "x",
            "started_at": "",
        }
        (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        rows = [
            TrialResult(
                task_id=t,
                variant="v",
                trial=i + 1,
                outcome="success" if ok else "failure",
                passed=ok,
            )
            for t, oks in passed.items()
            for i, ok in enumerate(oks)
        ]
        (d / "trials" / "v.jsonl").write_text(
            "\n".join(r.model_dump_json() for r in rows), encoding="utf-8"
        )
        return d

    all_ok = {f"s/t{i}": [True] * 3 for i in range(10)}
    base = run_dir("base", all_ok)
    same = compare_runs(base, run_dir("same", all_ok))
    assert same["regression"] is False
    worse = compare_runs(base, run_dir("worse", {t: [False] * 3 for t in all_ok}))
    assert worse["regression"] is True and worse["variants"]["v"]["tasks_dropped"]
