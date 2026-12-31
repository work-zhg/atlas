from __future__ import annotations

from kit import BY_DEPT, MONTH, City, rule, when
from view_lake import CLOUD


async def test_life_of_a_rule(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    ran = await lin("POST", "/rules/run", {"engine": "sql", "query": BY_DEPT})
    assert [c["name"] for c in ran["columns"]] == ["dept_name", "cost"]
    assert ran["rows"][0] == {"dept_name": "研发部", "cost": 90.0}
    assert (ran["data_until"], ran["more"]) == ("2026-12-30T14:27:00+08:00", False)
    assert "00000000-0000-0000-0000-0000000000a1" in ran["executed"]

    d = rule(when("cost > 50", group))
    judged = await lin(
        "POST",
        "/rules/judge",
        {
            "engine": "sql",
            "definition": d,
            "columns": ran["columns"],
            "rows": ran["rows"],
            "data_until": ran["data_until"],
        },
    )
    assert (judged["problems"], judged["levels"]) == ([], ["warning", None])
    assert judged["conditions"] == ["今日费用 > 50 元"]
    assert judged["rising"] == {
        "count": 1,
        "data": [{"object": "研发部", "value": "90 元", "level": "warning"}],
        "channels": ["费用群"],
    }
    assert judged["note"]["title"] == "【监控告警·警告】部门费用超限"
    assert judged["note"]["body"].splitlines()[:3] == [
        "· 研发部　90 元",
        "触发条件：今日费用 > 50 元",
        "数据截至 2026-12-30 14:27",
    ]
    assert judged["note"]["channels"] == ["费用群"]
    calm = {
        "engine": "sql",
        "definition": rule(when("cost >", group), when("cost > 500", group)),
        "columns": ran["columns"],
        "rows": ran["rows"],
    }
    sketch = (await lin("POST", "/rules/judge", calm))["note"]
    assert sketch["body"].splitlines()[:2] == [
        "· 研发部　触发时的数值",
        "触发条件：今日费用 > 500 元",
    ]
    assert sketch["channels"] == ["费用群"]

    rule_uuid = await lin.save(d)
    (row,) = (await lin("GET", "/rules"))["data"]
    assert (row["state"], row["firing"], row["dirty"]) == ("on", 1, False)
    assert (row["channels"], row["unreachable"]) == (["费用群"], False)
    assert row["views"] == ["模型用量日汇总"]
    (alert,) = await lin.firing()
    assert (alert["object"], alert["value"], alert["state"]) == ("研发部", "90 元", "firing")
    await city.notify()
    assert [n["title"] for n in lin.told()] == ["【监控告警·警告】部门费用超限"]

    city.spend({"研发部": 20, "财务部": 60})
    city.updated("2026-12-30T14:32")
    await city.tick()
    assert [a["object"] for a in await lin.firing()] == ["财务部"]
    (gone,) = await lin.ended()
    assert (gone["object"], gone["end_reason"], gone["value"]) == ("研发部", "back", "90 元")
    assert len(lin.told()) == 2
    city.clock.forward(minutes=31)
    await city.notify()
    assert lin.told()[-1]["title"] == "【监控告警·已恢复】部门费用超限"

    await lin("POST", f"/rules/{rule_uuid}/disable")
    assert await lin.firing() == []
    await lin("DELETE", f"/rules/{rule_uuid}")
    assert (await lin("GET", "/rules"))["total"] == 0


async def test_month_rule_without_objects(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    await lin.save(
        rule(when("cost >= 1000", group, level="critical"), name="本月费用", query=MONTH)
    )
    (alert,) = await lin.firing()
    assert (alert["object"], alert["value"]) == ("", "3,000 元")
    detail = await lin("GET", f"/alerts/{alert['alert_uuid']}")
    assert [(s["until"], s["days"]) for s in detail["silences"]] == [
        ("2026-12-31", None),
        ("2027-01-02", 3),
        ("2027-01-06", 7),
    ]
    assert CLOUD.hex not in city.lake.sent[-1]


async def test_what_cannot_be_published(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()

    async def refused(**changes: object) -> list[str]:
        body = {**rule(when("cost > 50", group)), **changes}
        found = await lin(
            "POST", "/rules", {"engine": "sql", "definition": body, "publish": True}, status=422
        )
        return [p["message"] for p in found["details"]["problems"]]

    assert await refused(query="") == ["请输入查询语句"]
    assert await refused(conditions=[when("cost >", group)]) == ["条件不完整"]
    assert await refused(conditions=[when("price > 1", group)]) == ["结果中没有列「price」"]
    assert await refused(conditions=[when("dept_name == 1", group)]) == [
        "文本列只能和引号中的文本比较"
    ]
    assert await refused(conditions=[when("cost > 1")]) == ["请为每个条件选择通知对象"]
    assert await refused(query="SELECT dept_name FROM dws_model_usage_day") == [
        "查询结果至少要有一列数值",
        "对象「研发部」出现多行，请检查 GROUP BY",
        "结果中没有列「cost」",
    ]
    assert await refused(query="SELECT dept_name, cost FROM dws_model_usage_day") == [
        "对象「研发部」出现多行，请检查 GROUP BY"
    ]
    assert await refused(query="SELECT cost, call_count FROM dws_model_usage_day") == [
        "返回多行时需要有一列文本，用来区分对象"
    ]
    city.m.settings.biz_max_objects = 1
    assert await refused() == ["查询结果超过上限 1 行，请缩小范围"]
    city.m.settings.biz_max_objects = 200
    bad = {**rule(when("cost > 50", group)), "query": "SELECT * FROM ods.x"}
    body = {"engine": "sql", "definition": bad, "publish": True}
    assert (await lin("POST", "/rules", body, status=400))["code"] == "VIEW_SQL_REFUSED"
    assert (await lin("GET", "/rules"))["total"] == 0


async def test_draft_versions_and_rollback(city: City) -> None:
    lin, zhou = city.lin(), city.lin("周也")
    group = await lin.channel()
    first = rule(when("cost > 50", group))
    rule_uuid = await lin.save(first)
    one = await lin.rule(rule_uuid)
    draft = {**first, "conditions": [when("cost > 95", group, level="critical")]}
    body = {"engine": "sql", "definition": draft, "revision": one["revision"]}
    await zhou("PUT", f"/rules/{rule_uuid}", body)
    stale = await lin("PUT", f"/rules/{rule_uuid}", body, status=409)
    assert (stale["code"], stale["message"]) == ("RULE_CHANGED", "规则已被周也修改，请刷新后重试")
    assert len(await lin.firing()) == 1

    one = await lin.rule(rule_uuid)
    assert (one["dirty"], one["definition"]["conditions"][0]["when"]) == (True, "cost > 95")
    published = {**body, "revision": one["revision"], "publish": True}
    await lin("PUT", f"/rules/{rule_uuid}", published)
    assert await lin.firing() == []
    versions = (await lin("GET", f"/rules/{rule_uuid}/versions"))["data"]
    assert [(v["version"], v["changes"], v["author"]) for v in versions] == [
        (2, "严重条件调整为 今日费用 > 95 元", "林溪"),
        (1, "新建", "林溪"),
    ]
    one = await lin.rule(rule_uuid)
    await lin("POST", f"/rules/{rule_uuid}/rollback", {"version": 1, "revision": one["revision"]})
    assert len(await lin.firing()) == 1
    versions = (await lin("GET", f"/rules/{rule_uuid}/versions"))["data"]
    assert versions[0]["changes"] == "回滚到第 1 版"

    copied = (await lin("POST", f"/rules/{rule_uuid}/copy"))["rule_uuid"]
    twin = await lin.rule(copied)
    assert (twin["name"], twin["state"]) == ("部门费用超限 副本", "draft")
    again = {**first, "conditions": [when("cost > 1", group)]}
    taken = {"engine": "sql", "definition": again, "publish": True}
    assert (await lin("POST", "/rules", taken, status=409))["code"] == "NAME_TAKEN"


async def test_rules_have_a_limit(city: City) -> None:
    city.m.settings.biz_max_rules = 1
    lin = city.lin()
    group = await lin.channel()
    await lin.save(rule(when("cost > 50", group)))
    second = {"engine": "sql", "definition": rule(when("cost > 50", group), name="另一条")}
    refused = await lin("POST", "/rules", second, status=409)
    assert refused["message"] == "规则已达上限 1 条"


async def test_messages_follow_the_language(city: City) -> None:
    smith = city.lin("Smith", locale="en-US")
    group = await smith.channel("Finance", locale="en-US")
    await smith.save(rule(when("cost > 50", group), name="Spend", columns=[]))
    await city.notify()
    (told,) = smith.told()
    assert told["title"] == "[Alert · Warning] Spend"
    assert [line.strip() for line in told["text"].splitlines()][1:3] == [
        "Condition: Cost > 50 CNY",
        "Data through 2026-12-30 14:27",
    ]
    judged = (await smith("GET", "/rules"))["data"][0]["conditions"]
    assert judged == [{"level": "warning", "text": "Cost > 50 CNY"}]
