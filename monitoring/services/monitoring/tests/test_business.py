from __future__ import annotations

from datetime import date
from typing import Any

from business_kit import ALL, City, level, rule, two_months


async def test_the_month_from_the_design(city: City) -> None:
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    wang = city.person(company, "王五", *ALL)
    finance, boss = await wang.channel("财务群"), await wang.channel("总经理")
    levels = [level(8000, finance), level(10000, finance, boss, level="critical")]
    await wang.publish(levels=levels)
    assert await wang.firing() == []

    await city.morning("2026-12-23")
    (alert,) = await wang.firing()
    assert (alert["level"], alert["value"]) == ("warning", "8,297.57 元")
    assert (alert["object"], alert["condition"]) == ("", "大于 8,000 元")
    assert city.around.notices == {}
    (told,) = await city.nine()
    assert told["title"] == "【业务告警·警告】本月模型费用超限"
    assert "模型费用（本月）：8,297.57 元" in told["text"]
    assert "数据截至 2026-12-23" in told["text"]
    assert told["button"]["url"].endswith(f"/monitoring-ui/alerts?id={alert['alert_uuid']}")

    reminded = []
    for day in range(24, 29):
        await city.morning(f"2026-12-{day}")
        reminded += await city.nine()
    assert [n["title"] for n in reminded] == ["【业务告警·警告】本月模型费用超限"] * 5

    await city.morning("2026-12-29")
    (alert,) = await wang.firing()
    assert (alert["level"], alert["value"]) == ("critical", "10,149.53 元")
    raised = await city.nine()
    assert [n["title"] for n in raised] == ["【业务告警·严重】本月模型费用超限"] * 2
    kinds = (await wang("GET", f"/alerts/{alert['alert_uuid']}/notices"))["data"]
    assert [n["kind"] for n in kinds] == ["level"] * 2 + ["reminder"] * 5 + ["fired"]

    city.warehouse.use(company.database, date(2027, 1, 1), cost=300)
    await city.morning("2026-12-31")
    assert len(await wang.firing()) == 1
    await city.nine()
    await city.morning("2027-01-01")
    assert await wang.firing() == []
    (gone,) = await wang.ended()
    assert (gone["end_reason"], gone["value"]) == ("new_period", "10,149.53 元")
    recovered = await city.nine()
    assert {n["title"] for n in recovered} == {"【业务告警·已恢复】本月模型费用超限"}
    assert "已进入新的统计周期，重新累计" in recovered[0]["text"]
    assert "300 元" in recovered[0]["text"]


async def test_nothing_new_means_nothing_to_compute(city: City) -> None:
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    wang = city.person(company, "王五", *ALL)
    await wang.publish(levels=[level(8000, await wang.channel())])
    await city.morning("2026-12-23")
    asked = [sql for _, sql in city.warehouse.ran if "SUM" in sql]
    await city.evaluate()
    await city.evaluate()
    assert [sql for _, sql in city.warehouse.ran if "SUM" in sql] == asked
    assert len(await city.nine()) == 1
    assert await city.nine() == []


async def test_rules_on_the_same_numbers_ask_once(city: City) -> None:
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    wang = city.person(company, "王五", *ALL)
    channel = await wang.channel()
    for i in range(3):
        await wang.publish(name=f"规则 {i}", levels=[level(8000 + i, channel)])
    await wang.publish(name="调用", metric="model_calls", levels=[level(9, channel)])
    city.warehouse.ran.clear()
    await city.morning("2026-12-23")
    assert len([sql for _, sql in city.warehouse.ran if "SUM" in sql]) == 1
    assert len(await wang.firing()) == 4


async def test_no_numbers_keeps_everything_as_it_was(city: City) -> None:
    from atlas_monitoring.business.warehouse import Why

    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    wang = city.person(company, "王五", *ALL)
    await wang.publish(levels=[level(8000, await wang.channel())])
    await city.morning("2026-12-23")
    city.warehouse.down = Why.UNREACHABLE
    await city.morning("2026-12-24")
    assert len(await wang.firing()) == 1
    late = (await wang("GET", "/catalog"))["data"]
    assert late == {"until": "2026-12-23", "late": None}
    city.clock.forward(hours=5)
    assert (await wang("GET", "/catalog"))["data"]["late"] == "2026-12-24"

    city.warehouse.down = Why.DENIED
    for _ in range(3):
        city.clock.forward(minutes=11)
        await city.evaluate()
    (metric,) = city.business.evaluator.board.collect()
    assert metric.samples[0].value == 1
    (row,) = (await city.ops("GET", "/monitoring/business/usage"))["data"]
    assert (row["name"], row["failures"]) == ("企业甲", 4)
    assert row["error"] == "分析库拒绝了该账号的访问"

    city.warehouse.down = None
    city.clock.forward(minutes=40)
    await city.evaluate()
    assert (await wang.firing())[0]["value"] == "8,667.80 元"
    assert city.business.evaluator.board._failing == 0


async def test_each_object_is_judged_alone(city: City) -> None:
    company = await city.company("企业甲")
    day = date(2026, 12, 22)
    for i, cost in enumerate((900, 5200, 6100, 4600)):
        city.warehouse.use(
            company.database, day, dept_uuid=f"d-{i}", dept_name=f"部门 {i}", cost=cost
        )
    wang = city.person(company, "王五", *ALL)
    channel = await wang.channel()
    levels = [level(4500, channel), level(6000, channel, level="critical")]
    uuid = await wang.publish(name="部门费用超限", group="dept", levels=levels)
    rows = await wang.firing()
    assert [(a["object"], a["level"]) for a in rows] == [
        ("部门 2", "critical"),
        ("部门 3", "warning"),
        ("部门 1", "warning"),
    ]
    critical, warning = await city.nine()
    assert "模型费用（本月），按部门：" in warning["text"]
    assert "部门 1　5,200 元" in warning["text"] and "部门 3　4,600 元" in warning["text"]
    assert "部门 2　6,100 元" in critical["text"]
    assert warning["button"]["url"].endswith("/monitoring-ui/alerts")

    (row,) = (await wang("GET", "/rules"))["data"]
    assert (row["firing"], row["channels"]) == (3, ["财务群"])
    assert row["summary"] == ["模型费用", "本月", "按部门"]
    await wang("POST", f"/rules/{uuid}/disable")
    assert await wang.firing() == []
    assert {a["end_reason"] for a in await wang.ended()} == {"stopped"}
    assert await city.nine() == []


async def test_a_day_without_calls_is_a_zero(city: City) -> None:
    company = await city.company("企业甲")
    wang = city.person(company, "王五", *ALL)
    city.warehouse.use(company.database, date(2026, 12, 21), call_count=50)
    channel = await wang.channel()
    only = [{"key": "u-1", "name": "沈安"}]
    quiet: dict[str, Any] = {"metric": "model_calls", "span": "day", "within": "user", "only": only}
    await wang.publish(name="没人用了", **quiet, levels=[level(10, channel, op="below")])
    (alert,) = await wang.firing()
    assert (alert["object"], alert["value"], alert["condition"]) == ("沈安", "0 次", "小于 10 次")
    rate = {"metric": "model_failures", "span": "day"}
    await wang.publish(name="失败率", **rate, levels=[level(5, channel)])
    assert len(await wang.firing()) == 1
    city.warehouse.use(company.database, date(2026, 12, 23), call_count=80, success_count=60)
    await city.morning("2026-12-23")
    (failing,) = await wang.firing()
    assert (failing["name"], failing["value"]) == ("失败率", "25%")
    city.warehouse.use(company.database, date(2026, 12, 25), call_count=0)
    await city.morning("2026-12-24")
    assert {a["name"] for a in await wang.firing()} == {"没人用了"}


async def test_older_data_is_not_judged(city: City) -> None:
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    wang = city.person(company, "王五", *ALL)
    await wang.publish(levels=[level(8000, await wang.channel())])
    await city.morning("2026-12-23")
    city.warehouse.release(date(2026, 12, 10))
    await city.evaluate()
    city.clock.forward(minutes=2)
    await city.evaluate()
    assert len(await wang.firing()) == 1


async def test_deadline_text_and_languages(city: City) -> None:
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    wang = city.person(company, "王五", *ALL)
    smith = city.person(company, "Smith", *ALL, locale="en-US")
    channel = await wang.channel("值班", wang.uid, smith.uid)
    await wang.publish(levels=[level(7000, channel, level="critical")])
    chinese, english = await city.nine()
    assert chinese["title"] == "【业务告警·严重】本月模型费用超限"
    assert english["title"] == "[Business alert · Critical] 本月模型费用超限"
    assert "Model cost (this month): 7,853.07 CNY" in english["text"]
    (alert,) = await smith.firing()
    assert (alert["value"], alert["condition"]) == ("7,853.07 CNY", "above 7,000 CNY")
    assert alert["category"]["title"] == "Cost"
    draft = rule(name="", levels=[level(1)])
    refused = await smith("POST", "/rules", {"definition": draft}, status=422)
    assert refused["message"] == "Enter a rule name"
