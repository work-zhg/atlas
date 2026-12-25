"""通知：发给谁、隔多久再提醒、只在白天、恢复了告诉谁、没发出去再试；渠道的登记。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import mock_pg
import pytest
from atlas_monitoring.errors import Conflict, Invalid
from atlas_monitoring.notify import (
    Channel,
    ChannelIn,
    ChannelKind,
    ChannelSender,
    MessageStatus,
    NotifyService,
    SendFailed,
)
from atlas_monitoring.notify.senders import bot_format_of
from atlas_monitoring.ops import CleanupJob
from fakes import World, definition, route
from sqlalchemy import delete

A = {"tenant_name": "企业甲", "model": "模型 A"}
B = {"tenant_name": "企业乙", "model": "模型 A"}


async def firing(world: World, *routes: dict[str, Any], who: Any = (A,)) -> UUID:
    config = await world.publish(definition(routes=list(routes)))
    world.analytics.rows = [(x["tenant_name"], x["model"], 9000, 60000) for x in who]
    await world.collect()
    world.alertmanager.firing = [world.fires(config, **x) for x in who]
    await world.sync()
    return config


async def recover(world: World) -> None:
    world.alertmanager.firing, world.analytics.rows = [], []
    world.clock.forward(minutes=5)
    await world.collect()
    await world.sync()


async def test_objects_of_one_round_share_a_message(world: World) -> None:
    await firing(world, route(await world.channel()), who=(A, B))
    ((to, message),) = await world.notify()
    assert (to, message.title) == ("财务群", "【严重】企业本月模型费用偏高")
    assert "企业甲 / 模型 A：模型费用 9,000 元" in message.body
    assert "企业乙" in message.body
    assert await world.notify() == [], "没到再提醒的时候"


@pytest.mark.parametrize(
    ("repeat", "hours", "count"), [("hourly", 1, 1), ("daily", 1, 0), ("daily", 24, 1)]
)
async def test_reminders(world: World, repeat: str, hours: int, count: int) -> None:
    await firing(world, route(await world.channel(), repeat=repeat))
    assert len(await world.notify()) == 1
    world.clock.forward(hours=hours)
    assert len(await world.notify()) == count


async def test_once_means_once(world: World) -> None:
    await firing(world, route(await world.channel(), repeat="once"))
    await world.notify()
    world.clock.forward(days=3)
    assert await world.notify() == []


async def test_daytime_only(world: World) -> None:
    world.clock.until(23)
    await firing(world, route(await world.channel(), hours="day"))
    assert await world.notify() == []
    world.clock.until(10)
    assert len(await world.notify()) == 1


async def test_unrouted_goes_to_the_fixed_channel(world: World) -> None:
    world.clock.until(10)
    other = route(await world.channel(), dimension="tenant_name", equals="企业乙")
    await firing(world, other)
    assert [to for to, _ in await world.notify()] == ["运维群"]


async def test_silenced_ones_wait(world: World) -> None:
    await firing(world, route(await world.channel()))
    (group,) = await world.m.alerts.groups()
    uuids = [a.alert_uuid for a in group.alerts]
    await world.m.alerts.silence(uuids, hours=2, reason="知道了", who="小李")
    assert await world.notify() == []
    world.clock.forward(hours=2)
    assert len(await world.notify()) == 1


async def test_numbers_arrive_before_the_first_message(world: World) -> None:
    config = await world.publish(definition(routes=[route(await world.channel())]))
    world.alertmanager.firing = [world.fires(config, **A)]
    await world.m.alerts.reconcile()
    assert await world.notify() == [], "还没有数，等一下"
    world.clock.forward(minutes=2)
    assert len(await world.notify()) == 1, "一直等不到也要发"


async def test_recovery_is_told_to_those_who_got_critical(world: World) -> None:
    critical = route(await world.channel("财务群"))
    warning = route(await world.channel("运营群"), level="warning")
    await firing(world, critical, warning)
    assert len(await world.notify()) == 2
    await recover(world)
    ((to, message),) = await world.notify()
    assert (to, message.title) == ("财务群", "【已恢复】企业本月模型费用偏高")
    assert await world.notify() == []


async def test_disabling_is_not_a_recovery(world: World) -> None:
    config = await firing(world, route(await world.channel()))
    await world.notify()
    await world.m.releases.disable(config, "小李")
    await world.sync()
    assert await world.notify() == []


async def test_failed_messages_are_tried_again(world: World) -> None:
    await firing(world, route(await world.channel(), repeat="once"))
    world.sender.fail = SendFailed("连不上")
    await world.notify()
    ((row,), _) = await world.m.notify.messages(search="", status=[], offset=0, limit=10)
    assert (row.status, row.attempts, row.error) == (MessageStatus.WAITING, 1, "连不上")
    ((alert,),) = [g.alerts for g in await world.m.alerts.groups()]
    (told,) = (await world.m.notify.told([alert.alert_uuid]))[alert.alert_uuid]
    assert told.status == MessageStatus.WAITING, "存下了，但还没发出去"
    channels = {c.name: c for c in await world.m.channels.all()}
    assert (channels["财务群"].failures, channels["财务群"].last_error) == (1, "连不上")
    for _ in range(20):
        world.clock.forward(hours=2)
        await world.notify()
    ((row,), total) = await world.m.notify.messages(
        search="", status=[MessageStatus.FAILED], offset=0, limit=10
    )
    assert (row.attempts, total) == (16, 1)
    world.sender.fail = None
    assert await world.m.notify.retry(row.message_uuid)
    assert len(await world.notify()) == 1
    assert not await world.m.notify.retry(row.message_uuid), "发出去了的不能再发"


async def test_partly_refused_mail_is_not_sent_again(world: World) -> None:
    await firing(world, route(await world.channel()))
    world.sender.fail = SendFailed("2 个地址里有 1 个被退回", partial=True)
    await world.notify()
    ((row,), _) = await world.m.notify.messages(search="", status=[], offset=0, limit=10)
    assert row.status == MessageStatus.PARTIAL


async def test_restart_between_saving_and_sending(world: World) -> None:
    """存好了、还没发就重启：起来接着发，不会再存一条。"""
    await firing(world, route(await world.channel()))
    await world.m.notify.plan()
    again = NotifyService(
        world.m.sessions,
        configs=world.m.configs,
        sender=world.sender,
        settings=world.m.settings,
        clock=world.clock,
    )
    await again.plan()
    await again.deliver()
    assert len(world.sender.sent) == 1


# ───────────────────────────── 渠道


@pytest.mark.parametrize(
    ("url", "known"),
    [
        ("https://open.feishu.cn/open-apis/bot/v2/hook/demo_x", "feishu"),
        ("https://oapi.dingtalk.com/robot/send?access_token=demo_x", "dingtalk"),
        ("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=demo_x", "wecom"),
        ("http://open.feishu.cn/x", None),
        ("https://open.feishu.cn.evil.example/x", None),
        ("https://user@open.feishu.cn/x", None),
        ("https://open.feishu.cn:8443/x", None),
        ("https://10.0.0.1/x", None),
    ],
)
def test_only_known_bots(url: str, known: str | None) -> None:
    assert bot_format_of(url) == known


async def test_bot_address_is_kept_encrypted(world: World) -> None:
    url = "https://open.feishu.cn/open-apis/bot/v2/hook/demo_secret"
    row = await world.m.channels.create(ChannelIn("群", ChannelKind.BOT, url))
    assert "demo_secret" not in str(mock_pg.rows("mon_channel"))
    assert row.url_hint == "…cret"
    sender = ChannelSender(world.m.settings, world.m.kms)
    assert await sender._url(row) == url
    await sender.aclose()
    renamed = await world.m.channels.update(row.channel_uuid, ChannelIn("改名", ChannelKind.BOT))
    assert (renamed.name, renamed.url_kms) == ("改名", row.url_kms)


async def test_channel_mistakes(world: World) -> None:
    channels = world.m.channels
    for wrong in (
        ChannelIn("", ChannelKind.MAIL, addresses=["a@b.cn"]),
        ChannelIn("群", ChannelKind.BOT),
        ChannelIn("群", ChannelKind.BOT, "https://example.com"),
        ChannelIn("邮件", ChannelKind.MAIL),
        ChannelIn("邮件", ChannelKind.MAIL, addresses=["不是邮箱"]),
    ):
        with pytest.raises(Invalid):
            await channels.create(wrong)
    fixed = (await channels.all())[0]
    with pytest.raises(Conflict):
        await channels.delete(fixed.channel_uuid)
    used = await world.channel()
    await world.m.configs.create(definition(routes=[route(used)]), "小李")
    with pytest.raises(Conflict) as caught:
        await channels.delete(used)
    assert caught.value.code == "CHANNEL_IN_USE"
    with pytest.raises(Conflict):
        await world.channel()


async def test_deleted_channel_falls_back_to_the_fixed_one(world: World) -> None:
    channel = await world.channel()
    await firing(world, route(channel))
    async with world.m.sessions() as s, s.begin():
        await s.execute(delete(Channel).where(Channel.channel_uuid == channel))
    assert [to for to, _ in await world.notify()] == ["运维群"]


async def test_old_history_is_deleted(world: World) -> None:
    from atlas_jobs import NoParams

    await firing(world, route(await world.channel()))
    await world.notify()
    await recover(world)
    await world.notify()
    job = CleanupJob(world.m.sessions, lambda: 180, world.clock)
    await job.execute(None, NoParams())  # type: ignore[arg-type]
    assert len(mock_pg.rows("mon_message")) == 2
    world.clock.forward(days=181)
    await job.execute(None, NoParams())  # type: ignore[arg-type]
    for table in ("mon_alert", "mon_message", "mon_delivery", "mon_release"):
        assert mock_pg.rows(table) == [], table
    assert len(mock_pg.rows("mon_config")) == 1
