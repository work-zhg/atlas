from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
SLUG = "cli-smoke"
ADAPTER = "node /opt/acp-cli/bin/claude-acp"
IMAGE = "atlas-cli-bridge:0.3.0"


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code} {method} {path}\n{exc.read().decode()}", file=sys.stderr)
        raise


def ensure_agent() -> str:
    for agent in call("GET", "/v1/agents").get("data", []):
        if agent["slug"] == SLUG:
            return agent["id"]
    created = call(
        "POST",
        "/v1/agents",
        {
            "slug": SLUG,
            "name": "CLI 冒烟",
            "spec": {
                "kind": "cli",
                "system_prompt": "你是跑在会话 Pod 里的助手。工作区是当前目录。",
                "model": {"model": "deepseek-chat", "provider": "anthropic"},
                "cli": {"cli_type": "claude-code", "adapter": ADAPTER, "image": IMAGE},
                "limits": {"timeout_s": 600},
            },
        },
    )
    return created["id"]


def auto_approve(run_id: str, stop: threading.Event) -> None:
    seen: set[str] = set()
    while not stop.wait(1.0):
        try:
            pending = call("GET", f"/v1/runs/{run_id}/approvals").get("data", [])
        except Exception:
            continue
        for item in pending:
            if item["id"] in seen:
                continue
            seen.add(item["id"])
            print(f"  >> 自动放行审批：{item['tool_name']}")
            call("POST", f"/v1/runs/{run_id}/approvals/{item['id']}", {"decision": "approved"})


def stream_events(thread_id: str, run_id: str, timeout_s: float = 600.0) -> None:
    req = urllib.request.Request(
        f"{BASE}/v1/threads/{thread_id}/events", headers={"Accept": "text/event-stream"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout_s
    counts: dict[str, int] = {}
    with opener.open(req, timeout=timeout_s) as resp:
        for raw in resp:
            if time.time() > deadline:
                print("!! 超时", file=sys.stderr)
                return
            line = raw.decode().rstrip("\n")
            if not line.startswith("data:"):
                continue
            payload = json.loads(line[5:].strip())
            if payload.get("run_id") != run_id:
                continue
            etype = payload.get("type", "?")
            counts[etype] = counts.get(etype, 0) + 1
            data = payload.get("data") or {}
            brief = {k: v for k, v in data.items() if k in ("name", "status", "reason", "text")}
            if isinstance(brief.get("text"), str) and len(brief["text"]) > 80:
                brief["text"] = brief["text"][:80] + "…"
            print(f"  [{payload.get('seq')}] {etype} {brief if brief else ''}")
            if etype in ("run.finished", "run.failed", "run.cancelled", "run.interrupted"):
                print("\n事件计数：", json.dumps(counts, ensure_ascii=False))
                return


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt")
    ap.add_argument("--thread", default=None, help="复用已有会话 —— 用来验第二轮 resume")
    args = ap.parse_args()

    agent_id = ensure_agent()
    print(f"agent = {agent_id}")

    thread_id = (
        args.thread
        or call("POST", "/v1/threads", {"agent_id": agent_id, "title": "CLI 冒烟"})["id"]
    )
    print(f"thread = {thread_id}")

    t0 = time.time()
    run = call(
        "POST",
        f"/v1/threads/{thread_id}/runs",
        {"content": [{"type": "text", "text": args.prompt}]},
    )
    print(f"run = {run['run_id']}  （POST 返回耗时 {time.time() - t0:.1f}s）\n事件流：")
    stop = threading.Event()
    approver = threading.Thread(target=auto_approve, args=(run["run_id"], stop), daemon=True)
    approver.start()
    try:
        stream_events(thread_id, run["run_id"])
    finally:
        stop.set()
    print(f"\n总耗时 {time.time() - t0:.1f}s")
    print(f"下一轮复用会话： python deploy/local/cli_smoke.py --thread {thread_id} '…'")


if __name__ == "__main__":
    main()
