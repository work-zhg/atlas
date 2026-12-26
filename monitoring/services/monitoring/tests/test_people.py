from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import mock_pg
import pytest
from atlas_monitoring.configs import split_link
from atlas_monitoring.errors import Conflict, Invalid
from atlas_monitoring.notify import (
    Channel,
    ChannelIn,
    ChannelKind,
    ChannelSender,
    MessageStatus,
    NotifyJob,
)
from fakes import GONE, LI, WANG, World, route
from test_api import Ops
from test_api import ops as ops
from test_notify import firing

SECRET = {"client_secret": "demo_secret"}


@pytest.fixture
async def sender(world: World) -> AsyncIterator[ChannelSender]:
    real = ChannelSender(world.m.settings, world.m.kms, world.m.messengers, ask_every_s=0)
    world.m.notify._sender = real
    world.m.channels._sender = real
    yield real
    await real.aclose()


async def _duty(world: World, *people: str) -> Channel:
    await world.m.messengers.put("dingtalk", SECRET)
    data = ChannelIn("值班", ChannelKind.PERSON, platform="dingtalk", people=list(people))
    return await world.m.channels.create(data)


async def _run(world: World) -> Any:
    await NotifyJob(world.m.notify).execute(None, None)  # type: ignore[arg-type]
    (rows, _) = await world.m.notify.messages(search="", status=[], offset=0, limit=10)
    return rows[0]


async def test_alert_reaches_the_people_on_duty(world: World, sender: ChannelSender) -> None:
    channel = await _duty(world, LI, WANG, LI)
    await firing(world, route(channel.channel_uuid))
    row = await _run(world)
    assert row.status == MessageStatus.SENT
    [notice] = world.message.notices.values()
    assert notice["to"] == [LI, WANG]
    assert notice["bot_id"] in world.message.bots
    assert notice["title"] == "【严重】企业本月模型费用偏高"
    assert "企业甲" in notice["text"]
    assert notice["button"] is None


async def test_who_was_not_reached_is_named(world: World, sender: ChannelSender) -> None:
    channel = await _duty(world, LI, WANG)
    world.message.outcomes = {WANG: ("failed", "用户中心里没有填手机号")}
    await firing(world, route(channel.channel_uuid))
    row = await _run(world)
    assert (row.status, row.error) == (MessageStatus.PARTIAL, "小王：用户中心里没有填手机号")


async def test_nobody_reached_can_be_sent_again(world: World, sender: ChannelSender) -> None:
    channel = await _duty(world, LI)
    world.message.outcomes = {LI: ("failed", "钉钉里没有用这个手机号的员工")}
    await firing(world, route(channel.channel_uuid, repeat="once"))
    row = await _run(world)
    assert (row.status, row.attempts) == (MessageStatus.FAILED, 1), "消息服务已经重试过"
    world.message.outcomes = {}
    assert await world.m.notify.retry(row.message_uuid)
    assert (await _run(world)).status == MessageStatus.SENT
    assert len(world.message.notices) == 2, "重发要换编号，不然消息服务当成同一条"


async def test_slow_result_is_asked_again_not_sent_again(
    world: World, sender: ChannelSender
) -> None:
    channel = await _duty(world, LI)
    world.message.unfinished = 8
    await firing(world, route(channel.channel_uuid, repeat="once"))
    row = await _run(world)
    assert (row.status, row.attempts) == (MessageStatus.WAITING, 0)
    assert "发送中" in row.error
    world.clock.forward(minutes=1)
    row = await _run(world)
    assert (row.status, row.error) == (MessageStatus.SENT, None)
    assert len(world.message.notices) == 1


async def test_message_service_down_is_tried_again(world: World, sender: ChannelSender) -> None:
    channel = await _duty(world, LI)
    world.message.down = True
    await firing(world, route(channel.channel_uuid, repeat="once"))
    row = await _run(world)
    assert (row.status, row.error) == (MessageStatus.WAITING, "消息服务连接失败")
    world.message.down = False
    world.clock.forward(minutes=1)
    assert (await _run(world)).status == MessageStatus.SENT


async def test_what_a_person_channel_needs(world: World) -> None:
    def data(*people: str, platform: str | None = "dingtalk") -> ChannelIn:
        return ChannelIn("值班", ChannelKind.PERSON, platform=platform, people=list(people))

    create = world.m.channels.create
    with pytest.raises(Conflict, match="未添加机器人"):
        await create(data(LI))
    await world.m.messengers.put("dingtalk", SECRET)
    with pytest.raises(Invalid, match="通知方式"):
        await create(data(LI, platform=None))
    with pytest.raises(Invalid, match="接收人"):
        await create(data())
    with pytest.raises(Invalid, match="已停用"):
        await create(data(LI, GONE))
    world.m.settings.message_url = ""
    with pytest.raises(Conflict, match="未接入消息服务"):
        await create(data(LI))


async def test_bot_is_managed_on_the_page(ops: Ops, world: World) -> None:
    [ding] = (await ops("GET", "/messengers"))["data"]
    assert (ding["channel"], ding["added"], ding["status"]) == ("dingtalk", False, None)
    world.message.refuse = (422, "凭据无效")
    r = await ops("PUT", "/messengers/dingtalk", {"credential": SECRET}, status=422)
    assert (r["code"], r["message"]) == ("MESSAGE_REJECTED", "凭据无效")
    world.message.refuse = None
    await ops("PUT", "/messengers/dingtalk", {"credential": SECRET}, status=204)
    await ops("PUT", "/messengers/dingtalk", {"credential": SECRET}, status=204)
    assert (len(world.message.bots), len(world.message.credentials)) == (1, 2)
    assert "demo_secret" not in json.dumps(mock_pg.rows("mon_messenger"), default=str)
    [ding] = (await ops("GET", "/messengers"))["data"]
    assert (ding["added"], ding["status"]) == (True, "ready")

    found = (await ops("GET", "/people?q=%E5%B0%8F%E6%9D%8E"))["data"]
    assert found == [{"uid": LI, "name": "小李", "account": "li"}]
    body = {"name": "值班", "kind": "person", "platform": "dingtalk", "people": [LI]}
    channel = await ops("POST", "/channels", body)
    assert channel["people"] == [{"uid": LI, "name": "小李"}]
    assert (await ops("DELETE", "/messengers/dingtalk", status=409))["code"] == "MESSENGER_IN_USE"
    await ops("DELETE", f"/channels/{channel['channel_uuid']}", status=204)
    await ops("DELETE", "/messengers/dingtalk", status=204)
    assert world.message.bots == {}


async def test_not_connected_hides_people(ops: Ops, world: World) -> None:
    world.m.settings.message_url = ""
    assert await ops("GET", "/messengers") == {"open": False, "data": []}
    r = await ops("PUT", "/messengers/dingtalk", {"credential": SECRET}, status=409)
    assert r["code"] == "MESSAGE_CLOSED"


def test_the_link_becomes_a_button() -> None:
    body = "企业甲：费用 9\n查看：https://atlas.example.com/ops/alerts"
    assert split_link(body) == ("企业甲：费用 9", "https://atlas.example.com/ops/alerts")
    assert split_link("企业甲：费用 9") == ("企业甲：费用 9", "")
    assert split_link("查看：没有地址") == ("查看：没有地址", "")
