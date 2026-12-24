"""★ P3 完成标准（文档 §16）：对话能流式输出；中途刷新页面能续上。

模型经 executor 的 model_builder 注入假实现 —— 整条
POST /runs → 后台执行 → Redis Stream → SSE 的链路脱离网络运行。

★ SSE 本身的测试在 test_thread_stream.py：订阅单位是**会话**而不是 run
  （doc/detail/suspension.html §04），本文件只留 run 的生命周期与并发语义。
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import get_settings
from httpx import ASGITransport

from tests.fake_uc import AS_USER
from tests.fakes import ScriptedChatModel, text_model, usage_model


def make_app(chunks: list[str] | None = None, delay: float = 0.0):
    """构造 app 并塞入注入了假模型的执行器。

    lifespan 在 ASGITransport 下不会自动运行，所以这里手动装配 executor。
    """
    app = create_app()
    model: ScriptedChatModel
    if chunks is None:
        model = usage_model(
            "你好，世界",
            {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        )
    else:
        model = text_model("".join(chunks), pieces=len(chunks))
    model.delay = delay
    app.state.executor = build_executor(
        get_sessionmaker(),
        get_settings(),
        model_builder=lambda *_a, **_k: model,
    )
    return app


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def setup_thread(client: httpx.AsyncClient) -> str:
    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "streamer",
            "name": "流式测试",
            "spec": {"system_prompt": "p", "model": {"model": "claude-opus-5"}},
        },
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"]})
    return thread.json()["id"]


async def wait_for_status(client: httpx.AsyncClient, run_id: str, *, timeout: float = 10.0) -> dict:
    """轮询到 run 进入终止态。"""
    deadline = asyncio.get_running_loop().time() + timeout
    terminal = {"succeeded", "failed", "cancelled", "interrupted"}
    while asyncio.get_running_loop().time() < deadline:
        body = (await client.get(f"/v1/runs/{run_id}")).json()
        if body["status"] in terminal:
            return body
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} 超时未结束")


def parse_sse(raw: str) -> list[tuple[int, str]]:
    """从 SSE 文本里抽出 (seq, event_type)。"""
    out: list[tuple[int, str]] = []
    seq: int | None = None
    for line in raw.splitlines():
        if line.startswith("id: "):
            seq = int(line[4:])
        elif line.startswith("event: ") and seq is not None:
            out.append((seq, line[7:]))
            seq = None
    return out


# ---------------------------------------------------------------------------
# 主路径
# ---------------------------------------------------------------------------


async def test_create_run_returns_202_immediately(client: httpx.AsyncClient) -> None:
    tid = await setup_thread(client)
    r = await client.post(
        f"/v1/threads/{tid}/runs",
        json={"content": [{"type": "text", "text": "你好"}]},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "queued"
    await wait_for_status(client, body["run_id"])


async def test_run_persists_assistant_message_and_usage(client: httpx.AsyncClient) -> None:
    tid = await setup_thread(client)
    rid = (
        await client.post(
            f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": "hi"}]}
        )
    ).json()["run_id"]

    run = await wait_for_status(client, rid)
    assert run["status"] == "succeeded", run
    assert run["total_tokens"] == 15
    assert run["last_seq"] > 0

    msgs = (await client.get(f"/v1/threads/{tid}/messages")).json()["data"]
    roles = [m["role"] for m in msgs]
    assert roles == ["assistant", "user"]  # 倒序
    assert msgs[0]["content"][0]["text"] == "你好，世界"
    assert msgs[0]["run_id"] == rid

    thread = (await client.get(f"/v1/threads/{tid}")).json()
    assert thread["message_count"] == 2


# ---------------------------------------------------------------------------
# 串行锁 / 幂等 / 取消
# ---------------------------------------------------------------------------


async def test_second_run_on_same_thread_conflicts() -> None:
    """同一会话串行：已有运行中的 run 时返回 409（§9）。"""
    transport = ASGITransport(app=make_app(chunks=["a"] * 6, delay=0.15))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers=AS_USER
    ) as client:
        tid = await setup_thread(client)
        first = await client.post(
            f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": "1"}]}
        )
        assert first.status_code == 202

        second = await client.post(
            f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": "2"}]}
        )
        assert second.status_code == 409
        assert second.json()["code"] == "THREAD_LOCKED"

        await wait_for_status(client, first.json()["run_id"])


async def test_idempotency_key_returns_same_run(client: httpx.AsyncClient) -> None:
    tid = await setup_thread(client)
    headers = {"Idempotency-Key": "abc-123"}
    body = {"content": [{"type": "text", "text": "hi"}]}

    first = await client.post(f"/v1/threads/{tid}/runs", json=body, headers=headers)
    assert first.status_code == 202
    rid = first.json()["run_id"]
    await wait_for_status(client, rid)

    again = await client.post(f"/v1/threads/{tid}/runs", json=body, headers=headers)
    assert again.status_code == 202
    assert again.json()["run_id"] == rid  # 不该跑第二次

    msgs = (await client.get(f"/v1/threads/{tid}/messages")).json()["data"]
    assert len(msgs) == 2  # 只有一轮问答，没被重复提交撑成四条


async def test_cancel_marks_run_cancelled() -> None:
    transport = ASGITransport(app=make_app(chunks=["x"] * 20, delay=0.1))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers=AS_USER
    ) as client:
        tid = await setup_thread(client)
        rid = (
            await client.post(
                f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": "hi"}]}
            )
        ).json()["run_id"]

        await asyncio.sleep(0.25)
        assert (await client.post(f"/v1/runs/{rid}/cancel")).status_code == 200

        run = await wait_for_status(client, rid)
        assert run["status"] == "cancelled"


async def test_cancel_finished_run_conflicts(client: httpx.AsyncClient) -> None:
    tid = await setup_thread(client)
    rid = (
        await client.post(
            f"/v1/threads/{tid}/runs", json={"content": [{"type": "text", "text": "hi"}]}
        )
    ).json()["run_id"]
    await wait_for_status(client, rid)
    r = await client.post(f"/v1/runs/{rid}/cancel")
    assert r.status_code == 409


async def test_run_and_events_404(client: httpx.AsyncClient) -> None:
    missing = "00000000-0000-0000-0000-0000000000ff"
    assert (await client.get(f"/v1/runs/{missing}")).status_code == 404
    # SSE 路由也必须以 JSON 404 返回，而不是一个空的 200 流。
    # ★ 订阅单位是会话（run 流端点已删，S5）。
    assert (await client.get(f"/v1/threads/{missing}/events")).status_code == 404


# ---------------------------------------------------------------------------
# ★ 孤儿回收（进程内执行的代价，§12.1 / R2）
# ---------------------------------------------------------------------------


async def test_release_thread_lock_requires_owner() -> None:
    """★ 锁 owner 校验（评审 H3）：TTL 过期后被新 run 持有的锁，
    旧 run 收尾时不得误删 —— 否则「同一会话串行」的窗口被再撕开一次。"""
    from uuid import uuid4

    import redis.asyncio as aioredis
    from atlas_agent.settings import get_settings
    from atlas_agent.stream.relay import EventRelay, thread_lock_key

    settings = get_settings()
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    relay = EventRelay(redis)
    tid, old_run, new_run = uuid4(), uuid4(), uuid4()
    try:
        assert await relay.acquire_thread_lock(tid, owner=old_run, ttl_s=30)
        assert not await relay.acquire_thread_lock(tid, owner=new_run, ttl_s=30)  # 串行仍成立

        await redis.delete(thread_lock_key(tid))  # 模拟 TTL 过期
        assert await relay.acquire_thread_lock(tid, owner=new_run, ttl_s=30)

        await relay.release_thread_lock(tid, owner=old_run)  # 旧 run 结束收尾
        assert await redis.exists(thread_lock_key(tid))  # 新 run 的锁必须还在

        await relay.release_thread_lock(tid, owner=new_run)
        assert not await redis.exists(thread_lock_key(tid))
    finally:
        await redis.delete(thread_lock_key(tid))
        await redis.aclose()


async def test_cancel_flag_lives_as_long_as_the_run() -> None:
    """★ 续租时顺带续：工具跑了几小时，中途点的停止还在。没点过停止的续了也不会变成已取消。"""
    from uuid import uuid4

    from atlas_agent.redisx import make_redis
    from atlas_agent.stream.relay import EventRelay, cancel_key

    redis = make_redis(get_settings())
    relay = EventRelay(redis)
    stopped, untouched = uuid4(), uuid4()
    try:
        await relay.request_cancel(stopped)
        await redis.expire(cancel_key(stopped), 5)  # 工具跑了很久，快过期了
        await relay.renew_cancels([stopped, untouched])
        assert await redis.ttl(cancel_key(stopped)) > 3600
        assert await relay.is_cancelled(stopped) and not await relay.is_cancelled(untouched)
        await relay.renew_cancels([])
        await relay.clear_cancel(stopped)
        assert not await relay.is_cancelled(stopped)
    finally:
        await redis.delete(cancel_key(stopped))
        await redis.aclose()


async def test_renew_thread_locks_in_one_round_trip() -> None:
    """自己的续上、过期的重新占上、别人占着的不动；几个会话一次往返。"""
    from uuid import uuid4

    from atlas_agent.redisx import make_redis
    from atlas_agent.stream.relay import EventRelay, thread_lock_key

    redis = make_redis(get_settings())
    relay = EventRelay(redis)
    mine, expired, foreign = uuid4(), uuid4(), uuid4()
    run, other = uuid4(), uuid4()
    keys = [thread_lock_key(t) for t in (mine, expired, foreign)]
    try:
        assert await relay.acquire_thread_lock(mine, owner=run, ttl_s=5)
        assert await relay.acquire_thread_lock(foreign, owner=other, ttl_s=5)
        await relay.renew_thread_locks({mine: run, expired: run, foreign: run}, ttl_s=60)
        assert [await redis.get(k) for k in keys] == [str(run), str(run), str(other)]
        ttl = [await redis.pttl(k) for k in keys]
        assert ttl[0] > 50_000 and ttl[1] > 50_000 and ttl[2] <= 5_000
        await relay.renew_thread_locks({}, ttl_s=60)
    finally:
        await redis.delete(*keys)
        await redis.aclose()
