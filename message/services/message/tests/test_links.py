from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from atlas_message.links import keeper as keeper_module
from conftest import ADMIN, World
from fake_dingtalk import FakeSocket, said


async def _until(done: Callable[[], Any]) -> None:
    async with asyncio.timeout(3):
        while not done():
            await asyncio.sleep(0.005)


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keeper_module, "_RETRY_MIN_S", 0.01)


async def test_receives_acks_after_storing_and_shows_connected(world: World) -> None:
    bot = await world.add_bot()
    keeper = world.ms.keeper()
    await keeper.sync()
    await _until(lambda: world.ding.sockets)
    socket: FakeSocket = world.ding.sockets[0]
    message_id = socket.push(said("你好"))
    await _until(lambda: socket.sent)
    assert (socket.sent[0]["code"], socket.sent[0]["headers"]["messageId"]) == (200, message_id)
    assert len(world.rows("msg_inbound")) == 1
    r = await world.http.post("/v1/bots/batch", headers=world.as_system(), json={"ids": [bot]})
    assert r.json()[0]["connected"] is True
    await keeper.stop()


async def test_not_acked_when_it_cannot_be_stored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keeper_module, "_SAVE_TRIES", 1)
    await world.add_bot()
    keeper = world.ms.keeper()

    async def broken(*_: Any) -> None:
        raise RuntimeError("库连不上")

    keeper._save = broken
    await keeper.sync()
    await _until(lambda: world.ding.sockets)
    world.ding.sockets[0].push(said("你好"))
    await _until(lambda: world.ding.sockets[0].sent)
    assert world.ding.sockets[0].sent[0]["code"] == 500
    await keeper.stop()


async def test_ping_is_answered_and_disconnect_reconnects(world: World) -> None:
    await world.add_bot()
    keeper = world.ms.keeper()
    await keeper.sync()
    await _until(lambda: world.ding.sockets)
    first = world.ding.sockets[0]
    first.push({"opaque": "x"}, kind="SYSTEM", topic="ping")
    await _until(lambda: first.sent)
    assert '"opaque": "x"' in first.sent[0]["data"]
    first.push({}, kind="SYSTEM", topic="disconnect")
    await _until(lambda: len(world.ding.sockets) == 2)
    await keeper.stop()


async def test_follows_disable_replace_and_delete(world: World) -> None:
    bot = await world.add_bot()
    keeper = world.ms.keeper()
    await keeper.sync()
    assert len(keeper._links) == 1
    admin = world.as_person(ADMIN)
    await world.http.post(f"/v1/bots/{bot}/disable", headers=admin)
    await keeper.sync()
    assert not keeper._links
    await world.http.post(f"/v1/bots/{bot}/enable", headers=admin)
    await keeper.sync()
    [before] = keeper._links
    await world.http.post(
        f"/v1/bots/{bot}/credential",
        headers=world.as_person(ADMIN),
        json={"credential": {"client_id": "demo_app", "client_secret": "demo_secret"}},
    )
    await keeper.sync()
    [after] = keeper._links
    assert after != before
    await world.http.delete(f"/v1/bots/{bot}", headers=world.as_person(ADMIN))
    await keeper.sync()
    assert not keeper._links


async def test_rejected_credential_marks_invalid_and_stops(world: World) -> None:
    await world.add_bot()
    world.ding.apps["demo_app"] = "demo_changed"
    keeper = world.ms.keeper()
    await keeper.sync()
    await _until(lambda: world.rows("msg_bot")[0]["status"] == "invalid")
    await keeper.sync()
    assert not keeper._links


async def test_stop_waits_for_the_message_being_stored(world: World) -> None:
    await world.add_bot()
    keeper = world.ms.keeper()
    save, started, go = keeper._save, asyncio.Event(), asyncio.Event()

    async def slow(*a: Any) -> None:
        started.set()
        await go.wait()
        await save(*a)

    keeper._save = slow
    await keeper.sync()
    await _until(lambda: world.ding.sockets)
    world.ding.sockets[0].push(said("你好"))
    await started.wait()
    stopping = asyncio.create_task(keeper.stop())
    await asyncio.sleep(0.02)
    assert not stopping.done()
    go.set()
    await stopping
    assert len(world.rows("msg_inbound")) == 1
