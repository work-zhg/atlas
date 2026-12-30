from __future__ import annotations

from datetime import timedelta

import pytest
from atlas_jobs import NoParams
from atlas_monitoring.business.model import BizAlert, BizMessage, Notice
from atlas_monitoring.notify import Outgoing
from atlas_monitoring.ops import CleanupJob
from atlas_tenancy import SystemReason, TenantScope
from business_kit import ALL, City, Company, Person, beijing, level, rule, two_months
from sqlalchemy import func, select


@pytest.fixture
async def company(city: City) -> Company:
    found = await city.company("企业甲")
    two_months(city.warehouse, found.database)
    return found


@pytest.fixture
def admin(city: City, company: Company) -> Person:
    return city.person(company, "赵六", *ALL)


async def _until_ended(city: City, first: int, last: int) -> list[str]:
    said = []
    for day in range(first, last + 1):
        await city.morning(f"2026-12-{day}")
        said += [n["title"] for n in await city.nine()]
    return said


async def test_reminders_stop_after_seven(city: City) -> None:
    city.clock.now = beijing("2026-12-11T10:00")
    company = await city.company("企业甲", until="2026-12-10")
    two_months(city.warehouse, company.database)
    admin = city.person(company, "赵六", *ALL)
    await admin.publish(levels=[level(2000, await admin.channel())])
    await city.notify()
    assert len(city.around.notices) == 1
    assert len(await _until_ended(city, 11, 29)) == 7
    assert len(city.around.notices) == 8


async def test_no_reminders_any_hour_and_no_recovery(
    city: City, company: Company, admin: Person
) -> None:
    quiet = {"remind": "never", "window": "anytime", "tell_recovery": False}
    await admin.publish(levels=[level(8000, await admin.channel())], **quiet)
    await city.morning("2026-12-23")
    assert len(city.around.notices) == 1
    for day in ("2026-12-24", "2026-12-31", "2027-01-01"):
        await city.morning(day)
        await city.nine()
    assert (len(city.around.notices), await admin.firing()) == (1, [])


async def test_silence_and_getting_worse(city: City, company: Company, admin: Person) -> None:
    group = await admin.channel()
    levels = [level(8000, group), level(10000, group, level="critical")]
    await admin.publish(levels=levels)
    await city.morning("2026-12-23")
    await city.nine()
    (alert,) = await admin.firing()
    path = f"/alerts/{alert['alert_uuid']}"
    assert (await admin("GET", path))["silences"] == [
        {"until": "2027-01-01", "days": None},
        {"until": "2026-12-27", "days": 3},
        {"until": "2026-12-31", "days": 7},
    ]
    for wrong in ("2026-12-23", "2027-02-01"):
        body = {"until": wrong, "reason": "知道了"}
        assert (await admin("PUT", f"{path}/silence", body, status=422))["code"]
    await admin("PUT", f"{path}/silence", {"until": "2027-01-01", "reason": "知道了"})
    (alert,) = await admin.firing()
    assert alert["state"] == "silenced"
    assert alert["silence"] == {"until": "2027-01-01", "by": "赵六", "reason": "知道了"}
    assert await _until_ended(city, 24, 28) == []
    assert await _until_ended(city, 29, 29) == ["【业务告警·严重】本月模型费用超限"]
    (alert,) = await admin.firing()
    assert (alert["state"], alert["silence"]) == ("firing", None)
    await admin("DELETE", f"{path}/silence")
    assert await city.nine() == []
    await city.morning("2026-12-31")
    await city.nine()
    await city.morning("2027-01-01")
    await admin("PUT", f"{path}/silence", {"until": "2027-01-02", "reason": "晚了"}, status=409)


async def test_silencing_before_the_first_message(
    city: City, company: Company, admin: Person
) -> None:
    await admin.publish(levels=[level(8000, await admin.channel())])
    await city.morning("2026-12-23")
    (alert,) = await admin.firing()
    path = f"/alerts/{alert['alert_uuid']}/silence"
    await admin("PUT", path, {"until": "2026-12-24", "reason": "先别发"})
    assert await city.nine() == []
    await admin("DELETE", path)
    await city.notify()
    assert len(city.around.notices) == 1


async def test_hourly_limit_combines_the_rest(city: City, company: Company, admin: Person) -> None:
    city.world.m.settings.biz_notices_per_hour = 2
    group = await admin.channel()
    for i in range(5):
        worst = "critical" if i == 4 else "warning"
        await admin.publish(name=f"规则 {i}", levels=[level(7000, group, level=worst)])
    sent = await city.nine()
    assert [n["title"] for n in sent] == [
        "【业务告警·严重】规则 4",
        "【业务告警·警告】规则 0",
        "【业务告警】另有 3 条告警",
    ]
    states = []
    for alert in await admin.firing():
        (notice,) = (await admin("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
        states.append(notice["status"])
    assert sorted(states) == ["merged"] * 3 + ["sent"] * 2
    await admin.publish(name="又一条", levels=[level(7000, group)])
    await city.notify()
    assert len(city.around.notices) == 3
    (usage,) = (await city.ops("GET", "/monitoring/business/usage"))["data"]
    assert (usage["rules"], usage["running"], usage["firing"], usage["notices"]) == (6, 6, 6, 3)


async def test_failed_messages_can_be_sent_again(
    city: City, company: Company, admin: Person
) -> None:
    li = city.person(company, "林溪")
    person = await admin.channel("林溪", li.uid)
    city.around.failing["林溪"] = "未匹配到钉钉账号"
    await admin.publish(levels=[level(7000, person)])
    await city.nine()
    (alert,) = await admin.firing()
    path = f"/alerts/{alert['alert_uuid']}/notices"
    (notice,) = (await admin("GET", path))["data"]
    assert (notice["status"], notice["channel"]) == ("failed", "林溪")
    assert "未匹配到钉钉账号" in notice["error"]
    (channel,) = (await admin("GET", "/channels"))["data"]
    assert "未匹配到钉钉账号" in channel["error"]
    city.around.failing.clear()
    await admin("POST", f"/notices/{notice['notice_uuid']}/resend")
    await city.notify()
    (notice,) = (await admin("GET", path))["data"]
    assert (notice["status"], notice["error"]) == ("sent", None)
    await admin("POST", f"/notices/{notice['notice_uuid']}/resend", status=404)


async def test_channels(city: City, company: Company, admin: Person) -> None:
    city.world.m.settings.biz_max_channels = 2
    first = await admin.channel("财务群")
    assert (await admin("POST", f"/channels/{first}/test"))["error"] is None
    (test,) = city.around.told(company)
    assert "赵六在业务告警中发送的测试消息" in test["text"]
    await admin.channel("值班")
    body = {"name": "第三个", "kind": "bot", "bot_uuid": str(company.bot("group", "x"))}
    assert (await admin("POST", "/channels", body, status=409))["code"] == "CHANNELS_FULL"
    assert (await admin("POST", "/channels", {**body, "name": "值班"}, status=409))["code"] == (
        "NAME_TAKEN"
    )
    mail = await admin("POST", "/channels", {**body, "kind": "mail"}, status=422)
    assert mail["message"] == "业务告警不支持邮件渠道"
    await admin("PUT", f"/channels/{first}", {**body, "name": "财务群 2"})
    app = {**body, "kind": "person", "bot_uuid": str(company.bot("app", "通知"))}
    changed = await admin("PUT", f"/channels/{first}", {**app, "people": [admin.uid]}, status=422)
    assert changed["message"] == "渠道类型不支持修改，请新建渠道"
    names = [c["name"] for c in (await admin("GET", "/channels"))["data"]]
    assert names == ["财务群 2", "值班"]


async def test_platform_messages_go_first(city: City, company: Company, admin: Person) -> None:
    await admin.publish(levels=[level(7000, await admin.channel())])
    channel = await city.world.channel("平台值班")
    city.clock.now = beijing("2026-12-24T09:00")
    async with city.world.m.sessions() as s, s.begin():
        s.add(
            Outgoing(
                channel_uuid=channel,
                channel_name="平台值班",
                level="critical",
                heading="平台的",
                words="平台的",
                objects=1,
                next_try_at=city.clock(),
            )
        )
    await city.notify()
    assert city.around.notices == {}
    assert [m.title for _, m in await city.world.notify()] == ["平台的"]
    await city.notify()
    assert len(city.around.notices) == 1


async def test_old_records_are_removed(city: City, company: Company, admin: Person) -> None:
    uuid = await admin.publish(levels=[level(7000, await admin.channel())])
    await city.nine()
    await admin("POST", f"/rules/{uuid}/disable")
    await admin("POST", f"/rules/{uuid}/enable")
    later = city.clock() + timedelta(days=200)
    job = CleanupJob(city.world.m.sessions, lambda: 180, lambda: later)
    await job.execute(None, NoParams())  # type: ignore[arg-type]
    with TenantScope.system(SystemReason.SWEEP):
        async with city.world.m.sessions() as s:
            left = [
                await s.scalar(select(func.count()).select_from(x))
                for x in (BizAlert, Notice, BizMessage)
            ]
    assert left == [1, 0, 0]
    assert rule()["name"] == (await admin.firing())[0]["name"]
