from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from ..cluster import ClusterOps
from ..faults import FaultInjector
from ..marks import MARK_DIR, command_of
from ..schema import RunExpect, SimulatedUser, Task, VariantConfig

__all__ = ["AGENT_PREFIX", "AtlasAgentPlatform", "TrialRun"]

logger = logging.getLogger(__name__)

AGENT_PREFIX = "bench-"
WORKSPACE_ROOT = "bench"
_TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}
_POLL_S = 2.0
_GET_RETRY_S = 2.0
_MARK_WAIT_S = 30.0
_DOWNLOAD_MAX = 5 * 1024 * 1024
_TERMINAL_EVENTS = frozenset({"run.finished", "run.failed", "run.cancelled"})
_WORK_EVENTS = frozenset(
    {"message.delta", "thinking.delta", "tool.started", "todos.updated", "context.usage"}
)
_DRAIN_S = 20.0


class AtlasError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class Answerer(Protocol):
    async def answer(self, brief: str, questions: list[dict[str, Any]]) -> list[dict[str, Any]]: ...


@dataclass
class TrialRun:
    thread_id: str
    run_id: str = ""
    status: str = ""
    error: str | None = None
    error_kind: str | None = None
    budget_exceeded: str | None = None
    approvals: list[dict[str, Any]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)
    setup_threads: list[str] = field(default_factory=list)
    setup_error: str | None = None
    memories_before: set[str] | None = None
    memories_new: int = 0
    sse_ids: list[int] = field(default_factory=list)
    sse_reconnects: int = 0
    run_ids: list[str] = field(default_factory=list)
    workspace_dirs: list[str] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    actions_pending: int = 0
    stream: list[dict[str, Any]] = field(default_factory=list)
    stream_ended: set[str] = field(default_factory=set)
    first_work: dict[str, float] = field(default_factory=dict)
    turns: list[dict[str, Any]] = field(default_factory=list)
    cancelled_at: dict[str, float] = field(default_factory=dict)
    title_source: str | None = None


def _decide(policy: str, already: int) -> str:
    if policy == "deny_all" or (policy == "deny_first" and already == 0):
        return "rejected"
    return "approved"


def _keep(tr: TrialRun, event: dict[str, Any]) -> None:
    tr.stream.append(event)
    run_id = str(event.get("run_id") or "")
    if event.get("type") in _TERMINAL_EVENTS:
        tr.stream_ended.add(run_id)
    elif event.get("type") in _WORK_EVENTS:
        tr.first_work.setdefault(run_id, time.monotonic())


def _fingerprint(spec: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8]


def _run_headers(task: Task) -> dict[str, str]:
    key = f"bench-{uuid.uuid4().hex}"
    return {"Idempotency-Key": key, "Accept-Language": task.locale}


class AtlasAgentPlatform:
    name = "atlas"

    def __init__(
        self,
        base_url: str,
        headers: dict[str, str],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._headers = dict(headers)
        self._c = httpx.AsyncClient(
            base_url=self._base,
            headers=self._headers,
            timeout=60.0,
            trust_env=False,
            transport=transport,
        )
        self._transport = transport
        self._agents: dict[str, dict[str, Any]] = {}
        self.retry_window_s = 60.0

    async def aclose(self) -> None:
        await self._c.aclose()

    async def _req(self, method: str, path: str, *, retry: bool = False, **kw: Any) -> Any:
        retries = max(1, int(self.retry_window_s / _GET_RETRY_S))
        for attempt in range(retries + 1):
            try:
                r = await self._c.request(method, path, **kw)
                break
            except httpx.TransportError as exc:
                if (method != "GET" and not retry) or attempt == retries:
                    raise AtlasError(f"{method} {path} → 连接失败：{exc!r}") from exc
                await asyncio.sleep(_GET_RETRY_S)
        if r.status_code >= 400:
            try:
                detail = r.json().get("message") or r.text[:300]
            except ValueError:
                detail = r.text[:300]
            raise AtlasError(f"{method} {path} → {r.status_code}：{detail}", status=r.status_code)
        return None if r.status_code == 204 else r.json()

    async def describe(self) -> dict[str, Any]:
        me = await self._req("GET", "/v1/me")
        return {"base_url": self._base, "principal": me.get("name"), "account": me.get("account")}

    async def prepare(self, variant: str, cfg: VariantConfig) -> dict[str, Any]:
        slug = f"{AGENT_PREFIX}{variant}-{_fingerprint(cfg.agent)}".lower().replace("_", "-")[:64]
        if slug in self._agents:
            return self._agents[slug]
        page = await self._req("GET", "/v1/agents", params={"q": slug, "limit": 50})
        agent = next((a for a in page["data"] if a["slug"] == slug), None)
        if agent is None:
            agent = await self._req(
                "POST",
                "/v1/agents",
                json={
                    "slug": slug,
                    "name": f"bench:{variant}",
                    "description": cfg.description or "atlas-bench 自动创建的评测智能体，可删除",
                    "spec": cfg.agent,
                },
            )
            logger.info("建了评测智能体 %s", slug)
        if agent.get("status") != "enabled":
            agent = await self._req(
                "POST", f"/v1/agents/{agent['id']}/status", json={"status": "enabled"}
            )
        self._agents[slug] = agent
        return agent

    async def run_trial(
        self,
        agent: dict[str, Any],
        task: Task,
        *,
        trial: int,
        approval_policy: str,
        answerer: Answerer | None = None,
        ops: ClusterOps | None = None,
    ) -> TrialRun:
        workspace = _workspace_dir(agent, task, trial)
        thread = await self._req(
            "POST",
            "/v1/threads",
            json={
                "agent_id": agent["id"],
                "title": "" if task.title_within_s is not None else f"bench:{task.id}#{trial}",
                "memory": task.thread_memory,
                "workspace_dir": workspace,
            },
        )
        tr = TrialRun(thread_id=thread["id"], workspace_dirs=[workspace])
        if task.thread_memory == "on":
            if thread.get("memory") != "on":
                await self.delete_thread(tr)
                msg = (
                    "本题需要用户记忆，但评测服务账号的 memory_default 是 off："
                    "请在「服务账号」设置里把它打开"
                )
                raise AtlasError(msg)
            tr.memories_before = await self._memory_ids()
        if task.setup:
            await self._run_setup(agent, task, trial, tr)
            if tr.setup_error:
                tr.status, tr.error_kind, tr.error = "failed", "setup_failed", tr.setup_error
                return tr
        for path, content in task.files.items():
            await self._req(
                "PUT",
                f"/v1/threads/{tr.thread_id}/files",
                params={"path": path},
                content=content.encode("utf-8") if isinstance(content, str) else content,
            )
        faults = FaultInjector(task.actions, ops, _TrialSite(self, tr)) if task.actions else None
        listener = asyncio.create_task(
            self._approve_from_stream(
                tr, approval_policy, task.sse_disconnect_after, task.user, answerer, faults
            )
        )
        sent_at: dict[str, float] = {}
        try:
            if faults is not None:
                faults.start()
            for n, (text, wait_s) in enumerate(
                [(task.instruction, 0.0), *((t.text, t.wait_s) for t in task.turns)]
            ):
                if n:
                    if faults is not None:
                        await faults.settle()
                    if tr.budget_exceeded or wait_s > self._budget_left(tr, task):
                        break
                    await asyncio.sleep(wait_s)
                sent = time.monotonic()
                accepted = await self._req(
                    "POST",
                    f"/v1/threads/{tr.thread_id}/runs",
                    json={"content": [{"type": "text", "text": text}]},
                    headers=_run_headers(task),
                )
                tr.run_ids.append(accepted["run_id"])
                tr.run_id = tr.run_id or accepted["run_id"]
                sent_at[accepted["run_id"]] = sent
                await self._wait(tr, task, accepted["run_id"], n + 1, sent)
                if tr.budget_exceeded:
                    break
            if task.title_within_s is not None and not tr.budget_exceeded:
                await self._await_title(tr, task.title_within_s)
            await self._drain(tr)
            for turn in tr.turns:
                first = tr.first_work.get(turn["run_id"])
                if first is not None:
                    turn["first_event_s"] = round(first - sent_at[turn["run_id"]], 1)
        finally:
            listener.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await listener
            if faults is not None:
                await faults.close()
                tr.actions, tr.actions_pending = faults.records, faults.pending()
        return tr

    @staticmethod
    def _budget_left(tr: TrialRun, task: Task) -> float:
        return task.budget.wall_s - (time.monotonic() - tr.started)

    async def _wait(self, tr: TrialRun, task: Task, run_id: str, n: int, sent: float) -> None:
        while True:
            run = await self._req("GET", f"/v1/runs/{run_id}")
            tr.status = status = run["status"]
            if status in _TERMINAL:
                kind, message = run.get("error_kind"), run.get("error_message")
                expect = task.run_outcomes.get(n) or RunExpect()
                expected = expect.matches(status, kind, message)
                tr.turns.append(
                    {
                        "n": n,
                        "run_id": run_id,
                        "status": status,
                        "error_kind": kind,
                        "error": (message or "")[:300],
                        "expected": expected,
                        "wall_s": round(time.monotonic() - sent, 1),
                        "first_event_s": None,
                        "cancel_to_end_s": (
                            round(time.monotonic() - tr.cancelled_at[run_id], 1)
                            if run_id in tr.cancelled_at
                            else None
                        ),
                    }
                )
                if status in ("failed", "interrupted") and tr.error is None and not expected:
                    tr.error_kind = kind or status
                    tr.error = f"{tr.error_kind}：{message or ''}"
                return
            elapsed = time.monotonic() - tr.started
            over = None
            if elapsed > task.budget.wall_s:
                over = f"超过时间预算 {task.budget.wall_s:.0f}s"
            elif _billable(run) > task.budget.max_tokens:
                over = f"超过 token 预算 {task.budget.max_tokens}（不含缓存命中）"
            if over:
                tr.budget_exceeded = over
                wall = round(time.monotonic() - sent, 1)
                tr.turns.append({"n": n, "run_id": run_id, "status": "budget_exceeded",
                                 "expected": False, "wall_s": wall})  # fmt: skip
                with contextlib.suppress(AtlasError):
                    await self._req("POST", f"/v1/runs/{run_id}/cancel")
                return
            await asyncio.sleep(_POLL_S)

    async def _await_title(self, tr: TrialRun, within_s: float) -> None:
        until = time.monotonic() + within_s
        while True:
            thread = await self._req("GET", f"/v1/threads/{tr.thread_id}")
            tr.title_source = str(thread.get("title_source") or "")
            if tr.title_source != "pending" or time.monotonic() > until:
                return
            await asyncio.sleep(_POLL_S)

    async def _drain(self, tr: TrialRun) -> None:
        until = time.monotonic() + _DRAIN_S
        while not set(tr.run_ids) <= tr.stream_ended and time.monotonic() < until:
            await asyncio.sleep(0.2)

    async def _approve_from_stream(
        self,
        tr: TrialRun,
        policy: str,
        disconnect_after: int | None = None,
        user: SimulatedUser | None = None,
        answerer: Answerer | None = None,
        faults: FaultInjector | None = None,
    ) -> None:
        cursor = 0
        decided: set[str] = set()
        approvals = 0
        delay = float(policy.split(":", 1)[1]) if policy.startswith("delay:") else 0.0
        submitting: set[asyncio.Task[None]] = set()
        try:
            while True:
                try:
                    async with (
                        httpx.AsyncClient(
                            base_url=self._base,
                            headers=self._headers,
                            timeout=httpx.Timeout(30.0, read=None),
                            trust_env=False,
                            transport=self._transport,
                        ) as client,
                        client.stream(
                            "GET",
                            f"/v1/threads/{tr.thread_id}/events",
                            params={"after_seq": cursor},
                        ) as resp,
                    ):
                        async for line in resp.aiter_lines():
                            if line.startswith("id:"):
                                with contextlib.suppress(ValueError):
                                    cursor = int(line[3:].strip())
                                    tr.sse_ids.append(cursor)
                                if (
                                    disconnect_after
                                    and not tr.sse_reconnects
                                    and len(tr.sse_ids) >= disconnect_after
                                ):
                                    tr.sse_reconnects += 1
                                    break
                            if not line.startswith("data:"):
                                continue
                            try:
                                event = json.loads(line[5:].strip())
                            except ValueError:
                                continue
                            if not isinstance(event, dict):
                                continue
                            _keep(tr, event)
                            if faults is not None:
                                faults.observe(event)
                            if event.get("type") != "approval.required":
                                continue
                            data = event.get("data") or {}
                            aid = str(data.get("approval_id") or "")
                            if not aid or aid in decided:
                                continue
                            decided.add(aid)
                            if data.get("approval_kind") == "question":
                                await self._answer_question(tr, event, data, user, answerer)
                                continue
                            decision = _decide(policy, approvals)
                            approvals += 1
                            task = asyncio.create_task(
                                self._approve(tr, event, data, decision, delay)
                            )
                            submitting.add(task)
                            task.add_done_callback(submitting.discard)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("会话事件流断开：%s", exc)
                await asyncio.sleep(2.0 if tr.sse_reconnects else 1.0)
        finally:
            for task in submitting:
                task.cancel()

    async def _approve(
        self,
        tr: TrialRun,
        event: dict[str, Any],
        data: dict[str, Any],
        decision: str,
        delay: float,
    ) -> None:
        t0 = time.monotonic()
        if delay:
            await asyncio.sleep(delay)
        outcome = decision
        try:
            await self._req(
                "POST",
                f"/v1/runs/{event['run_id']}/approvals/{data['approval_id']}",
                json={"decision": decision},
                retry=True,
            )
        except AtlasError as exc:
            outcome = "conflict" if exc.status == 409 else "error"
            logger.info("审批 %s 的决定没有生效：%s", data["approval_id"], exc)
        given = data.get("args")
        args = given if isinstance(given, dict) else {}
        tr.approvals.append(
            {
                "approval_id": str(data["approval_id"]),
                "run_id": str(event.get("run_id") or ""),
                "tool": data.get("tool_name"),
                "command": command_of(args),
                "kind": str(args.get("kind") or ""),
                "decision": outcome,
                "latency_ms": int((time.monotonic() - t0) * 1000),
            }
        )

    async def _answer_question(
        self,
        tr: TrialRun,
        event: dict[str, Any],
        data: dict[str, Any],
        user: SimulatedUser | None,
        answerer: Answerer | None,
    ) -> None:
        questions = (data.get("args") or {}).get("questions") or []
        url = f"/v1/runs/{event['run_id']}/approvals/{data['approval_id']}"
        t0 = time.monotonic()
        record: dict[str, Any] = {
            "n": len(questions),
            "headers": [q.get("header") for q in questions],
            "answers": None,
            "by": "recommended",
            "error": None,
        }
        if user is not None and answerer is not None:
            try:
                answers = await answerer.answer(user.brief, questions)
                await self._req("POST", url, json={"decision": "approved", "answers": answers})
                record.update(answers=answers, by="simulated")
            except Exception as exc:
                record["error"] = str(exc)[:300]
        if record["by"] == "recommended":
            await self._req("POST", url, json={"decision": "approved"})
        record["latency_ms"] = int((time.monotonic() - t0) * 1000)
        tr.questions.append(record)

    async def _run_setup(self, agent: dict[str, Any], task: Task, trial: int, tr: TrialRun) -> None:
        workspace = f"{tr.workspace_dirs[0]}-setup" if tr.workspace_dirs else None
        thread = await self._req(
            "POST",
            "/v1/threads",
            json={
                "agent_id": agent["id"],
                "title": f"bench:{task.id}#{trial}:setup",
                "memory": task.thread_memory,
                **({"workspace_dir": workspace} if workspace else {}),
            },
        )
        tr.setup_threads.append(thread["id"])
        if workspace:
            tr.workspace_dirs.append(workspace)
        deadline = time.monotonic() + task.budget.wall_s
        setup_tr = TrialRun(thread_id=thread["id"])
        listener = asyncio.create_task(self._approve_from_stream(setup_tr, "approve_all"))
        try:
            await self._setup_turns(task, thread["id"], deadline, tr)
        finally:
            listener.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await listener
        if tr.setup_error:
            return
        if task.wait_memory_s and tr.memories_before is not None:
            until = time.monotonic() + task.wait_memory_s
            while time.monotonic() < until:
                tr.memories_new = len(await self._memory_ids() - tr.memories_before)
                if tr.memories_new:
                    return
                await asyncio.sleep(3.0)
            tr.setup_error = f"前置会话结束后 {task.wait_memory_s:.0f}s 内没有抽取出记忆"

    async def _setup_turns(self, task: Task, thread_id: str, deadline: float, tr: TrialRun) -> None:
        for text in task.setup:
            accepted = await self._req(
                "POST",
                f"/v1/threads/{thread_id}/runs",
                json={"content": [{"type": "text", "text": text}]},
                headers=_run_headers(task),
            )
            while True:
                run = await self._req("GET", f"/v1/runs/{accepted['run_id']}")
                if run["status"] in _TERMINAL:
                    break
                if time.monotonic() > deadline:
                    tr.setup_error = "前置会话超过时间预算"
                    return
                await asyncio.sleep(_POLL_S)
            if run["status"] != "succeeded":
                tr.setup_error = (
                    f"前置会话失败：{run.get('error_kind')} {run.get('error_message') or ''}"
                )
                return

    async def _memory_ids(self) -> set[str]:
        page = await self._req("GET", "/v1/memories/entries", params={"limit": 200})
        return {str(m["number"]) for m in page.get("data") or []}

    async def cleanup_memories(self, tr: TrialRun) -> int:
        if tr.memories_before is None:
            return 0
        removed = 0
        with contextlib.suppress(AtlasError):
            for number in await self._memory_ids() - tr.memories_before:
                await self._req("DELETE", f"/v1/memories/entries/{quote(number)}")
                removed += 1
        return removed

    async def collect(self, tr: TrialRun) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not tr.run_id:
            return [], []
        trace: list[dict[str, Any]] = []
        for rid in tr.run_ids or [tr.run_id]:
            trace.extend((await self._req("GET", f"/v1/runs/{rid}/trace"))["data"])
        seen = [*tr.run_ids, tr.run_id, *(str(e["run_id"]) for e in trace)]
        run_ids = list(dict.fromkeys(seen))
        runs = []
        for rid in run_ids:
            with contextlib.suppress(AtlasError):
                runs.append(await self._req("GET", f"/v1/runs/{rid}"))
        return trace, runs

    async def download_workspace(self, tr: TrialRun) -> tuple[dict[str, bytes], list[str]]:
        listing = await self._req("GET", f"/v1/threads/{tr.thread_id}/files")
        files: dict[str, bytes] = {}
        skipped: list[str] = []
        for f in listing.get("data") or []:
            if int(f.get("size") or 0) > _DOWNLOAD_MAX:
                skipped.append(f["path"])
                continue
            r = await self._c.get(
                f"/v1/threads/{tr.thread_id}/files/download", params={"path": f["path"]}
            )
            if r.status_code == 200:
                files[f["path"]] = r.content
        return files, skipped

    async def sandbox_host(self, tr: TrialRun, mark: str | None) -> str:
        prefix = f"{MARK_DIR}/{mark}/start-" if mark else f"{MARK_DIR}/"
        deadline = time.monotonic() + _MARK_WAIT_S
        while True:
            listing = await self._req("GET", f"/v1/threads/{tr.thread_id}/files")
            starts = sorted(
                f["path"]
                for f in listing.get("data") or []
                if f["path"].startswith(prefix) and "/start-" in f["path"]
            )
            if starts:
                r = await self._c.get(
                    f"/v1/threads/{tr.thread_id}/files/download", params={"path": starts[-1]}
                )
                for part in r.text.split():
                    if part.startswith("host="):
                        return part.removeprefix("host=")
            if time.monotonic() > deadline:
                raise AtlasError(f"{_MARK_WAIT_S:.0f}s 内没等到 {prefix}* 写出来：找不到沙箱 Pod")
            await asyncio.sleep(1.0)

    async def cancel_run(self, run_id: str) -> None:
        await self._req("POST", f"/v1/runs/{run_id}/cancel")

    async def pending_approvals(self, tr: TrialRun) -> int:
        left = 0
        for rid in tr.run_ids:
            with contextlib.suppress(AtlasError):
                left += len((await self._req("GET", f"/v1/runs/{rid}/approvals")).get("data") or [])
        return left

    async def sandbox_exec(
        self,
        tr: TrialRun,
        command: str,
        *,
        cwd: str,
        timeout_s: float,
        files: dict[str, bytes] | None = None,
    ) -> dict[str, Any] | None:
        body = {
            "command": command,
            "cwd": cwd,
            "timeout_s": int(timeout_s),
            "files": [
                {"path": path, "content_b64": base64.b64encode(data).decode()}
                for path, data in (files or {}).items()
            ],
        }
        try:
            r = await self._c.post(
                f"/v1/threads/{tr.thread_id}/sandbox/exec", json=body, timeout=timeout_s + 120
            )
        except httpx.TransportError as exc:
            raise AtlasError(f"POST sandbox/exec → 连接失败：{exc!r}") from exc
        if r.status_code >= 400:
            try:
                error = r.json()
            except ValueError:
                error = {}
            if error.get("code") == "SANDBOX_NOT_RUNNING":
                return None
            detail = error.get("message") or r.text[:300]
            raise AtlasError(f"POST sandbox/exec → {r.status_code}：{detail}")
        return r.json()

    async def delete_thread(self, tr: TrialRun) -> None:
        for tid in [tr.thread_id, *tr.setup_threads]:
            with contextlib.suppress(AtlasError):
                await self._req("DELETE", f"/v1/threads/{tid}")

    async def remove_workspaces(self, tr: TrialRun) -> None:
        if tr.workspace_dirs:
            with contextlib.suppress(AtlasError):
                await self._req("POST", "/v1/workspace/delete", json={"paths": tr.workspace_dirs})

    async def cleanup_all(self) -> list[str]:
        removed = []
        page = await self._req("GET", "/v1/agents", params={"q": AGENT_PREFIX, "limit": 200})
        for a in page["data"]:
            if a["slug"].startswith(AGENT_PREFIX):
                await self._req("DELETE", f"/v1/agents/{quote(a['id'])}")
                removed.append(a["slug"])
        with contextlib.suppress(AtlasError):
            await self._req("POST", "/v1/workspace/delete", json={"paths": [WORKSPACE_ROOT]})
            removed.append(f"{WORKSPACE_ROOT}/")
        return removed


@dataclass
class _TrialSite:
    platform: AtlasAgentPlatform
    tr: TrialRun

    def current_run(self) -> str:
        return self.tr.run_ids[-1] if self.tr.run_ids else self.tr.run_id

    def session(self) -> str:
        return self.tr.thread_id

    async def sandbox_pod(self, mark: str | None) -> str:
        return await self.platform.sandbox_host(self.tr, mark)

    async def cancel_run(self, run_id: str) -> None:
        self.tr.cancelled_at.setdefault(run_id, time.monotonic())
        await self.platform.cancel_run(run_id)


def _workspace_dir(agent: dict[str, Any], task: Task, trial: int) -> str:
    owner = agent.get("slug") or agent["id"]
    return f"{WORKSPACE_ROOT}/{owner}/{task.id}-{trial}-{uuid.uuid4().hex[:8]}"


def _billable(run: dict[str, Any]) -> int:
    total = int(run.get("total_tokens") or 0)
    return max(0, total - int(run.get("cache_read_tokens") or 0))
