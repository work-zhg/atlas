from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from atlas_monitoring.configs import Message
from atlas_monitoring.notify import ChannelIn, ChannelKind, MessageStatus, SystemAlerts
from fakes import LI, SMITH, WANG, World
from test_api import Ops
from test_api import ops as ops
from test_people import sender as sender

DOWN = {"alertname": "服务不可用", "severity": "critical", "service": "report"}
DOWN_TOO = {**DOWN, "service": "skill"}
SLOW = {"alertname": "请求变慢", "severity": "warning", "service": "report"}


async def person(world: World, accepts: SystemAlerts, name: str = "值班") -> UUID:
    data = ChannelIn(
        name,
        ChannelKind.PERSON,
        bot_uuid=world.message.create(),
        people=[LI, WANG],
        system_alerts=accepts,
    )
    return (await world.m.channels.create(data)).channel_uuid


async def fire(world: World, *alerts: dict[str, str]) -> None:
    world.alertmanager.firing = [*alerts]
    await world.sync()
    world.clock.forward(minutes=1)


async def told(world: World) -> list[tuple[str, str]]:
    return [(to, message.title) for to, message in await world.notify()]


async def test_nobody_asked_for_them(world: World) -> None:
    await person(world, SystemAlerts.NONE)
    await fire(world, DOWN)
    assert await world.notify() == []


@pytest.mark.parametrize(
    ("accepts", "titles"),
    [
        (SystemAlerts.CRITICAL, {"【平台告警·严重】服务不可用"}),
        (SystemAlerts.ALL, {"【平台告警·严重】服务不可用", "【平台告警·警告】请求变慢"}),
    ],
)
async def test_each_channel_picks_its_levels(
    world: World, accepts: SystemAlerts, titles: set[str]
) -> None:
    world.clock.until(10)
    await person(world, accepts)
    await fire(world, DOWN, SLOW)
    sent = await told(world)
    assert {to for to, _ in sent} == {"值班"}, "运维群由 Alertmanager 直接发，这里不重复发"
    assert {title for _, title in sent} == titles
    assert len(sent) == len(titles)


async def test_same_alert_of_several_services_is_one_message(world: World) -> None:
    await person(world, SystemAlerts.CRITICAL)
    world.alertmanager.summaries = {"report": "报表平台没有副本", "skill": "技能没有副本"}
    world.m.settings.page_url = "https://atlas.example.com/ops"
    await fire(world, DOWN, DOWN_TOO)
    ((_, message),) = await world.notify()
    assert isinstance(message, Message)
    first, second, link = message.body.split("\n")
    assert first.startswith("报表平台没有副本（从 ")
    assert second.startswith("技能没有副本（从 ")
    assert link == "查看：https://atlas.example.com/ops/alerts"


async def test_waits_for_the_rest_to_arrive(world: World) -> None:
    await person(world, SystemAlerts.CRITICAL)
    world.alertmanager.firing = [DOWN]
    await world.sync()
    assert await world.notify() == []
    world.clock.forward(minutes=1)
    assert len(await world.notify()) == 1


async def test_reminders_match_the_group(world: World) -> None:
    world.clock.until(10)
    await person(world, SystemAlerts.ALL)
    await fire(world, DOWN, SLOW)
    assert len(await world.notify()) == 2
    world.clock.forward(hours=1)
    assert await told(world) == [("值班", "【平台告警·严重】服务不可用")]
    world.clock.forward(days=1)
    assert len(await world.notify()) == 2


async def test_warnings_wait_for_the_day(world: World) -> None:
    world.clock.until(23)
    await person(world, SystemAlerts.ALL)
    await fire(world, DOWN, SLOW)
    assert await told(world) == [("值班", "【平台告警·严重】服务不可用")]
    world.clock.until(10)
    assert ("值班", "【平台告警·警告】请求变慢") in await told(world)


async def test_held_back_ones_are_not_sent(world: World) -> None:
    await person(world, SystemAlerts.CRITICAL)
    world.alertmanager.suppressed = [DOWN_TOO]
    await fire(world, DOWN, DOWN_TOO)
    ((_, message),) = await world.notify()
    assert len(message.body.split("\n")) == 1
    world.alertmanager.suppressed = []
    await world.sync()
    assert len(await world.notify()) == 1, "不再被压住，还在响就要说"


async def test_silenced_on_the_page(world: World) -> None:
    await person(world, SystemAlerts.CRITICAL)
    await fire(world, DOWN)
    (alert,) = await world.m.alerts.current()
    await world.m.alerts.silence([alert.alert_uuid], hours=2, reason="在修", who="小李")
    assert await world.notify() == []


async def test_recovery_is_told_once(world: World) -> None:
    world.clock.until(10)
    await person(world, SystemAlerts.ALL)
    await fire(world, DOWN, SLOW)
    await world.notify()
    await fire(world)
    assert await told(world) == [("值班", "【平台告警·已恢复】服务不可用")]
    assert await world.notify() == []


async def test_reaches_people_and_shows_on_the_page(ops: Ops, world: World, sender: Any) -> None:
    body = {
        "name": "值班",
        "kind": "person",
        "bot_uuid": str(world.message.create()),
        "people": [LI, WANG],
        "system_alerts": "critical",
    }
    channel = await ops("POST", "/channels", body)
    assert channel["system_alerts"] == "critical"
    await fire(world, DOWN)
    await world.notify()
    [notice] = world.message.notices.values()
    assert (notice["to"], notice["title"]) == ([LI, WANG], "【平台告警·严重】服务不可用")
    (alert,) = (await ops("GET", "/alerts"))["data"]
    assert [(t["channel"], t["status"]) for t in alert["told"]] == [("值班", MessageStatus.SENT)]
    (message,) = (await ops("GET", "/messages"))["data"]
    assert (message["channel"], message["level"]) == ("值班", "critical")
    off = await ops(
        "PUT", f"/channels/{channel['channel_uuid']}", {**body, "system_alerts": "none"}
    )
    assert off["system_alerts"] == "none"


async def test_rules_are_written_in_every_language(ops: Ops, world: World, sender: Any) -> None:
    data = ChannelIn(
        "值班",
        ChannelKind.PERSON,
        bot_uuid=world.message.create(),
        people=[LI, SMITH],
        system_alerts=SystemAlerts.CRITICAL,
    )
    await world.m.channels.create(data)
    world.alertmanager.summaries = {"report": "report 一个可用的副本都没有"}
    world.alertmanager.english = {
        "title_en": "Service unavailable",
        "summary_en": "report has no available replica",
    }
    await fire(world, DOWN)
    await world.notify()
    chinese, english = world.message.notices.values()
    assert (chinese["title"], english["title"]) == (
        "【平台告警·严重】服务不可用",
        "[Platform alert · Critical] Service unavailable",
    )
    assert english["text"].startswith("report has no available replica (since ")

    ops.locale = "en-US"
    (alert,) = (await ops("GET", "/alerts"))["data"]
    assert (alert["name"], alert["summary"]) == (
        "Service unavailable",
        "report has no available replica",
    )
    found = (await ops("GET", "/messages?search=unavailable"))["data"]
    assert [m["title"] for m in found] == ["[Platform alert · Critical] Service unavailable"]
    assert (await ops("GET", "/messages?search=nothing"))["data"] == []
