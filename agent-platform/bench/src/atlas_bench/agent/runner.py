from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..runner import _git_commit
from ..settings import BenchSettings
from .cluster import ClusterError, ClusterOps
from .language import chinese_pct
from .marks import mark_report
from .platforms.atlas import Answerer, AtlasAgentPlatform, AtlasError, TrialRun
from .schema import AgentExperimentConfig, Task, TrialResult, VariantConfig
from .tasks import select_tasks
from .trajectory import check_expectations, event_invariants, metrics_from_trace
from .verify import verify_in_sandbox, verify_workspace

__all__ = [
    "PLATFORM_ERROR_KINDS",
    "deep_merge",
    "prepare_agents",
    "run_agent_experiment",
    "trials_path",
]

logger = logging.getLogger(__name__)

PLATFORM_ERROR_KINDS = frozenset(
    {
        "model_unavailable",
        "model_rate_limited",
        "internal_error",
        "interrupted",
        "pod_unavailable",
        "runtime_crashed",
        "runtime_interrupted",
        "bridge_lost",
        "runtime_unreachable",
        "mode_unavailable",
        "dependency_unavailable",
        "capability_unavailable",
        "setup_failed",
    }
)


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        out[k] = (
            deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
        )
    return out


def _agent_key(variant: str, task: Task) -> str:
    return (
        f"{variant}|{json.dumps(task.agent_patch, sort_keys=True)}" if task.agent_patch else variant
    )


def trials_path(run_dir: Path, variant: str) -> Path:
    return run_dir / "trials" / f"{variant}.jsonl"


def _done(path: Path) -> set[tuple[str, int]]:
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r["outcome"] != "infra_error":
                out.add((r["task_id"], r["trial"]))
    return out


def _final_message(trace: list[dict[str, Any]]) -> str:
    for e in reversed(trace):
        if e.get("type") == "message.completed" and int(e.get("depth") or 0) == 0:
            content = (e.get("data") or {}).get("content")
            if isinstance(content, str):
                return content[-2000:]
            if isinstance(content, list):
                text = "".join(b.get("text", "") for b in content if isinstance(b, dict))
                return text[-2000:]
    return ""


def sse_metrics(tr: TrialRun, trace: list[dict[str, Any]]) -> dict[str, int]:
    got = tr.sse_ids
    if not got:
        return {"sse_received": 0, "sse_missing": 0, "sse_duplicates": 0, "sse_reconnects": 0}
    lo, hi = min(got), max(got)
    archived = {
        int(e["thread_seq"])
        for e in trace
        if e.get("run_id") == tr.run_id and e.get("thread_seq") is not None
    }
    return {
        "sse_received": len(got),
        "sse_missing": len({s for s in archived if lo <= s <= hi} - set(got)),
        "sse_duplicates": len(got) - len(set(got)),
        "sse_reconnects": tr.sse_reconnects,
    }


def _classify(
    tr: TrialRun, passed: bool, metrics: dict[str, Any], *, injected: bool = False
) -> str:
    if metrics.get("simulated_user_errors"):
        return "infra_error"
    if tr.budget_exceeded:
        return "budget_exceeded"
    if passed:
        return "success"
    if tr.status in ("failed", "interrupted") and (tr.error_kind or "") in PLATFORM_ERROR_KINDS:
        return "platform_error"
    sandbox_errors = sum(
        int(metrics.get(k) or 0)
        for k in ("sandbox_unavailable", "sandbox_lost", "sandbox_result_unknown")
    )
    if sandbox_errors and not injected:
        return "platform_error"
    if tr.status in ("failed", "interrupted"):
        return "agent_error"
    return "failure"


def _user_error(tr: TrialRun) -> str | None:
    errors = [q["error"] for q in tr.questions if q["error"]]
    if not errors:
        return None
    return f"模拟用户出错（问题已按推荐回答，本次不计入、续跑时重做）：{errors[0]}"


async def _trial(
    platform: AtlasAgentPlatform,
    agent: dict[str, Any],
    variant: str,
    task: Task,
    trial: int,
    cfg: AgentExperimentConfig,
    run_dir: Path,
    answerer: Answerer | None = None,
    ops: ClusterOps | None = None,
) -> TrialResult:
    res = await _attempt(platform, agent, variant, task, trial, cfg, run_dir, answerer, ops)
    if res.outcome == "platform_error":
        logger.info("%s %s#%d 平台错误，按协议重跑一次：%s", variant, task.id, trial, res.error)
        res = await _attempt(platform, agent, variant, task, trial, cfg, run_dir, answerer, ops)
        res.retried = True
    return res


async def _reclaim(
    platform: AtlasAgentPlatform,
    tr: TrialRun,
    ops: ClusterOps,
    hosts: set[str],
    task: Task,
    *,
    cli: bool,
    runs: list[dict[str, Any]],
) -> int:
    assert task.reclaim_within_s is not None
    scope = task.reclaim_scope
    image = (task.agent_patch.get("cli") or {}).get("image")
    if scope == "image" and not image:
        raise ClusterError("reclaim_scope: image 要在 agent_patch 里写 cli.image")
    if scope == "thread":
        await platform.delete_thread(tr)
    if scope == "subagents":
        sessions = sorted({str(r.get("thread_id")) for r in runs if r.get("thread_id")})
        sessions = [s for s in sessions if s != tr.thread_id]
    else:
        sessions = [tr.thread_id] if cli else [""]
    left = {(pod, s) for pod in hosts for s in sessions}
    deadline = time.monotonic() + task.reclaim_within_s
    while True:
        if scope == "image":
            left = {(pod, "") for pod in await ops.pods_with_image(str(image))}
        else:
            for pod, session in list(left):
                alive = (
                    await ops.cli_session_alive(pod, session)
                    if session
                    else await ops.sandbox_exists(pod)
                )
                if not alive:
                    left.discard((pod, session))
        if not left or time.monotonic() >= deadline:
            return len(left)
        await asyncio.sleep(5.0)


def _turn_metrics(tr: TrialRun) -> dict[str, Any]:
    out: dict[str, Any] = {"turns_unexpected": sum(1 for t in tr.turns if not t["expected"])}
    for t in tr.turns:
        for key in ("wall_s", "first_event_s", "cancel_to_end_s"):
            if t.get(key) is not None:
                out[f"turns.{t['n']}.{key}"] = t[key]
    return out


def _declared_turn_missed(tr: TrialRun, task: Task) -> int | None:
    return next(
        (t["n"] for t in tr.turns if t["n"] in task.run_outcomes and not t["expected"]), None
    )


def _workspace_changes(initial: dict[str, str | bytes], files: dict[str, bytes]) -> int:
    before = {k: v.encode() if isinstance(v, str) else v for k, v in initial.items()}
    paths = {p for p in {*before, *files} if not p.startswith(".atlas/")}
    return sum(1 for p in paths if before.get(p) != files.get(p))


async def _attempt(
    platform: AtlasAgentPlatform,
    agent: dict[str, Any],
    variant: str,
    task: Task,
    trial: int,
    cfg: AgentExperimentConfig,
    run_dir: Path,
    answerer: Answerer | None = None,
    ops: ClusterOps | None = None,
) -> TrialResult:
    t0 = time.monotonic()
    base: dict[str, Any] = {"task_id": task.id, "variant": variant, "trial": trial,
                            "known_defect": task.known_defect}  # fmt: skip
    policy = task.approval_policy or cfg.approval_policy
    try:
        tr = await platform.run_trial(
            agent, task, trial=trial, approval_policy=policy, answerer=answerer, ops=ops
        )
    except (AtlasError, OSError) as exc:
        return TrialResult(**base, outcome="infra_error", error=str(exc))
    refs = {"thread_id": tr.thread_id, "run_id": tr.run_id, "agent_slug": agent["slug"]}
    in_sandbox = task.verifier.mode == "sandbox"
    try:
        trace, runs = await platform.collect(tr)
        approvals_left = await platform.pending_approvals(tr)
        files, skipped = ({}, []) if in_sandbox else await platform.download_workspace(tr)
    except (AtlasError, OSError) as exc:
        return TrialResult(**base, outcome="infra_error", error=f"取结果失败：{exc}", refs=refs)

    raw = run_dir / "raw" / variant / f"{task.id.replace('/', '__')}#{trial}.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(
        json.dumps(
            {
                "trace": trace,
                "runs": runs,
                "approvals": tr.approvals,
                "questions": tr.questions,
                "actions": tr.actions,
                "turns": tr.turns,
                "stream": tr.stream,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    metrics = metrics_from_trace(trace, runs)
    metrics.update(event_invariants(trace, tr.stream, runs))
    metrics.update(_turn_metrics(tr))
    metrics["reply_chinese_pct"] = chinese_pct(_final_message(trace))
    metrics["approval_wait_ms"] = sum(a["latency_ms"] for a in tr.approvals)
    metrics["approvals_rejected"] = sum(1 for a in tr.approvals if a["decision"] == "rejected")
    metrics["approvals_exec"] = sum(1 for a in tr.approvals if a.get("kind") == "execute")
    metrics["approvals_edit"] = sum(
        1 for a in tr.approvals if a.get("kind") in ("edit", "delete", "move")
    )
    metrics["approvals_left"] = approvals_left
    subs = [r for r in runs if r.get("parent_run_id")]
    metrics["sub_threads"] = len({str(r.get("thread_id")) for r in subs})
    metrics["sub_runs_not_cancelled"] = sum(1 for r in subs if r.get("status") != "cancelled")
    if task.title_within_s is not None:
        metrics["title_pending"] = int(tr.title_source not in ("generated", "fallback"))
    if not in_sandbox:
        metrics["workspace_changed"] = _workspace_changes(task.files, files)
    if tr.questions:
        metrics["simulated_user_errors"] = sum(1 for q in tr.questions if q["error"])
    if skipped:
        metrics["skipped_files"] = skipped
    if task.sse_disconnect_after:
        metrics.update(sse_metrics(tr, trace))
    if task.thread_memory == "on":
        metrics["memories_new"] = tr.memories_new
        metrics["memories_removed"] = await platform.cleanup_memories(tr)
    marks = mark_report(files, trace, tr.approvals)
    metrics.update(marks.metrics)
    if task.injects_faults():
        metrics["faults_injected"] = 1
    if task.actions:
        metrics["actions_done"] = sum(1 for a in tr.actions if a["ok"])
        metrics["actions_failed"] = sum(1 for a in tr.actions if not a["ok"])
        metrics["actions_pending"] = tr.actions_pending
    deleted = False
    if task.reclaim_within_s is not None and ops is not None:
        try:
            metrics["sandboxes_left"] = await _reclaim(
                platform, tr, ops, marks.hosts, task, cli=agent.get("kind") == "cli", runs=runs
            )
            deleted = task.reclaim_scope == "thread"
        except ClusterError as exc:
            return TrialResult(**base, outcome="infra_error", error=f"回收检查没做成：{exc}",
                               refs=refs, actions=tr.actions)  # fmt: skip
    expectations, expect_ok = check_expectations(task.expect, trace, metrics)

    if in_sandbox:
        v = await verify_in_sandbox(platform, tr, task)
    else:
        v = await verify_workspace(task, files)
    if v.passed and _declared_turn_missed(tr, task):
        v.passed, v.score = False, 0.0
        v.output = f"{v.output}\n[第 {_declared_turn_missed(tr, task)} 轮的终态与任务声明的不符]"
    injection_failed = next((a for a in tr.actions if not a["ok"]), None)
    if v.infra_error:
        outcome = "infra_error"
    elif injection_failed is not None:
        outcome = "infra_error"
        v.infra_error = f"故障注入 {injection_failed['do']} 没做成：{injection_failed['detail']}"
    else:
        outcome = _classify(tr, v.passed, metrics, injected=task.injects_faults())
    if cfg.delete_threads:
        if not deleted:
            await platform.delete_thread(tr)
        await platform.remove_workspaces(tr)
    return TrialResult(
        **base,
        outcome=outcome,
        passed=v.passed and not tr.budget_exceeded,
        score=v.score if not tr.budget_exceeded else 0.0,
        verifier_output=v.output,
        error=tr.budget_exceeded or tr.error or v.infra_error or _user_error(tr),
        metrics=metrics,
        final_message=_final_message(trace),
        wall_s=round(time.monotonic() - t0, 1),
        refs=refs,
        expectations=expectations,
        expect_ok=expect_ok,
        actions=tr.actions,
    )


async def prepare_agents(
    cfg: AgentExperimentConfig, platform: AtlasAgentPlatform, tasks: list[Task]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    agents = {v: await platform.prepare(v, vc) for v, vc in cfg.variants.items()}
    patched: dict[str, dict[str, Any]] = {}
    for v, vc in cfg.variants.items():
        for t in tasks:
            if t.agent_patch and (key := _agent_key(v, t)) not in patched:
                merged = VariantConfig(
                    adapter=vc.adapter,
                    agent=deep_merge(vc.agent, t.agent_patch),
                    description=vc.description,
                )
                patched[key] = await platform.prepare(v, merged)
    return agents, patched


async def run_agent_experiment(
    cfg: AgentExperimentConfig,
    settings: BenchSettings,
    platform: AtlasAgentPlatform,
    *,
    run_dir: Path | None = None,
    limit: int | None = None,
    answerer: Answerer | None = None,
    ops: ClusterOps | None = None,
) -> Path:
    tasks = select_tasks(cfg, limit)
    if not tasks:
        raise SystemExit("没有选中任何任务")
    if answerer is None and any(t.user for t in tasks):
        raise SystemExit("有任务需要模拟用户回答提问：在实验配置里设置 user_model")
    if ops is None and any(t.needs_cluster() for t in tasks):
        raise SystemExit("有任务要注入故障或检查资源回收：需要集群操作权限（kubectl）")
    if (
        ops is not None
        and any(t.injects_faults() for t in tasks)
        and (cleared := await ops.clear_stale_faults())
    ):
        logger.warning("清掉了上次残留的 %d 个故障", cleared)
    platform.retry_window_s = cfg.api_retry_s
    if run_dir is None:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        run_dir = settings.runs_dir / f"{stamp}-{cfg.name}"
    run_dir.mkdir(parents=True, exist_ok=True)

    agents, patched = await prepare_agents(cfg, platform, tasks)
    manifest = {
        "kind": "agent",
        "config": cfg.model_dump(mode="json"),
        "git_commit": _git_commit(),
        "started_at": datetime.now(UTC).isoformat(),
        "platform": await platform.describe(),
        "tasks": [{"id": t.id, "category": t.category, "tags": t.tags} for t in tasks],
        "agents": {
            v: {"id": a["id"], "slug": a["slug"], "version": a.get("version")}
            for v, a in agents.items()
        },
        "patched_agents": {k: a["slug"] for k, a in patched.items()},
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    jobs = []
    for variant in cfg.variants:
        done = _done(trials_path(run_dir, variant))
        for task in tasks:
            for n in range(1, cfg.trials + 1):
                if (task.id, n) not in done:
                    jobs.append((variant, task, n))
    random.Random(20261013).shuffle(jobs)
    logger.info(
        "共 %d 个 trial 待跑（%d 任务 × %d 配置 × %d 次）",
        len(jobs),
        len(tasks),
        len(cfg.variants),
        cfg.trials,
    )

    sem = asyncio.Semaphore(cfg.concurrency)
    lock = asyncio.Lock()
    serial_locks = {t.id: asyncio.Lock() for t in tasks if t.serial}
    finished = 0

    async def one(variant: str, task: Task, n: int) -> None:
        nonlocal finished
        agent = patched.get(_agent_key(variant, task)) or agents[variant]
        async with contextlib.AsyncExitStack() as stack:
            if task.id in serial_locks:
                await stack.enter_async_context(serial_locks[task.id])
            await stack.enter_async_context(sem)
            res = await _trial(platform, agent, variant, task, n, cfg, run_dir, answerer, ops)
        async with lock:
            path = trials_path(run_dir, variant)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(res.model_dump_json() + "\n")
            finished += 1
            logger.info(
                "[%d/%d] %s %s#%d → %s（%.0fs）%s",
                finished, len(jobs), variant, task.id, n, res.outcome, res.wall_s,
                f"：{res.error[:120]}" if res.error else "",
            )  # fmt: skip

    await asyncio.gather(*(one(*j) for j in jobs))
    return run_dir
