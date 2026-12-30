from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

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
from fakes import GONE, LI, SMITH, WANG, World, route
from test_api import Ops
from test_api import ops as ops
from test_notify import firing


@pytest.fixture
async def sender(world: World) -> AsyncIterator[ChannelSender]:
    real = ChannelSender(world.m.settings, world.m.kms, world.m.messengers, ask_every_s=0)
    world.m.notify._sender = real
    world.m.channels._sender = real
    yield real
    await real.aclose()


async def _duty(world: World, *people: str) -> Channel:
    bot = world.message.create()
    data = ChannelIn("值班", ChannelKind.PERSON, bot_uuid=bot, people=list(people))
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
    assert notice["title"] == "【平台告警·严重】模型调用失败偏多"
    assert "供应商甲" in notice["text"]
    assert notice["button"] is None


async def test_everyone_reads_their_own_language(
    ops: Ops, world: World, sender: ChannelSender
) -> None:
    channel = await _duty(world, LI, SMITH, WANG)
    world.m.settings.page_url = "https://atlas.example.com/ops"
    await firing(world, route(channel.channel_uuid))
    world.message.outcomes = {SMITH: ("failed", "no phone")}
    row = await _run(world)
    chinese, english = world.message.notices.values()
    assert (chinese["to"], chinese["title"]) == ([LI, WANG], "【平台告警·严重】模型调用失败偏多")
    assert (english["to"], english["title"]) == (
        [SMITH],
        "[Platform alert · Critical] 模型调用失败偏多",
    )
    assert "触发条件（失败偏多）：失败次数 > 100 次" in chinese["text"]
    assert "Condition (失败偏多): 失败次数 > 100 次" in english["text"]
    assert [n["button"]["text"] for n in (chinese, english)] == ["查看", "View"]
    assert (row.status, row.error) == (MessageStatus.PARTIAL, "Smith：no phone")

    ops.locale = "en-US"
    (record,) = (await ops("GET", "/messages"))["data"]
    assert record["title"] == "[Platform alert · Critical] 模型调用失败偏多"
    assert record["error"] == "Smith: no phone"


async def test_the_language_of_a_group_is_chosen(
    ops: Ops, world: World, sender: ChannelSender
) -> None:
    ops.locale = "en-US"
    body = {"name": "Finance", "kind": "bot", "bot_uuid": str(world.message.create("group"))}
    channel = await ops("POST", "/channels", body)
    assert channel["locale"] == "en-US", "没选就是设置人自己的语言"
    path = f"/channels/{channel['channel_uuid']}"
    await ops("POST", f"{path}/test")
    assert (await ops("PUT", path, {**body, "locale": "zh-CN"}))["locale"] == "zh-CN"
    await ops("POST", f"{path}/test")
    titles = [n["title"] for n in world.message.notices.values()]
    assert titles == ["[Test] Notification channel", "【测试】通知渠道"]
    await ops("PUT", path, {**body, "locale": "ja-JP"}, status=422)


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
    bot, group = world.message.create(), world.message.create("group")

    def data(*people: str, bot: UUID | None = bot) -> ChannelIn:
        return ChannelIn("值班", ChannelKind.PERSON, bot_uuid=bot, people=list(people))

    create = world.m.channels.create
    for wrong in (group, uuid4()):
        with pytest.raises(Conflict, match="重新选择"):
            await create(data(LI, bot=wrong))
    with pytest.raises(Invalid, match="请选择机器人"):
        await create(data(LI, bot=None))
    with pytest.raises(Invalid, match="接收人"):
        await create(data())
    with pytest.raises(Invalid, match="已停用"):
        await create(data(LI, GONE))
    world.m.settings.message_url = ""
    with pytest.raises(Conflict, match="未接入消息服务"):
        await create(data(LI))


async def test_group_bot_sends_and_tells_why_not(world: World, sender: ChannelSender) -> None:
    channel = await world.channel()
    await firing(world, route(channel, repeat="once"))
    assert (await _run(world)).status == MessageStatus.SENT
    [notice] = world.message.notices.values()
    assert notice["to"] == []
    world.message.outcomes = {"": ("failed", "渠道拒绝：签名错误")}
    assert await world.m.channels.test(channel, "小李") == "渠道拒绝：签名错误"
    world.message.unfinished = 99
    assert "发送中" in (await world.m.channels.test(channel, "小李") or "")


async def test_group_bot_refused_is_tried_again(world: World, sender: ChannelSender) -> None:
    channel = await world.channel()
    world.message.outcomes = {"": ("failed", "渠道拒绝：token is not exist（300005）")}
    await firing(world, route(channel, repeat="once"))
    row = await _run(world)
    assert (row.status, row.attempts) == (MessageStatus.WAITING, 1)
    assert "token is not exist" in row.error
    world.message.outcomes = {}
    world.clock.forward(minutes=5)
    row = await _run(world)
    assert (row.status, row.attempts, row.error) == (MessageStatus.SENT, 2, None)
    assert len(world.message.notices) == 2, "同一个编号消息服务只发一次"


async def test_bots_are_selected_on_the_page(ops: Ops, world: World) -> None:
    app, group = world.message.create(), world.message.create("group", "财务群机器人")
    for kind, bot in (("person", app), ("bot", group)):
        found = await ops("GET", f"/channels/bots?kind={kind}")
        assert [b["uuid"] for b in found["data"]] == [str(bot)]
        assert (found["open"], found["total"]) == (True, 1)
    assert (await ops("GET", "/channels/bots?kind=bot&q=x"))["data"] == []

    found = (await ops("GET", "/people?q=%E5%B0%8F%E6%9D%8E"))["data"]
    assert found == [{"uid": LI, "name": "小李", "account": "li"}]
    body = {"name": "值班", "kind": "person", "bot_uuid": str(app), "people": [LI]}
    channel = await ops("POST", "/channels", body)
    assert channel["people"] == [{"uid": LI, "name": "小李"}]
    assert (channel["bot"]["name"], channel["bot"]["status"]) == ("告警助手", "ready")

    async def status() -> str:
        rows = (await ops("GET", "/channels"))["data"]
        return next(c["bot"]["status"] for c in rows if c["bot"])

    world.message.down = True
    assert await status() == "unknown"
    world.message.down = False
    world.message.bots.clear()
    assert await status() == "deleted"
    renamed = await ops("PUT", f"/channels/{channel['channel_uuid']}", {**body, "name": "夜班"})
    assert renamed["name"] == "夜班", "没换机器人就不重新核对"


async def test_not_connected_has_no_bots(ops: Ops, world: World) -> None:
    world.m.settings.message_url = ""
    empty = {"open": False, "data": [], "total": 0}
    assert await ops("GET", "/channels/bots?kind=bot") == empty


def test_the_link_becomes_a_button() -> None:
    body = "供应商甲：费用 9\n查看：https://atlas.example.com/ops/alerts"
    assert split_link(body) == ("供应商甲：费用 9", "https://atlas.example.com/ops/alerts")
    english = "供应商甲: cost 9\nView: https://atlas.example.com/ops/alerts"
    assert split_link(english) == ("供应商甲: cost 9", "https://atlas.example.com/ops/alerts")
    assert split_link("供应商甲：费用 9") == ("供应商甲：费用 9", "")
    assert split_link("查看：没有地址") == ("查看：没有地址", "")
