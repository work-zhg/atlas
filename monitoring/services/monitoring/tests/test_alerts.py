"""告警：同一个对象同时只有一条、看到数回去了才算恢复、静默。"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from atlas_monitoring.alerts import AlertKind
from atlas_monitoring.errors import Conflict, NotFound, Unavailable
from fakes import World, definition

A = {"tenant_name": "企业甲", "model": "模型 A"}


async def firing(world: World) -> UUID:
    config = await world.publish(definition())
    await world.collect()
    world.alertmanager.firing = [world.fires(config, **A)]
    await world.sync()
    return config


async def past(world: World) -> int:
    since = world.clock() - timedelta(days=30)
    return (await world.m.alerts.history(search="", since=since, offset=0, limit=10))[1]


async def test_one_open_alert_per_object(world: World) -> None:
    config = await firing(world)
    await world.sync()
    (group,) = await world.m.alerts.groups()
    (alert,) = group.alerts
    assert (group.kind, group.config_uuid, alert.labels) == (AlertKind.BUSINESS, config, A)
    assert alert.values == {"model_cost": 8030.0, "model_calls": 51200.0}
    weekly, _ = await world.m.alerts.counts(world.clock() - timedelta(days=7))
    assert weekly == {config: 1}


async def test_recovery_needs_a_number_back_under_the_limit(world: World) -> None:
    await firing(world)
    world.alertmanager.firing = []
    world.analytics.error = Unavailable("ANALYTICS_STALE", "太旧")
    world.clock.forward(minutes=5)
    await world.collect()
    await world.sync()
    assert await world.m.alerts.groups(), "数断着：Alertmanager 说恢复了也不算"
    world.analytics.error = None
    world.clock.forward(minutes=5)
    await world.collect()
    await world.sync()
    assert await world.m.alerts.groups(), "数回来了，还超着"
    world.analytics.rows = [("企业甲", "模型 A", 100, 5)]
    world.clock.forward(minutes=5)
    await world.collect()
    await world.sync()
    assert await world.m.alerts.groups() == []
    assert await past(world) == 1


async def test_firing_again_before_it_is_settled_is_the_same_one(world: World) -> None:
    config = await firing(world)
    world.alertmanager.firing = []
    await world.sync()
    world.alertmanager.firing = [world.fires(config, **A)]
    await world.sync()
    (group,) = await world.m.alerts.groups()
    assert (len(group.alerts), group.alerts[0].resolved_at) == (1, None)


async def test_disabling_ends_its_alerts(world: World) -> None:
    config = await firing(world)
    await world.m.releases.disable(config, "小李")
    await world.sync()
    await world.sync()
    assert await world.m.alerts.groups() == [], "Prometheus 还没换规则，也不能又记成新的"
    assert await past(world) == 1


async def test_unknown_business_alerts_are_ignored(world: World) -> None:
    world.alertmanager.firing = [
        world.fires(uuid4(), **A),
        {"origin": "business", "config": "x", "alertname": "y"},
    ]
    await world.sync()
    assert await world.m.alerts.groups() == []


async def test_base_alerts(world: World) -> None:
    down = {"alertname": "服务没起来", "severity": "critical", "service": "report"}
    world.alertmanager.firing = [down]
    await world.sync()
    (group,) = await world.m.alerts.groups()
    assert (group.kind, group.name, group.config_uuid) == (AlertKind.BASE, "服务没起来", None)
    uuid = group.alerts[0].alert_uuid
    await world.m.alerts.silence([uuid], hours=2, reason="在修", who="小李")
    (silence,) = world.alertmanager.silences.values()
    assert {m["name"]: m["value"] for m in silence["matchers"]} == down
    assert silence["createdBy"] == "小李"
    await world.m.alerts.unsilence([uuid])
    assert world.alertmanager.silences == {}
    world.alertmanager.firing = []
    await world.sync()
    assert await world.m.alerts.groups() == []


async def test_silence_goes_away_with_the_alert(world: World) -> None:
    world.alertmanager.firing = [{"alertname": "x"}]
    await world.sync()
    ((group),) = await world.m.alerts.groups()
    uuid = group.alerts[0].alert_uuid
    await world.m.alerts.silence([uuid], hours=2, reason="", who="小李")
    world.alertmanager.firing = []
    await world.sync()
    assert world.alertmanager.silences == {}
    with pytest.raises(Conflict):
        await world.m.alerts.silence([uuid], hours=2, reason="", who="小李")
    with pytest.raises(NotFound):
        await world.m.alerts.unsilence([uuid4()])


async def test_alertmanager_down_still_settles_what_we_know(world: World) -> None:
    await firing(world)
    world.alertmanager.firing = []
    await world.m.alerts.reconcile()
    world.alertmanager.down = True
    world.analytics.rows = []
    world.clock.forward(minutes=5)
    await world.collect()
    await world.sync()
    assert await world.m.alerts.groups() == []
