from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, button, pick
from atlas_itest.walk import OUTSIDE, quiet
from conftest import ATLAS, UI, Logs, drawer, lines, query, shown
from playwright.sync_api import Page, expect

Watch = Callable[..., PageProblems]
Open = Callable[[], Page]
WAIT_LOGS_MS = 45_000
PAGE_ROWS = 20
STAMP = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"


@pytest.mark.case("REC-P01")
def test_rec_p01(logs: Logs, open_logs: Open, watch: Watch, screens) -> None:
    page = open_logs()
    watch(page, r"/logs/(search|volume).* 返回 422")
    mark = f"集成测试{datetime.now():%H%M%S}"
    query(page, mark)
    now = datetime.now(UTC)
    page.goto(
        logs.url(
            **{
                "q": f"{mark}太长",
                "from": (now - timedelta(days=10)).isoformat(),
                "to": now.isoformat(),
            }
        )
    )
    quiet(page)
    page.goto(logs.url(q=f"{mark}最后", service="agent", last="15"))
    quiet(page)
    kept = [r for r in logs.records() if mark in r["text"]]
    print("记下来的：", [(r["text"], r["rows"]) for r in kept])
    button(page, "查询记录").click()
    box = drawer(page)
    rows = box.locator("tbody tr.ant-table-row")
    expect(rows.first).to_be_visible()
    screens.take(page, "查询记录")
    first = rows.all_inner_texts()
    expect(rows.nth(0)).to_contain_text(f"{mark}最后")
    expect(rows.nth(0)).to_contain_text("服务：agent")
    expect(rows.nth(0)).to_contain_text("管理员")
    after = box.locator(".ant-pagination-item-2")
    assert after.count(), "查询记录不到两页"
    after.click()
    page.wait_for_timeout(1200)
    second = rows.all_inner_texts()
    moments = [re.findall(STAMP, text)[-1] for text in [*first, *second]]
    assert len(first) == PAGE_ROWS and second != first
    assert moments == sorted(moments, reverse=True)
    failed = [t for t in first if f"{mark}太长" in t]
    assert failed, "时间选了 10 天没查成的那次没有记录"
    assert "失败" in failed[0]
    assert len(kept) == 3


@pytest.mark.case("SEC-P01")
def test_sec_p01(logs: Logs, companies, api_as, new_context, open_logs: Open, watch: Watch) -> None:
    company, who = companies["agent"], "甲管理员"
    mark = f"{datetime.now():%H%M%S}"
    words = {
        "口令": f"demoPw{mark}Qz",
        "凭据": f"demo_crd_{mark}qz",
        "密钥": f"demo_key_{mark}qz",
        "消息": f"青鸟飞过第{mark}座桥",
    }
    base, login = logs.config.base_url, "/uc/api/v1/auth/login"
    page = new_context().new_page()
    bad = {"tenant": company.code, "account": "admin", "password": words["口令"]}
    refused = page.request.post(f"{base}{login}", data=bad, headers={"Origin": base})
    assert refused.status == 401
    good = bad | {"password": company.people[who].password}
    entered = page.request.post(f"{base}{login}", data=good, headers={"Origin": base})
    assert entered.ok
    api: Api = api_as(company, who)
    agents = api.get(f"{ATLAS}/agents")
    listed = agents["data"] if isinstance(agents, dict) else agents
    helper = next(a["id"] for a in listed if a["name"] == "通用助手")
    thread = api.post(f"{ATLAS}/threads", {"agent_id": helper})["id"]
    text = f"把下面这句话写进 note.txt，写完只回答「好了」：{words['消息']}"
    content = [{"type": "text", "text": text}]
    api.post(f"{ATLAS}/threads/{thread}/runs", {"content": content, "approval_mode": "auto"})
    api.post(
        "/model/api/v1/accounts",
        {
            "name": f"查日志{mark}",
            "provider": "custom_anthropic",
            "endpoints": {"anthropic": "https://example.com"},
            "secret": words["密钥"],
        },
    )
    hidden = {"kind": "env", "name": f"LOG_CHECK_{mark}", "secret": words["凭据"]}
    api.post(f"{ATLAS}/credentials", hidden)
    page.wait_for_timeout(WAIT_LOGS_MS)
    search = open_logs()
    watch(search)
    pick(search, "时间范围", "最近 1 小时")
    found = {}
    for what, word in words.items():
        query(search, word)
        found[what] = shown(search)
        where = logs.search(text=word)["data"]
        if where:
            print(what, "出现在：", {(w["service"], w["fields"].get("logger")) for w in where})
    logs.shot(search, "查不到")
    request_id = entered.headers["x-request-id"]
    trail = logs.arrived(request_id, "gateway", "usercenter")
    secret = re.compile(r"cookie|set-cookie|bearer |eyJ[\w-]{10,}|\"password\"", re.IGNORECASE)
    leaked = [
        line["service"] for line in trail if secret.search(f"{line['message']} {line['fields']}")
    ]
    print("登录那次一共", len(trail), "条日志，各处查到：", found)
    assert (found, leaked) == (dict.fromkeys(words, 0), [])


@pytest.mark.case("SEC-P02")
def test_sec_p02(logs: Logs, companies, page_as, watch: Watch, screens) -> None:
    company, who = companies["jia"], "甲管理员"
    page = page_as(company, who, UI)
    watch(page, r"/opscenter/api/me 返回 403")
    expect(page.get_by_text("未开通监控告警")).to_be_visible(timeout=20_000)
    screens.take(page, "甲管理员打不开")
    kept = logs.db.rows(
        "atlas_logquery",
        "SELECT id FROM lq_query_record WHERE operator_uuid = %(u)s",
        u=company.people[who].id,
    )
    assert kept == []


@pytest.mark.case("UIX-P01")
def test_uix_p01(logs: Logs, open_logs: Open, watch: Watch) -> None:
    page = open_logs()
    watch(page)
    query(page)
    assert lines(page).count()
    lines(page).first.click()
    logs.shot(page, "日志详情")
    drawer(page).locator(".ant-drawer-close").click()
    page.wait_for_timeout(500)
    button(page, "查询记录").click()
    expect(drawer(page).locator("tbody tr.ant-table-row").first).to_be_visible()
    logs.shot(page, "查询记录")
    drawer(page).locator(".ant-drawer-close").click()
    page.wait_for_timeout(500)
    pick(page, "级别", "错误")
    pick(page, "时间范围", "最近 24 小时")
    query(page)
    first_url, first = page.url, lines(page).all_inner_texts()
    assert first
    heights = [line.bounding_box()["height"] for line in lines(page).all()]
    long = heights.index(max(heights))
    lines(page).nth(long).click()
    body = drawer(page).locator("[class*='message'], pre").first
    style = body.evaluate("e => getComputedStyle(e).whiteSpace")
    logs.shot(page, "很长的报错")
    drawer(page).locator(".ant-drawer-close").click()
    page.wait_for_timeout(500)
    pick(page, "级别", "警告")
    query(page)
    assert page.url != first_url
    page.go_back()
    page.wait_for_timeout(1000)
    quiet(page)
    assert page.url == first_url
    assert len(lines(page).all_inner_texts()) == len(first)
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_timeout(500)
    logs.shot(page, "1280 宽")
    squeezed = page.evaluate(OUTSIDE)
    print("最高的一行", max(heights), "，详情的换行方式", style)
    assert squeezed == []
    assert max(heights) < 160
    assert style.startswith("pre")
