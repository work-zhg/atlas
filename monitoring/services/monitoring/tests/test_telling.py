from __future__ import annotations

from atlas_dataviews import ViewsUnreadable, Why
from kit import City, rule, when
from sqlalchemy import text


async def test_not_computed_is_not_recovered(city: City) -> None:
    lin = city.lin()
    await lin.save(rule(when("cost > 50", await lin.channel())))
    await city.notify()
    city.spend({"研发部": 1})
    city.updated("2026-12-30T14:32")
    city.lake.refuses = ViewsUnreadable(Why.TIMEOUT)
    for minutes in (0, 1, 2):
        city.clock.forward(minutes=minutes, seconds=1)
        await city.evaluate()
    assert len(await lin.firing()) == 1
    (row,) = (await lin("GET", "/rules"))["data"]
    assert row["trouble"] == str(ViewsUnreadable(Why.TIMEOUT).message)
    assert _gauge(city) == 1
    city.lake.refuses = None
    city.clock.forward(minutes=6)
    await city.evaluate()
    assert await lin.firing() == []
    assert _gauge(city) == 0


def _gauge(city: City) -> float:
    (metric,) = city.m.evaluator.board.collect()
    return metric.samples[0].value


async def test_coming_back_within_half_an_hour_is_the_same_alert(city: City) -> None:
    lin = city.lin()
    await lin.save(rule(when("cost > 50", await lin.channel())))
    await city.notify()
    (first,) = await lin.firing()
    for at, cost in (("14:32", 1), ("14:50", 99)):
        city.spend({"研发部": cost})
        city.updated(f"2026-12-30T{at}")
        await city.tick()
    (again,) = await lin.firing()
    assert (again["alert_uuid"], again["value"]) == (first["alert_uuid"], "99 元")
    assert len(lin.told()) == 1
    for at, cost in (("15:00", 1), ("15:40", 80)):
        city.spend({"研发部": cost})
        city.updated(f"2026-12-30T{at}")
        await city.tick()
    (new,) = await lin.firing()
    assert new["alert_uuid"] != first["alert_uuid"]
    assert [n["title"][6:8] for n in lin.told()] == ["警告", "已恢", "警告"]


async def test_lost_database_is_told_to_operations(city: City) -> None:
    lin = city.lin()
    await lin.save(rule(when("cost > 50", await lin.channel())))
    city.lake.fails = ViewsUnreadable(Why.UNREACHABLE)
    for _ in range(3):
        assert _gauge(city) == 0
        city.clock.forward(seconds=30)
        await city.evaluate()
    assert _gauge(city) == 1
    city.lake.fails = None
    city.clock.forward(seconds=30)
    await city.evaluate()
    assert _gauge(city) == 0


async def test_reminders_stop_after_seven(city: City) -> None:
    lin = city.lin()
    await lin.save(rule(when("cost > 50", await lin.channel())))
    await city.notify()
    for day in range(10):
        city.clock.at("2026-12-31T08:59")
        city.clock.forward(days=day)
        await city.notify()
        before = len(lin.told())
        city.clock.forward(minutes=2)
        await city.notify()
        assert len(lin.told()) == before + (day < 7)
    (alert,) = await lin.firing()
    notices = await lin("GET", f"/alerts/{alert['alert_uuid']}/notices", limit=20)
    assert [n["kind"] for n in notices["data"]] == ["reminder"] * 7 + ["fired"]


async def test_many_objects_make_one_message(city: City) -> None:
    lin = city.lin()
    city.spend({f"部门{i:02d}": 100 + i for i in range(30)})
    await lin.save(rule(when("cost > 50", await lin.channel()), window="daytime"))
    city.clock.at("2026-12-30T22:00")
    await city.notify()
    assert lin.told() == []
    city.clock.at("2026-12-31T09:00")
    await city.notify()
    (told,) = lin.told()
    lines = [line.strip() for line in told["text"].splitlines()]
    assert (lines[0], lines[5]) == ("· 部门29　129 元", "· 另有 25 个")
    assert (await lin("GET", "/alerts"))["total"] == 30


async def test_silence_holds_until_it_gets_critical(city: City) -> None:
    lin = city.lin()
    group, chief = await lin.channel(), await lin.channel("总监群")
    conditions = when("cost > 50", group), when("cost > 200", chief, level="critical")
    await lin.save(rule(*conditions))
    (alert,) = await lin.firing()
    path = f"/alerts/{alert['alert_uuid']}/silence"
    await lin("PUT", path, {"until": "2026-01-01"}, status=422)
    await lin("PUT", path, {"until": "2027-01-06", "reason": "月底集中跑批"})
    await city.notify()
    assert lin.told() == []
    (muted,) = await lin.firing()
    assert (muted["state"], muted["silence"]["by"]) == ("silenced", "林溪")
    city.spend({"研发部": 300})
    city.updated("2026-12-30T14:32")
    await city.tick()
    (worse,) = await lin.firing()
    assert (worse["state"], worse["level"]) == ("firing", "critical")
    assert len(lin.told()) == 2
    await lin("DELETE", path)


async def test_too_many_messages_are_merged(city: City) -> None:
    city.m.settings.biz_notices_per_hour = 1
    lin = city.lin()
    group, other = await lin.channel(), await lin.channel("另一个群")
    await lin.save(rule(when("cost > 50", group, other)))
    await city.notify()
    assert sorted(n["title"] for n in lin.told()) == [
        "【监控告警·警告】部门费用超限",
        "【监控告警】另有 1 条告警",
    ]
    (alert,) = await lin.firing()
    notices = (await lin("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
    assert sorted(n["status"] for n in notices) == ["merged", "sent"]


async def test_failed_notice_can_be_resent(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    city.around.failing["费用群"] = "机器人已被移出群"
    await lin.save(rule(when("cost > 50", group)))
    for _ in range(16):
        await city.notify()
        city.clock.forward(minutes=61)
    (alert,) = await lin.firing()
    (notice,) = (await lin("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
    assert (notice["status"], notice["error"]) == ("failed", "机器人已被移出群")
    (channel,) = (await lin("GET", "/channels"))["data"]
    assert channel["error"] == "机器人已被移出群"
    city.around.failing.clear()
    await lin("POST", f"/notices/{notice['notice_uuid']}/resend")
    await city.notify()
    (notice,) = (await lin("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
    assert notice["status"] == "sent"
    await lin("POST", f"/notices/{notice['notice_uuid']}/resend", status=404)


async def test_late_data_is_said_on_the_list(city: City) -> None:
    lin = city.lin()
    await lin.save(rule(when("cost > 50", await lin.channel())))
    assert (await lin("GET", "/alerts"))["late"] is None
    city.clock.at("2026-12-30T16:00")
    assert (await lin("GET", "/alerts"))["late"] == "2026-12-30T14:27:00+08:00"


async def test_trend_starts_when_it_fired(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    await lin.save(rule(when("cost > 50", group), when("cost > 200", group, level="critical")))
    city.spend({"研发部": 120})
    city.updated("2026-12-30T14:32")
    await city.tick()
    (alert,) = await lin.firing()
    trend = (await lin("GET", f"/alerts/{alert['alert_uuid']}/trend"))["data"]
    assert [p["value"] for p in trend["points"]] == [90, 120]
    assert (trend["title"], trend["unit"]) == ("今日费用", "元")
    assert trend["thresholds"] == [
        {"level": "warning", "value": 50},
        {"level": "critical", "value": 200},
    ]


async def test_cleanup_keeps_what_still_fires(city: City) -> None:
    from atlas_jobs import NoParams
    from atlas_monitoring.ops import CleanupJob

    lin = city.lin()
    await lin.save(rule(when("cost > 50", await lin.channel())))
    city.spend({"财务部": 80})
    city.updated("2026-12-30T14:32")
    await city.tick()
    city.clock.forward(days=400)
    job = CleanupJob(city.m.sessions, lambda: 90, city.clock)
    await job.execute(None, NoParams())  # type: ignore[arg-type]
    assert len(await lin.firing()) == 1
    assert await lin.ended() == []
    async with city.m.sessions() as s:
        assert await s.scalar(text("SELECT 1")) == 1
