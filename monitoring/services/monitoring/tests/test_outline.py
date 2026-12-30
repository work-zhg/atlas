from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest
from atlas_monitoring.business.warehouse import Why
from business_kit import ALL, City, Company, Person, level, two_months

MONTHLY = {"name": "本月模型费用超限", "metric": "模型费用"}
WARN = {"level": "warning", "value": 8000, "channels": ["财务群"]}


@pytest.fixture
async def company(city: City) -> Company:
    found = await city.company("企业甲")
    two_months(city.warehouse, found.database)
    return found


@pytest.fixture
async def admin(city: City, company: Company) -> Person:
    who = city.person(company, "赵六", *ALL)
    await who.channel("财务群")
    return who


async def test_one_sentence_becomes_a_rule(city: City, admin: Person) -> None:
    found = await admin("GET", "/outlines/search")
    assert found["categories"][0] == {"name": "费用", "can_edit": True}
    assert [c["name"] for c in found["channels"]] == ["财务群"]
    assert found["channels_link"].endswith("/monitoring-ui/channels")

    metrics = await admin("GET", "/outlines/metrics")
    cost = next(m for m in metrics["metrics"] if m["name"] == "模型费用")
    assert (cost["unit"], cost["can_edit"], "部门" in cost["splits"]) == ("元", True, True)
    assert metrics["data_until"] == "2026-12-22"

    tries = [{"value": v} for v in (5000, 8000, 10000)]
    tried = await admin("POST", "/outlines/trial", {"metric": "模型费用", "tries": tries})
    assert tried["figures"] == {
        "history": {"last_month": "7,881.86 元"},
        "now": "7,853.07 元",
    }
    assert [(b["condition"], b["now"], b["last_month_on"]) for b in tried["bars"]] == [
        ("大于 5,000 元", 1, "2026-11-19"),
        ("大于 8,000 元", 0, None),
        ("大于 10,000 元", 0, None),
    ]
    assert "would_ring" not in tried and city.around.notices == {}

    made = await admin("POST", "/outlines/rules", {**MONTHLY, "levels": [WARN]})
    assert (made["saved"], made["already"], made["state"], made["rev"]) == (True, False, "draft", 1)
    assert made["levels"][0]["channels"] == ["财务群"] and made["problems"] == []
    assert made["trial"]["would_ring"]["count"] == 0
    assert "大于 8,000 元" in made["trial"]["notice"]["body"]
    assert made["link"].split("/")[-2] == "rules"

    out = await admin("POST", "/outlines/rule/publish", {"rule": made["name"], "rev": 1})
    assert (out["published"], out["state"], out["version_no"]) == (True, "on", 1)
    again = await admin("POST", "/outlines/rule/publish", {"rule": made["link"], "rev": out["rev"]})
    assert (again["published"], again["already"], again["version_no"]) == (True, True, 1)


async def test_trying_again_does_not_make_two(admin: Person) -> None:
    body = {**MONTHLY, "levels": [WARN]}
    first = await admin("POST", "/outlines/rules", body)
    second = await admin("POST", "/outlines/rules", body)
    assert (second["saved"], second["already"], second["link"]) == (True, True, first["link"])

    other = {**body, "levels": [{**WARN, "value": 9000}]}
    taken = await admin("POST", "/outlines/rules", other)
    assert (taken["saved"], taken["reason"]) == (False, "name_taken")
    assert taken["levels"][0]["value"] == 8000
    assert (await admin("GET", "/rules"))["total"] == 1


async def test_only_what_was_said_changes(city: City, company: Company, admin: Person) -> None:
    await admin.channel("总经理群")
    await admin("POST", "/outlines/rules", {**MONTHLY, "levels": [WARN], "remind": "never"})
    name = MONTHLY["name"]

    async def edit(rev: int, **changes: Any) -> Any:
        return await admin("PATCH", "/outlines/rule", {"rule": name, "rev": rev, **changes})

    higher = await edit(1, levels=[{"level": "warning", "value": 8500}])
    assert (higher["saved"], higher["rev"]) == (True, 2)
    assert higher["changed"] == "警告条件调整为大于 8,500 元"
    assert (higher["levels"][0]["channels"], higher["remind"]) == (["财务群"], "never")

    more = await edit(2, levels=[{"level": "warning", "add_channels": ["总经理群"]}])
    assert more["levels"][0]["channels"] == ["财务群", "总经理群"]
    fewer = await edit(3, levels=[{"level": "warning", "remove_channels": ["财务群"]}])
    assert fewer["levels"][0]["channels"] == ["总经理群"]
    assert fewer["levels"][0]["value"] == 8500

    both = await edit(4, levels=[{"level": "critical", "value": 10000}])
    assert both["problems"] == [
        {"field": "levels.1.channels", "message": "请为每个条件选择通知对象"}
    ]
    refused = await admin("POST", "/outlines/rule/publish", {"rule": name, "rev": 5})
    assert (refused["published"], refused["reason"]) == (False, "has_problems")
    one = await edit(5, remove_levels=["critical"])
    assert (len(one["levels"]), one["changed"]) == (1, "删除严重条件")

    same = await edit(6, levels=[{"level": "warning", "value": 8500}])
    assert (same["saved"], same["rev"], same["changed"]) == (True, 6, "无变更")

    for wrong, said in (
        ({"remove_levels": ["warning"]}, "至少保留一个触发条件"),
        ({"levels": [{"level": "critical"}]}, "须填写数值"),
        ({"levels": [{"level": "warning", "add_channels": ["研发群"]}]}, "现有：财务群"),
        ({"metric": "日活"}, "模型费用"),
        ({"group": "地区"}, "部门"),
        ({"only": ["研发部"]}, "within"),
        ({"within": "部门"}, "请选择部门"),
    ):
        body = {"rule": name, "rev": 6, **wrong}
        failed = await admin("PATCH", "/outlines/rule", body, status=422)
        assert said in failed["message"], failed
    assert (await admin("GET", "/outlines/rule", rule=name))["rev"] == 6


async def test_names_of_things_are_matched_and_never_guessed(
    city: City, company: Company, admin: Person
) -> None:
    day = date(2026, 12, 20)
    for uid, name in (("u-7", "林晓"), ("u-8", "林晓"), ("u-9", "林舟")):
        city.warehouse.use(company.database, day, user_uuid=uid, user_name=name, cost=5)

    async def tried(status: int = 200, **about: Any) -> Any:
        body = {"metric": "模型费用", "tries": [{"value": 1}], **about}
        return await admin("POST", "/outlines/trial", body, status=status)

    one = await tried(within="部门", only=["研发部"])
    assert one["figures"]["now"] == "7,868.07 元"
    english = await tried(metric="model cost", group="人员", within="部门", only=["研发部"])
    assert english["figures"]["objects"] == 4
    assert english["figures"]["history"]["of"] == "沈安"
    assert english["bars"][0] == {
        "condition": "大于 1 元",
        "now": 4,
        "last_month": 1,
        "this_month_on": "2026-12-01",
        "last_month_on": "2026-11-01",
    }
    same = await tried(422, within="人员", only=["林晓"])
    assert (same["code"], "2 个人员" in same["message"]) == ("OUTLINE_UNCLEAR", True)
    near = await tried(422, within="人员", only=["林"])
    assert near["code"] == "OUTLINE_UNKNOWN"
    assert "林晓" in near["message"] and "林舟" in near["message"]
    nobody = await tried(422, within="人员", only=["王芳"])
    assert nobody["message"] == "最近两个月的数据里没有人员「王芳」"
    listed = await admin("GET", "/outlines/metrics", metric="模型费用", by="人员", q="舟")
    assert listed["objects"] == ["林舟"]


async def test_yesterday_is_compared_with_the_last_thirty_days(admin: Person) -> None:
    tries = [{"value": 500}, {"op": "below", "value": 100}]
    body = {"metric": "模型费用", "span": "day", "tries": tries}
    tried = await admin("POST", "/outlines/trial", body)
    history = tried["figures"]["history"]
    assert (history["highest"], history["highest_on"]) == ("516.38 元", "2026-12-17")
    assert history["usual"] == "365.30 元"
    assert [b["days_in_30"] for b in tried["bars"]] == [3, 1]


async def test_the_page_and_the_chat_do_not_overwrite_each_other(admin: Person) -> None:
    made = await admin("POST", "/outlines/rules", {**MONTHLY, "levels": [WARN]})
    uuid = made["link"].rsplit("/", 1)[-1]
    page = await admin("GET", f"/rules/{uuid}")
    page["definition"]["levels"][0]["value"] = 9000
    await admin("PUT", f"/rules/{uuid}", {"definition": page["definition"], "revision": 1})

    late = {"rule": made["name"], "rev": 1, "window": "anytime"}
    lost = await admin("PATCH", "/outlines/rule", late)
    assert (lost["saved"], lost["reason"], lost["rev"]) == (False, "draft_changed", 2)
    assert (lost["levels"][0]["value"], lost["window"]) == (9000, "daytime")
    stale = await admin("POST", "/outlines/rule/publish", {"rule": made["name"], "rev": 1})
    assert (stale["published"], stale["reason"], stale["state"]) == (
        False,
        "draft_changed",
        "draft",
    )
    assert (await admin("PATCH", "/outlines/rule", {**late, "rev": 2}))["saved"]
    both = [admin("PATCH", "/outlines/rule", {**late, "rev": 3, "span": s}) for s in ("day", "day")]
    assert sorted(r["saved"] for r in await asyncio.gather(*both)) == [False, True]


async def test_publishing_says_who_hears_about_it_and_when(city: City, admin: Person) -> None:
    low = {**MONTHLY, "levels": [{**WARN, "value": 5000}]}
    made = await admin("POST", "/outlines/rules", low)
    ring = made["trial"]["would_ring"]
    assert (ring["count"], ring["channels"]) == (1, ["财务群"])
    assert ring["tell_at"] == "2026-12-24 09:00"
    assert city.around.notices == {} and made["ringing"] == []

    out = await admin("POST", "/outlines/rule/publish", {"rule": made["name"], "rev": 1})
    [ringing] = out["ringing"]
    assert (ringing["level"], ringing["value"], out["ringing_count"]) == (
        "warning",
        "7,853.07 元",
        1,
    )
    assert (out["trial"]["would_ring"]["count"], out["rang_in_30_days"]) == (0, 1)
    assert len(await city.nine()) == 1

    higher = {"rule": made["name"], "rev": out["rev"], "levels": [{"level": "warning", "value": 9}]}
    changed = await admin("PATCH", "/outlines/rule", higher)
    assert changed["unpublished"] == "警告条件调整为大于 9 元"
    assert (changed["state"], changed["ringing_count"]) == ("on", 1)
    found = (await admin("GET", "/outlines/search", q="费用 财务"))["rules"]
    assert [(r["conditions"], r["unpublished_changes"]) for r in found] == [
        (["大于 5,000 元"], True)
    ]
    assert (await admin("GET", "/outlines/search", q="费用 研发"))["rules"] == []


async def test_stop_and_start(city: City, admin: Person) -> None:
    made = await admin("POST", "/outlines/rules", {**MONTHLY, "levels": [{**WARN, "value": 5000}]})
    ref = {"rule": made["name"]}
    early = await admin("POST", "/outlines/rule/switch", {**ref, "enabled": True})
    assert (early["switched"], early["reason"]) == (False, "never_published")
    await admin("POST", "/outlines/rule/publish", {**ref, "rev": 1})
    off = await admin("POST", "/outlines/rule/switch", {**ref, "enabled": False})
    assert (off["switched"], off["state"], off["ringing_count"]) == (True, "off", 0)
    still = await admin("POST", "/outlines/rule/publish", {**ref, "rev": off["rev"]})
    assert (still["published"], still["reason"]) == (False, "switched_off")
    on = await admin("POST", "/outlines/rule/switch", {**ref, "enabled": True})
    assert (on["switched"], on["state"], on["ringing_count"]) == (True, "on", 1)

    channel = (await admin("GET", "/channels"))["data"][0]["channel_uuid"]
    await admin("POST", "/outlines/rule/switch", {**ref, "enabled": False})
    await admin("DELETE", f"/channels/{channel}")
    lost = await admin("POST", "/outlines/rule/switch", {**ref, "enabled": True})
    assert (lost["switched"], lost["reason"], lost["state"]) == (False, "has_problems", "off")


async def test_no_numbers_is_not_the_same_as_no_problem(city: City, admin: Person) -> None:
    city.warehouse.down = Why.UNREACHABLE
    tried = await admin("POST", "/outlines/trial", {"metric": "模型费用", "tries": [{"value": 1}]})
    assert tried["tried"] is False and tried["why_not"] and "bars" not in tried
    made = await admin("POST", "/outlines/rules", {**MONTHLY, "levels": [WARN]})
    assert (made["saved"], made["trial"]["tried"]) == (True, False)
    out = await admin("POST", "/outlines/rule/publish", {"rule": made["name"], "rev": 1})
    assert (out["published"], out["reason"], out["state"]) == (False, "cannot_try", "draft")


async def test_the_agent_can_do_no_more_than_the_person(
    city: City, company: Company, admin: Person
) -> None:
    body = {**MONTHLY, "levels": [WARN]}
    await admin("POST", "/outlines/rules", body)
    viewer = city.person(company, "李四", "cost_alert:view")
    assert (await viewer("GET", "/outlines/rule", rule=MONTHLY["name"]))["can_edit"] is False
    found = await viewer("GET", "/outlines/search")
    assert found["categories"] == [{"name": "费用", "can_edit": False}]
    assert found["can_manage_channels"] is False
    write = {"rule": MONTHLY["name"], "rev": 1}
    for method, path, given in (
        ("POST", "/outlines/rules", {**body, "name": "另一条"}),
        ("PATCH", "/outlines/rule", {**write, "span": "day"}),
        ("POST", "/outlines/rule/publish", write),
        ("POST", "/outlines/rule/switch", {"rule": MONTHLY["name"], "enabled": True}),
    ):
        refused = await viewer(method, path, given, status=403)
        assert refused["code"] == "ALERT_READ_ONLY"

    calls = city.person(company, "钱七", "calls_alert:manage")
    assert (await calls("GET", "/outlines/search"))["rules"] == []
    hidden = await calls("GET", "/outlines/rule", rule=MONTHLY["name"], status=404)
    assert hidden["code"] == "RULE_NOT_FOUND"
    guess = {"metric": "模型费用", "tries": [{"value": 1}]}
    unknown = await calls("POST", "/outlines/trial", guess, status=422)
    assert "模型费用」，可选" in unknown["message"] and unknown["code"] == "OUTLINE_UNKNOWN"
    taken = {"name": MONTHLY["name"], "metric": "调用次数", "levels": [WARN]}
    assert (await calls("POST", "/outlines/rules", taken, status=409))["code"] == "NAME_TAKEN"

    stranger = city.person(await city.company("企业乙"), "孙八", *ALL)
    assert (await stranger("GET", "/outlines/search"))["rules"] == []
    link = (await admin("GET", "/outlines/rule", rule=MONTHLY["name"]))["link"]
    for ref in (MONTHLY["name"], link):
        await stranger("GET", "/outlines/rule", rule=ref, status=404)


async def test_digital_employees_are_turned_away(city: City, admin: Person) -> None:
    async def ask(acting: str) -> Any:
        headers = {"X-Tenant-Id": str(admin.company.uuid), "X-Uid": admin.uid, "X-Auth-Uid": acting}
        return await city.http.get("/v1/outlines/search", headers=headers)

    assert (await ask(admin.uid)).status_code == 200
    refused = await ask("01a2c60b-350c-7831-b687-0563fa5fdaa3")
    assert (refused.status_code, refused.json()["code"]) == (403, "PEOPLE_ONLY")


async def test_only_me_and_broken_bots(city: City, company: Company, admin: Person) -> None:
    await admin.channel("发给我", admin.uid)
    channels = (await admin("GET", "/outlines/search"))["channels"]
    assert [(c["name"], c["only_me"]) for c in channels] == [("财务群", False), ("发给我", True)]
    await admin("POST", "/outlines/rules", {**MONTHLY, "levels": [WARN]})
    for bot in company.bots.values():
        bot["status"] = "disabled"
    read = await admin("GET", "/outlines/rule", rule=MONTHLY["name"])
    assert read["levels"][0]["unreachable"] == ["财务群"]


async def test_rules_made_on_the_page_can_be_read(admin: Person) -> None:
    channel = await admin.channel("页面建的群")
    await admin.publish(group="dept", levels=[level(2000, channel)], name="部门费用")
    read = await admin("GET", "/outlines/rule", rule="部门费用")
    assert (read["group"], read["metric"], read["trial"]["figures"]["objects"]) == (
        "部门",
        "模型费用",
        1,
    )
    page = await admin("GET", "/rules")
    kept = await admin(
        "PATCH",
        "/outlines/rule",
        {"rule": "部门费用", "rev": read["rev"], "within": "部门", "only": ["研发部"]},
    )
    assert (kept["group"], kept["only"]) == ("部门", ["研发部"])
    clear = {"rule": "部门费用", "rev": kept["rev"], "clear": ["group", "only"]}
    whole = await admin("PATCH", "/outlines/rule", clear)
    assert "group" not in whole and "only" not in whole and page["total"] == 1
