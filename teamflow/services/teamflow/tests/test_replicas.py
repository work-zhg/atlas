"""两个 TeamFlow 副本：一个上改了，另一个马上知道（notices.py 登记的三种通知）。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import uvicorn
from atlas_notices import Notices
from atlas_redis import LocalBroker, RedisConfig, RedisRuntime
from kit import World, ok, setup_project
from test_process import _start

REDIS_URL = "redis://unit-test.invalid:6379/15"


@pytest.fixture(params=["local", "redis"])
async def pair(request: pytest.FixtureRequest) -> AsyncIterator[tuple[Notices, Notices]]:
    if request.param == "local":
        broker = LocalBroker()
        a, b = Notices.local(broker), Notices.local(broker)
        yield a, b
        await a.stop()
        await b.stop()
        return
    runtimes = [RedisRuntime(RedisConfig(url=REDIS_URL, service="teamflow")) for _ in range(2)]
    yield Notices(runtimes[0].notices), Notices(runtimes[1].notices)
    for rt in runtimes:
        await rt.aclose()


async def _until(ok_: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not ok_():
            await asyncio.sleep(0.01)


async def _subscribed(n: Notices, kinds: int) -> None:
    await _until(
        lambda: sum(bool(s["catch_ups"]) for s in n.bus.stats().values()) == kinds,
    )


async def test_another_replica_delivers_and_streams(pair: tuple[Notices, Notices]) -> None:
    """A 只收请求、不投递；B 投递，也开着这条流程的页面。"""
    na, nb = pair
    a = World(na, embedded_worker=False)
    b = a.replica(nb)
    await _subscribed(nb, 2)  # 团队、待投的节点
    env = await setup_project(a)
    proc = await _start(a, env)

    server = uvicorn.Server(
        uvicorn.Config(b.app, host="127.0.0.1", port=0, lifespan="off", log_level="warning")
    )
    serving = asyncio.create_task(server.serve())
    await _until(lambda: server.started)
    port = server.servers[0].sockets[0].getsockname()[1]
    seen: list[str] = []

    async def page() -> None:
        async with (
            httpx.AsyncClient(headers=dict(b.as_("zhou").http.headers), trust_env=False) as c,
            c.stream(
                "GET", f"http://127.0.0.1:{port}/api/v1/processes/{proc['id']}/stream", timeout=10
            ) as r,
        ):
            async for line in r.aiter_lines():
                if line.startswith("event: "):
                    seen.append(line.removeprefix("event: "))

    watching = asyncio.create_task(page())
    try:
        await _until(lambda: "process.started" in seen)
        ok(await a.as_("zhou").post(f"/api/v1/processes/{proc['id']}/nodes/clarify/begin"))
        # 都远小于 15 秒的兜底：页面收到新事件，指令由 B 投出去
        await _until(lambda: "node.started" in seen)
        await _until(lambda: len(a.atlas.threads) == 1)
    finally:
        watching.cancel()
        server.should_exit = True
        await asyncio.gather(watching, serving, return_exceptions=True)


async def test_team_level_changes_reach_the_other_replica(pair: tuple[Notices, Notices]) -> None:
    na, nb = pair
    a = World(na, authz_ttl_seconds=30)
    b = a.replica(nb, authz_ttl_seconds=30)
    await _subscribed(nb, 2)
    env = await setup_project(a)
    team = f"/api/v1/teams/{env['team']['id']}"
    ok(await b.as_("he").get(f"{team}/members"))  # B 记住了：何总在团队里

    grants: list[dict[str, Any]] = ok(await a.as_("li").get(f"{team}/members"))["grants"]
    his = next(g for g in grants if (g["subject"] or {}).get("id") == str(a.ids["he"]))
    ok(await a.as_("li").delete(f"{team}/members/{his['id']}"))

    async def refused() -> bool:
        return (await b.as_("he").get(f"{team}/members")).status_code != 200

    async with asyncio.timeout(5):
        while not await refused():
            await asyncio.sleep(0.01)
