from __future__ import annotations

from typing import Any

from kit import BY_DEPT, DISK, NODE_1, City, Person

NEW: dict[str, Any] = {
    "name": "部门费用超限",
    "query": BY_DEPT,
    "columns": [{"name": "cost", "title": "今日费用"}],
    "conditions": [{"when": "cost > 50", "channels": ["费用群"]}],
    "window": "anytime",
}


async def test_from_a_sentence_to_a_running_rule(city: City) -> None:
    lin = city.lin()
    await lin.channel("费用群")
    found = await lin("GET", "/outlines/search", q="费用")
    assert (found["rules"], [c["name"] for c in found["channels"]]) == ([], ["费用群"])
    views = await lin("GET", "/outlines/views")
    assert {v["title"] for v in views["views"]} == {"模型用量日汇总", "模型调用明细"}
    (one,) = (await lin("GET", "/outlines/views", view="模型用量日汇总"))["views"]
    assert {"name": "cost", "type": "number", "title": "费用", "unit": "元"} in one["columns"]

    trial = {"query": BY_DEPT, "conditions": [{"when": "cost > 50"}]}
    tried = await lin("POST", "/outlines/trial", trial)
    assert (tried["tried"], tried["count"]) == (True, 2)
    assert tried["would_ring"]["objects"] == [
        {"object": "研发部", "level": "warning", "value": "90 元"}
    ]
    assert "problems" not in tried
    made = await lin("POST", "/outlines/rules", NEW)
    assert (made["saved"], made["already"], made["state"]) == (True, False, "draft")
    assert (made["problems"], made["conditions"][0]["text"]) == ([], "今日费用 > 50 元")
    assert made["link"].endswith(f"/rules/{(await _only(lin))['rule_uuid']}")
    again = await lin("POST", "/outlines/rules", NEW)
    assert (again["saved"], again["already"]) == (True, True)
    other = {**NEW, "conditions": [{"when": "cost > 1", "channels": ["费用群"]}]}
    taken = await lin("POST", "/outlines/rules", other)
    assert (taken["saved"], taken["reason"]) == (False, "name_taken")
    assert await lin.firing() == []

    edit = {
        "rule": "部门费用超限",
        "rev": made["rev"],
        "conditions": [{"when": "cost > 80", "level": "critical"}],
    }
    changed = await lin("PATCH", "/outlines/rule", edit)
    assert changed["saved"] is True
    assert changed["conditions"][0]["channels"] == ["费用群"]
    stale = await lin("PATCH", "/outlines/rule", edit)
    assert (stale["saved"], stale["reason"]) == (False, "draft_changed")

    release = {"rule": made["link"], "rev": made["rev"]}
    old = await lin("POST", "/outlines/rule/publish", release)
    assert (old["published"], old["reason"]) == (False, "draft_changed")
    out = await lin("POST", "/outlines/rule/publish", {**release, "rev": changed["rev"]})
    assert (out["published"], out["ringing_count"]) == (True, 1)
    off = await lin("POST", "/outlines/rule/switch", {"rule": "部门费用超限", "enabled": False})
    assert (off["switched"], off["state"]) == (True, "off")
    read = await lin("GET", "/outlines/rule", rule="部门费用超限")
    assert (read["state"], read["rang_in_30_days"]) == ("off", 1)


async def _only(who: Person) -> dict[str, Any]:
    (row,) = (await who("GET", "/rules"))["data"]
    return dict(row)


async def test_what_is_said_when_something_is_missing(city: City) -> None:
    lin = city.lin()
    alone = await lin("POST", "/outlines/rules", NEW, status=422)
    assert alone["message"] == "本企业还没有通知渠道，请先在通知渠道页新建"
    await lin.channel("费用群")
    wrong = {**NEW, "conditions": [{"when": "cost > 50", "channels": ["财务群"]}]}
    said = (await lin("POST", "/outlines/rules", wrong, status=422))["message"]
    assert said == "没有通知渠道「财务群」，现有：费用群"
    wrong = {**NEW, "columns": [{"name": "price", "title": "单价"}]}
    said = (await lin("POST", "/outlines/rules", wrong, status=422))["message"]
    assert said == "查询结果中没有列「price」，现有：dept_name、cost"
    await lin("POST", "/outlines/rules", {**NEW, "query": "SELECT 1"}, status=400)
    await lin("GET", "/outlines/rule", rule="没有的", status=404)
    draft = {**NEW, "conditions": [{"when": "cost > 50", "channels": []}]}
    made = await lin("POST", "/outlines/rules", draft)
    assert [p["message"] for p in made["problems"]] == ["请为每个条件选择通知对象"]
    held = {"rule": made["name"], "rev": made["rev"]}
    out = await lin("POST", "/outlines/rule/publish", held)
    assert (out["published"], out["reason"]) == (False, "has_problems")
    never = await lin("POST", "/outlines/rule/switch", {"rule": made["name"], "enabled": True})
    assert (never["switched"], never["reason"]) == (False, "never_published")


async def test_only_people_with_the_role(city: City) -> None:
    lin = city.lin()
    lin.extra = {"X-Auth-Uid": "digital-employee"}
    refused = await lin("GET", "/outlines/search", status=403)
    assert refused["code"] == "PEOPLE_ONLY"
    assert (await lin("GET", "/rules"))["total"] == 0
    lin.extra = {}
    await lin("POST", "/outlines/trial", {"source": "promql", "query": "up"}, status=403)

    chen = city.chen()
    await chen.channel("值班群")
    city.prometheus.answers[DISK] = [(NODE_1, 81)]
    made = await chen(
        "POST",
        "/outlines/rules",
        {
            "name": "磁盘",
            "source": "promql",
            "query": DISK,
            "columns": [{"name": "value", "title": "使用率", "unit": "%"}],
            "conditions": [{"when": "value >= 80", "channels": ["值班群"], "hold_minutes": 5}],
        },
    )
    assert made["conditions"][0]["text"] == "使用率 ≥ 80%，持续 5 分钟"
    assert (made["window"], made["trial"]["would_ring"]["count"]) == ("anytime", 1)
    found = await chen("GET", "/outlines/search")
    assert (found["can_use_metrics"], found["rules"][0]["source"]) == (True, "promql")
