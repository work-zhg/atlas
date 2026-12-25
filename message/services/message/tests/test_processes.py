from __future__ import annotations

import asyncio

import httpx
from atlas_message.api.connector import create_connector_app
from conftest import World
from fake_dingtalk import said


async def test_connector_runs_the_whole_chain_and_stops(world: World) -> None:
    await world.add_bot()
    code = (
        await world.http.post("/v1/me/accounts/dingtalk/code", headers=world.as_person())
    ).json()["code"]
    app = create_connector_app(settings=world.ms.settings, message=world.ms)
    async with asyncio.timeout(20):
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://c.test"
            ) as http:
                assert (await http.get("/healthz")).status_code == 200
                assert (await http.get("/v1/bots")).status_code == 404
            while not world.ding.sockets:
                await asyncio.sleep(0.01)
            world.ding.sockets[0].push(said("报销怎么走"))
            world.ding.sockets[0].push(said(code))
            while not world.system.bodies():
                await asyncio.sleep(0.01)
    assert world.system.bodies()[0]["text"] == "报销怎么走"
