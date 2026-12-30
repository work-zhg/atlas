from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from atlas_monitoring.business.warehouse import Why
from business_kit import ALL, City, Company, Person, level, rule, two_months

COST_ADMIN = ("cost_alert:manage",)
READER = ("cost_alert:view", "calls_alert:view")


@pytest.fixture
async def company(city: City) -> Company:
    found = await city.company("企业甲")
    two_months(city.warehouse, found.database)
    return found


@pytest.fixture
def admin(city: City, company: Company) -> Person:
    return city.person(company, "赵六", *ALL)


async def test_roles_decide_what_you_see_and_do(
    city: City, company: Company, admin: Person
) -> None:
    channel = await admin.channel()
    cost = await admin.publish(levels=[level(7000, channel)])
    calls = await admin.publish(
        name="调用偏高", metric="model_calls", levels=[level(1000, channel)]
    )
    finance = city.person(company, "王五", *COST_ADMIN)
    reader = city.person(company, "李四", *READER)
    nobody = city.person(company, "宋词")

    me = await finance("GET", "/me")
    assert me["categories"] == [{"key": "cost", "title": "费用", "manage": True}]
    assert (me["channels"], me["ready"]) == (False, True)
    assert [r["name"] for r in (await finance("GET", "/rules"))["data"]] == ["本月模型费用超限"]
    assert [a["name"] for a in await finance.firing()] == ["本月模型费用超限"]
    assert {m["key"] for m in (await finance("GET", "/catalog"))["metrics"]} == {"model_cost"}
    await finance("GET", f"/rules/{calls}", status=404)
    options = {"metric": "model_calls", "dimension": "dept"}
    assert (await finance("GET", "/options", status=403, **options))["code"] == "ALERT_FORBIDDEN"
    peek = {"definition": rule(metric="model_calls", levels=[level(1)])}
    await finance("POST", "/rules/preview", peek, status=403)
    assert (await finance("POST", "/rules", peek, status=403))["code"] == "ALERT_READ_ONLY"
    moved = {"definition": rule(metric="model_calls", levels=[level(1)]), "revision": 1}
    await finance("PUT", f"/rules/{cost}", moved, status=403)
    await finance("PUT", f"/rules/{cost}", {**moved, "definition": rule(levels=[level(1)])})
    assert (await finance("GET", "/channels/choices"))["data"][0]["name"] == "财务群"
    assert (await finance("GET", "/channels", status=403))["code"] == "CHANNEL_FORBIDDEN"

    assert len(await reader.firing()) == 2
    (alert, _) = await reader.firing()
    assert alert["category"]["manage"] is False
    body = {"definition": rule(name="新的", levels=[level(1)])}
    await reader("POST", "/rules/preview", body)
    silence = {"until": "2026-12-24", "reason": "试试"}
    for method, path, sent in (
        ("POST", "/rules", body),
        ("PUT", f"/rules/{cost}", {**body, "revision": 2}),
        ("DELETE", f"/rules/{cost}", None),
        ("POST", f"/rules/{cost}/enable", None),
        ("POST", f"/rules/{cost}/disable", None),
        ("POST", f"/rules/{cost}/copy", None),
        ("POST", f"/rules/{cost}/rollback", {"version": 1, "revision": 2}),
        ("PUT", f"/alerts/{alert['alert_uuid']}/silence", silence),
        ("DELETE", f"/alerts/{alert['alert_uuid']}/silence", None),
        ("DELETE", f"/channels/{channel}", None),
        ("POST", f"/channels/{channel}/test", None),
    ):
        answer = await reader(method, path, sent, status=403)
        assert answer["code"] in ("ALERT_READ_ONLY", "CHANNEL_FORBIDDEN")

    assert (await nobody("GET", "/me"))["categories"] == []
    assert (await nobody("GET", "/rules"))["data"] == []
    assert await nobody.firing() == []
    await nobody("GET", f"/rules/{cost}", status=404)
    await nobody("GET", "/channels/choices", status=403)
    assert (await admin("GET", "/rules"))["total"] == 2


async def test_life_of_a_rule(city: City, company: Company, admin: Person) -> None:
    group = await admin.channel()
    given = rule(levels=[level(None)])
    uuid = (await admin("POST", "/rules", {"definition": given}))["rule_uuid"]
    one = await admin("GET", f"/rules/{uuid}")
    assert (one["state"], one["dirty"], one["live_version"]) == ("draft", False, None)
    refused = await admin(
        "PUT",
        f"/rules/{uuid}",
        {"definition": given, "revision": 1, "publish": True},
        status=422,
    )
    fields = [p["field"] for p in refused["details"]["problems"]]
    assert fields == ["levels.0.value", "levels.0.channels"]
    await admin("POST", f"/rules/{uuid}/enable", status=409)

    good = rule(levels=[level(7000, group)])
    save = {"definition": good, "revision": 1, "publish": True}
    await admin("PUT", f"/rules/{uuid}", save)
    assert len(await admin.firing()) == 1
    again = await admin("PUT", f"/rules/{uuid}", save, status=409)
    assert (again["code"], again["message"]) == ("RULE_CHANGED", "规则已被赵六修改，请刷新后重试")

    higher = rule(levels=[level(9000, group), level(12000, group, level="critical")])
    await admin("PUT", f"/rules/{uuid}", {"definition": higher, "revision": 2})
    one = await admin("GET", f"/rules/{uuid}")
    assert (one["dirty"], one["state"], one["definition"]["levels"][0]["value"]) == (
        True,
        "on",
        9000,
    )
    assert len(await admin.firing()) == 1
    await admin("PUT", f"/rules/{uuid}", {"definition": higher, "revision": 3, "publish": True})
    assert await admin.firing() == []
    assert (await admin.ended())[0]["end_reason"] == "back"
    versions = (await admin("GET", f"/rules/{uuid}/versions"))["data"]
    assert [v["changes"] for v in versions] == [
        "警告条件调整为大于 9,000 元；新增严重条件：大于 12,000 元",
        "新建",
    ]
    await admin("POST", f"/rules/{uuid}/rollback", {"version": 1, "revision": 4})
    assert len(await admin.firing()) == 1
    versions = (await admin("GET", f"/rules/{uuid}/versions"))["data"]
    assert (versions[0]["version"], versions[0]["changes"]) == (3, "回滚到第 1 版")

    copied = (await admin("POST", f"/rules/{uuid}/copy"))["rule_uuid"]
    await admin("POST", f"/rules/{uuid}/copy")
    names = [r["name"] for r in (await admin("GET", "/rules"))["data"]]
    assert names == ["本月模型费用超限 副本 2", "本月模型费用超限 副本", "本月模型费用超限"]
    assert (await admin("GET", f"/rules/{copied}"))["state"] == "draft"
    drafts = await admin("GET", "/rules", state="draft", search="副本", category="cost")
    assert drafts["total"] == 2

    await admin("DELETE", f"/rules/{uuid}")
    assert await admin.firing() == []
    assert (await admin.ended())[0]["end_reason"] == "stopped"
    (gone, *_) = await admin.ended()
    assert (await admin("GET", f"/alerts/{gone['alert_uuid']}/trend"))["data"] is None
    await admin("GET", f"/rules/{uuid}", status=404)


async def test_a_different_question_closes_the_old_answers(
    city: City, company: Company, admin: Person
) -> None:
    group = await admin.channel()
    uuid = await admin.publish(levels=[level(7000, group)])
    by_dept = {"definition": rule(group="dept", levels=[level(7000, group)])}
    await admin("PUT", f"/rules/{uuid}", {**by_dept, "revision": 1, "publish": True})
    assert [a["object"] for a in await admin.firing()] == ["研发部"]
    assert [a["end_reason"] for a in await admin.ended()] == ["changed"]
    assert len(await city.nine()) == 1


async def test_preview_answers_everything_the_page_shows(
    city: City, company: Company, admin: Person
) -> None:
    group = await admin.channel()
    city.warehouse.use(
        company.database, date(2026, 12, 21), model="qwen3-embedding-4b", call_count=70
    )
    body: dict[str, Any] = {
        "definition": rule(levels=[level(8000, group), level(7000, group, level="critical")])
    }
    city.warehouse.release(date(2026, 12, 29), company.database)
    shown = await admin("POST", "/rules/preview", body)
    assert (shown["until"], shown["late"], shown["problems"]) == ("2026-12-29", None, [])
    assert (shown["chosen"]["value"], shown["chosen"]["level"]) == ("10,149.53 元", "critical")
    assert (len(shown["current"]), len(shown["previous"])) == (29, 30)
    assert shown["current"][22] == {"day": "2026-12-23", "value": 8297.57}
    assert shown["previous"][-1] == {"day": "2026-11-30", "value": 7881.86}
    assert shown["reach"] == [
        {"this_on": "2026-12-23", "last_on": None, "days": 0},
        {"this_on": "2026-12-20", "last_on": "2026-11-26", "days": 0},
    ]
    assert (shown["rising"]["count"], shown["rising"]["channels"]) == (1, [group])
    assert shown["note"]["title"] == "【业务告警·严重】本月模型费用超限"
    assert shown["gap"]["names"] == ["qwen3-embedding-4b"]
    assert shown["gap"]["note"] == "未设置单价，费用按 0 计算"

    uuid = await admin.publish(levels=[level(7000, group)])
    known = await admin("POST", "/rules/preview", {**body, "rule_uuid": uuid})
    assert known["rising"]["count"] == 0

    calm = {"definition": rule(name="", levels=[level(99999)])}
    shown = await admin("POST", "/rules/preview", calm)
    assert "模型费用（本月）：触发时的数值" in shown["note"]["body"]
    assert [p["message"] for p in shown["problems"]] == [
        "请输入规则名称",
        "请为每个条件选择通知对象",
    ]
    unfinished = {"definition": rule(within="dept", levels=[level(1)])}
    shown = await admin("POST", "/rules/preview", unfinished)
    assert (shown["chosen"], shown["problems"][0]["message"]) == (None, "请选择部门")


async def test_preview_by_object_and_by_day(city: City, company: Company, admin: Person) -> None:
    for i in range(8):
        city.warehouse.use(
            company.database,
            date(2026, 12, 22),
            user_uuid=f"p-{i}",
            user_name=f"人员 {i}",
            call_count=1000 * i,
            success_count=900 * i,
        )
    by_user = {"metric": "model_calls", "span": "day", "group": "user"}
    body = {"definition": rule(**by_user, levels=[level(5500)]), "chosen": "p-3", "limit": 3}
    shown = await admin("POST", "/rules/preview", body)
    assert (shown["count"], shown["firing"]) == (9, 2)
    assert [(o["name"], o["value"]) for o in shown["objects"]] == [
        ("人员 7", "7,000 次"),
        ("人员 6", "6,000 次"),
        ("人员 5", "5,000 次"),
    ]
    assert (shown["chosen"]["name"], len(shown["current"]), shown["previous"]) == (
        "人员 3",
        30,
        [],
    )
    assert shown["current"][-1]["value"] == 3000
    top = await admin("POST", "/rules/preview", {**body, "chosen": "p-7"})
    assert top["reach"] == [{"this_on": None, "last_on": None, "days": 1}]
    assert "人员 7　7,000 次" in top["note"]["body"]
    rate = {"metric": "model_failures", "span": "day", "group": "user"}
    body = {"definition": rule(**rate, levels=[level(5)]), "limit": 50}
    shown = await admin("POST", "/rules/preview", body)
    assert shown["objects"][-1]["value"] is None


async def test_too_many_objects(city: City, company: Company, admin: Person) -> None:
    group = await admin.channel()
    city.world.m.settings.biz_max_objects = 3
    day = date(2026, 12, 22)
    for i in range(2):
        city.warehouse.use(company.database, day, user_uuid=f"p-{i}", user_name=f"人员 {i}", cost=i)
    fits = {"group": "user", "levels": [level(0.5, group)]}
    await admin.publish(name="刚好", **fits)
    city.warehouse.use(company.database, day, user_uuid="p-9", user_name="人员 9", cost=9)
    city.clock.forward(minutes=2)
    body = {"definition": rule(**fits), "publish": True}
    refused = await admin("POST", "/rules", body, status=422)
    assert refused["message"] == "当前分组有 4 个对象，上限为 3 个，请添加筛选"
    for i in range(10, 14):
        city.warehouse.use(
            company.database, date(2026, 12, 23), user_uuid=f"p-{i}", user_name="新人", cost=i
        )
    await city.morning("2026-12-23")
    assert len(await admin.firing()) == 3
    (row,) = (await admin("GET", "/rules"))["data"]
    assert row["problem"] == "当前有 8 个对象，超过上限 3 个，仅优先通知其中最严重的"


async def test_publishing_works_while_the_database_is_down(
    city: City, company: Company, admin: Person
) -> None:
    group = await admin.channel()
    city.warehouse.down = Why.TIMEOUT
    body = {"definition": rule(levels=[level(7000, group)])}
    refused = await admin("POST", "/rules/preview", body, status=503)
    assert refused["message"] == "数据暂时无法读取，请稍后重试"
    await admin("POST", "/rules", {**body, "publish": True})
    assert await admin.firing() == []
    city.warehouse.down = None
    city.clock.forward(minutes=2)
    await city.evaluate()
    assert len(await admin.firing()) == 1


async def test_nobody_left_to_tell(city: City, company: Company, admin: Person) -> None:
    group = await admin.channel()
    uuid = await admin.publish(levels=[level(7000, group)])
    (row,) = (await admin("GET", "/channels"))["data"]
    assert (row["rules"], row["name"], row["bot"]["status"]) == (1, "财务群", "ready")
    company.bots[row["bot"]["uuid"]]["status"] = "disabled"
    (listed,) = (await admin("GET", "/rules"))["data"]
    assert (listed["channels"], listed["unreachable"]) == (["财务群"], True)
    await admin("DELETE", f"/channels/{group}")
    (listed,) = (await admin("GET", "/rules"))["data"]
    assert (listed["channels"], listed["unreachable"]) == ([], True)
    assert await city.nine() == []
    assert city.world.sender.sent == []

    other = await admin.channel("新的群")
    body = {"definition": rule(levels=[level(7000, other)]), "revision": 1, "publish": True}
    await admin("PUT", f"/rules/{uuid}", body)
    await city.notify()
    (told,) = city.around.told(company)
    assert told["title"] == "【业务告警·警告】本月模型费用超限"


async def test_metric_taken_away(city: City, company: Company, admin: Person) -> None:
    from business_kit import CATALOG, PROVIDER

    await admin.publish(levels=[level(7000, await admin.channel())])
    (table,) = CATALOG["tables"]
    fewer = {**CATALOG, "tables": [{**table, "metrics": table["metrics"][1:]}]}
    await city.provide("PUT", f"/alert-catalogs/{PROVIDER}", fewer)
    await city.morning("2026-12-23")
    assert len(await admin.firing()) == 1
    (row,) = (await admin("GET", "/rules"))["data"]
    assert (row["problem"], row["summary"]) == ("该指标已不可用，请重新选择", [])
    broken = {**CATALOG, "categories": []}
    await city.provide("PUT", f"/alert-catalogs/{PROVIDER}", broken, status=422)
