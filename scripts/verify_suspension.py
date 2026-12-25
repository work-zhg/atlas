from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid

import httpx

BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000")
MODEL = os.environ.get("VERIFY_MODEL", "deepseek-chat")

failures = 0


def check(ok: bool, label: str, extra: str = "") -> None:
    global failures
    print(f"{'  ✓' if ok else '  ✗'} {label}{f' — {extra}' if extra else ''}")
    if not ok:
        failures += 1


async def api(c: httpx.AsyncClient, method: str, path: str, **kw):
    res = await c.request(method, path, **kw)
    if res.status_code >= 400:
        raise RuntimeError(f"{method} {path} → {res.status_code} {res.text}")
    return res.json() if res.content else None


async def wait_status(
    c: httpx.AsyncClient, run_id: str, wanted: set[str], *, timeout: float = 120.0
) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    last: dict = {}
    while asyncio.get_running_loop().time() < deadline:
        last = await api(c, "GET", f"/v1/runs/{run_id}")
        if last["status"] in wanted:
            return last
        await asyncio.sleep(0.3)
    raise AssertionError(f"run 停在 {last.get('status')!r}，没进入 {wanted}")


async def thread_events(c: httpx.AsyncClient, thread_id: str) -> list[dict]:
    out: list[dict] = []
    try:
        async with asyncio.timeout(4.0):
            async with c.stream(
                "GET", f"/v1/threads/{thread_id}/events?after_seq=0", timeout=None
            ) as res:
                buf = ""
                async for chunk in res.aiter_text():
                    buf += chunk
                    while "\n\n" in buf:
                        frame, buf = buf.split("\n\n", 1)
                        for line in frame.splitlines():
                            if line.startswith("data: "):
                                out.append(json.loads(line[6:]))
    except (TimeoutError, asyncio.CancelledError):
        pass
    return out


async def verify_approval(c: httpx.AsyncClient) -> None:
    print("\n场景 1 · 审批挂起（等人点头，可跨重启）")

    agent = await api(
        c,
        "POST",
        "/v1/agents",
        json={
            "slug": f"verify-approval-{uuid.uuid4().hex[:6]}",
            "name": "审批验证",
            "spec": {
                "system_prompt": "你会用 write_todos 记录计划。用户让你记待办时，直接调用它。",
                "model": {"model": MODEL},
                "tool_names": ["write_todos"],
                "limits": {"require_approval_for": ["write_todos"]},
            },
        },
    )
    thread = await api(c, "POST", "/v1/threads", json={"agent_id": agent["id"], "title": ""})
    tid = thread["id"]
    run = await api(
        c,
        "POST",
        f"/v1/threads/{tid}/runs",
        json={"content": [{"type": "text", "text": "把「写周报」和「订会议室」记成两条待办。"}]},
    )
    rid = run["run_id"]

    state = await wait_status(c, rid, {"suspended", "succeeded", "failed"})
    check(
        state["status"] == "suspended",
        "run 落成 suspended（挂起，不是阻塞）",
        state["status"],
    )
    if state["status"] != "suspended":
        print("    ⚠ 模型没调用 write_todos —— 换个提示词或模型再试")
        return

    pending = (await api(c, "GET", f"/v1/runs/{rid}/approvals"))["data"]
    check(len(pending) == 1, "待决审批可查", f"{len(pending)} 条")
    approval_id = pending[0]["id"]

    events = await thread_events(c, tid)
    kinds = [e["type"] for e in events]
    check("approval.required" in kinds, "approval.required 出现在会话流上")
    check(
        any(e["type"] == "approval.required" and e["thread_seq"] > 0 for e in events),
        "事件带会话级序号",
    )

    await api(c, "POST", f"/v1/runs/{rid}/approvals/{approval_id}", json={"decision": "approved"})
    final = await wait_status(c, rid, {"succeeded", "failed", "cancelled"})
    check(final["status"] == "succeeded", "决策后续跑到终态", final["status"])

    after = await thread_events(c, tid)
    types = [e["type"] for e in after]
    check("tool.completed" in types, "工具在续跑段真的执行了（批准之后才跑）")
    check(
        types.count("run.started") >= 2,
        "这一轮分了多段执行",
        f"run.started ×{types.count('run.started')}",
    )
    check(
        all(e["run_id"] == rid for e in after if e["type"] == "run.started"),
        "多段属于**同一个** run —— 对外仍是一轮",
    )

    seqs = [e["thread_seq"] for e in after]
    check(seqs == sorted(seqs) and len(seqs) == len(set(seqs)), "会话序号严格递增无重复")


async def verify_delegation(c: httpx.AsyncClient) -> None:
    print("\n场景 2 · 委派挂起（等子智能体，进程重启不丢）")

    inline = os.environ.get("SUBAGENT_INLINE_WAIT_S")
    if inline not in ("0", "0.0"):
        print("    ⊘ 跳过：需要后端以 SUBAGENT_INLINE_WAIT_S=0 启动")
        print("      否则秒级委派走同步路径，观察不到挂起（那正是该配置的意义）")
        return

    agent = await api(
        c,
        "POST",
        "/v1/agents",
        json={
            "slug": f"verify-deleg-{uuid.uuid4().hex[:6]}",
            "name": "委派验证",
            "spec": {
                "system_prompt": "需要写代码时委派给 coder，不要自己写。",
                "model": {"model": MODEL},
                "tool_names": ["task"],
                "subagents": [
                    {
                        "name": "coder",
                        "description": "写代码",
                        "system_prompt": "你是程序员，简短作答。",
                        "model": {"model": MODEL},
                        "session_mode": "persistent",
                    }
                ],
            },
        },
    )
    thread = await api(c, "POST", "/v1/threads", json={"agent_id": agent["id"], "title": ""})
    tid = thread["id"]
    run = await api(
        c,
        "POST",
        f"/v1/threads/{tid}/runs",
        json={"content": [{"type": "text", "text": "让 coder 写一个 Python 的冒泡排序。"}]},
    )
    rid = run["run_id"]

    final = await wait_status(c, rid, {"succeeded", "failed", "cancelled"}, timeout=180)
    check(final["status"] == "succeeded", "委派挂起后自动续跑到终态", final["status"])

    events = await thread_events(c, tid)
    types = [e["type"] for e in events]
    check("run.suspended" in types, "经过了 run.suspended")
    check(
        "run.suspended" in types and types.index("run.suspended") < types.index("run.finished"),
        "挂起不是终态 —— 后面还跟着真正的结束",
    )
    check(any(e["depth"] == 1 for e in events), "子智能体的事件带 depth=1（在同一条流上）")
    check(any(e["type"] == "subagent.started" for e in events), "委派边界事件可见")


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE, timeout=30.0, trust_env=False) as c:
        health = await api(c, "GET", "/healthz")
        print(f"后端 {BASE} → {health}")
        await verify_approval(c)
        await verify_delegation(c)

    print(f"\n{'全部通过' if not failures else f'{failures} 项未通过'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
