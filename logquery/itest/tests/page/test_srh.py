from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, button, pick, toast
from atlas_itest.cluster import Cluster
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import ATLAS, LOGS, Logs, drawer, lines, query, shown, span
from playwright.sync_api import Page, expect

Watch = Callable[..., PageProblems]
Open = Callable[[], Page]
LIMIT = 500
DOWN_S = 240
DONE = {"succeeded", "failed", "cancelled"}


def ago(minutes: float) -> str:
    at = datetime.now(UTC) - timedelta(minutes=minutes)
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def say(talk: Page, api: Api) -> tuple[str, str]:
    box = talk.get_by_label("消息输入框")
    expect(box).to_be_visible(timeout=30_000)
    box.fill("只回答两个字：收到")
    with talk.expect_response(
        lambda r: r.request.method == "POST" and re.search(r"/runs$", r.url) is not None,
        timeout=30_000,
    ) as sent:
        talk.keyboard.press("Enter")
    run = sent.value.json()["run_id"]
    until(lambda: api.get(f"{ATLAS}/runs/{run}")["status"] in DONE, 180, 3)
    return sent.value.headers["x-request-id"], api.get(f"{ATLAS}/runs/{run}")["status"]


@pytest.mark.case("SRH-P01")
def test_srh_p01(
    logs: Logs, open_logs: Open, companies, page_as, api_as, watch: Watch, new_context
) -> None:
    company, who = companies["agent"], "甲管理员"
    request_id, status = say(page_as(company, who, "/atlas-ui"), api_as(company, who))
    print("对话：", status)
    found = logs.arrived(request_id, "gateway", "agent")
    services = {f["service"] for f in found}
    behind = [f for f in found if f["fields"].get("caused_by") == request_id]
    print("经过的服务：", sorted({f["service"] for f in found}), "一共", len(found), "条")

    page = open_logs()
    watch(page)
    page.get_by_placeholder("请求 ID 或关键词").fill(request_id)
    assert span(page) == "最近 7 天"
    button(page, "查询").click()
    page.wait_for_timeout(700)
    quiet(page)
    count = shown(page)
    times = [t.split("\t")[0].strip() for t in lines(page).all_inner_texts()]
    assert times == sorted(times)
    logs.shot(page, "一次对话经过的服务")
    kept = logs.records()[0]
    assert (kept["request_id"], kept["rows"]) == (request_id, count)
    assert logs.search(last_min=60 * 24 * 7, request_id=request_id)["truncated"] is False
    lines(page).first.click()
    detail = drawer(page)
    for label in ("时间", "级别", "服务", "内容", "请求 ID"):
        expect(detail.get_by_text(label, exact=True).first).to_be_visible()
    detail_text = detail.inner_text()
    assert request_id in detail_text
    logs.shot(page, "一条日志的详情")
    if page.evaluate("() => location.protocol") == "https:":
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    button(detail, "复制").click()
    toast(page, "已复制")
    detail.locator(".ant-drawer-close").click()

    page.goto(logs.url(service="usercenter", last="15"))
    quiet(page)
    for at in range(min(lines(page).count(), 10)):
        lines(page).nth(at).click()
        same = button(drawer(page), "查看同一请求")
        if same.count():
            break
        drawer(page).locator(".ant-drawer-close").click()
        page.wait_for_timeout(500)
    same.click()
    page.wait_for_timeout(700)
    quiet(page)
    wanted = page.get_by_placeholder("请求 ID 或关键词").input_value()
    assert re.fullmatch(r"[0-9a-f-]{32,36}", wanted)
    only = logs.search(last_min=60 * 24 * 7, request_id=wanted)["data"]
    ids = {(o["fields"].get("request_id"), o["fields"].get("caused_by")) for o in only}
    assert all(wanted in pair for pair in ids)
    assert shown(page) == len(only)
    assert behind, "它引起的后台任务没有日志"
    assert "modelgateway" in services, f"查不到模型平台的日志，只有 {sorted(services)}"


@pytest.mark.case("SRH-P02")
def test_srh_p02(logs: Logs, open_logs: Open, console, watch: Watch) -> None:
    end = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
    start = end - timedelta(minutes=59)
    window = {"start": start.isoformat(), "end": end.isoformat()}
    found = {}
    for service, app in {"coderepo": "atlas-coderepo", "agent": "atlas-server"}.items():
        got = logs.api.get(f"{LOGS}/search", service=service, level="warning", **window)
        raw = logs.raw(app, "WARNING", start, end)
        found[service] = (len(got["data"]), raw)
    print("过去一小时的警告（查到的，原始日志里的）：", found)

    page = open_logs()
    watch(page)
    whole = {s: n for s, (n, _) in found.items() if 0 < n < LIMIT}
    assert whole, "过去一小时没有任何警告，或者都太多了"
    service = max(whole, key=lambda s: whole[s])
    pick(page, "服务", service, service)
    pick(page, "级别", "警告")
    pick(page, "时间范围", "最近 1 小时")
    query(page)
    texts = lines(page).all_inner_texts()
    assert texts
    assert all(re.search(rf"警告\s+{service}\s", t) for t in texts)
    times = [t.split("\t")[0].strip() for t in texts]
    assert times == sorted(times, reverse=True)
    count = shown(page)
    logs.shot(page, "一个服务的警告")
    kept = logs.records()[0]
    assert (kept["service"], kept["level"], kept["rows"]) == (service, "warning", count)
    listed = logs.search(service=service, level="warning")["data"]
    words = [w for line in listed for w in re.findall(r"[A-Za-z]{5,}", line["message"])]
    if words:
        word = words[0]
        hits = sum(word in line["message"] for line in listed)
        query(page, word)
        assert 0 < shown(page) <= max(hits, 1) + 5
        query(page, word.swapcase())
        print("大小写反过来查到", shown(page), "条")
        assert shown(page) == sum(word.swapcase() in line["message"] for line in listed)
        query(page)
    bars = page.locator("[class*='bars'] button")
    counts = [int(re.findall(r"(\d+) 条", b.get_attribute("aria-label"))[0]) for b in bars.all()]
    bars.nth(counts.index(max(counts))).click()
    page.wait_for_timeout(700)
    quiet(page)
    assert "from=" in page.url
    assert span(page) == "自定义时间"
    picked = parse_qs(urlparse(page.url).query)
    inside = logs.api.get(
        f"{LOGS}/search",
        service=service,
        level="warning",
        start=picked["from"][0],
        end=picked["to"][0],
    )["data"]
    assert shown(page) == len(inside)
    logs.shot(page, "点了最高的一根")
    other = console("/logquery-ops-ui/search")
    other.goto(page.url)
    quiet(other)
    assert lines(other).all_inner_texts() == lines(page).all_inner_texts()
    day = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(days=1)
    page.goto(logs.url(**{"from": day.isoformat(), "to": (day + timedelta(hours=1)).isoformat()}))
    quiet(page)
    local = (day + timedelta(hours=8)).strftime("%m-%d %H:")
    assert lines(page).count()
    assert all(t.startswith(local) for t in lines(page).all_inner_texts())
    print("查到的条数和原始日志：", found)
    assert all(a == min(b, LIMIT) for a, b in found.values()), found


@pytest.mark.case("SRH-P03")
def test_srh_p03(logs: Logs, open_logs: Open, watch: Watch) -> None:
    page = open_logs()
    watch(page, r"/logs/(search|volume).* 返回 422")
    pick(page, "时间范围", "最近 24 小时")
    query(page)
    expect(page.get_by_text("结果过多，仅显示最近的 500 条，请缩小查询范围")).to_be_visible()
    logs.shot(page, "结果太多")
    now = datetime.now(UTC)
    long = {"start": (now - timedelta(days=10)).isoformat(), "end": now.isoformat()}
    page.goto(logs.url(**{"from": long["start"], "to": long["end"]}))
    quiet(page)
    expect(page.get_by_text(re.compile("不能超过 168 小时")).first).to_be_visible()
    logs.shot(page, "时间太长")
    query_string = "&".join(f"{k}={v.replace('+', '%2B')}" for k, v in long.items())
    refused = logs.api.refusal("GET", f"{LOGS}/search?{query_string}")
    assert refused == (422, "TIME_RANGE")
    old = now - timedelta(days=30)
    page.goto(logs.url(**{"from": old.isoformat(), "to": (old + timedelta(hours=1)).isoformat()}))
    quiet(page)
    expect(page.get_by_text("该时间范围内没有日志")).to_be_visible()
    logs.shot(page, "没有日志")


@pytest.mark.case("SRH-P04")
def test_srh_p04(logs: Logs, open_logs: Open, watch: Watch) -> None:
    page = open_logs()
    watch(page)
    pick(page, "服务", "agent", "agent")
    pick(page, "时间范围", "最近 6 小时")
    query(page)
    whole = shown(page)
    assert whole
    seen = {}
    for text in ('"', "\\", "*", '" or service:="kms', "| delete", "*:* | delete"):
        query(page, text)
        assert not page.locator("main .ant-alert-error").count(), text
        got = logs.search(last_min=360, service="agent", text=text)["data"]
        seen[text] = len(got)
        assert all(text in line["message"] or text in str(line["fields"]) for line in got), text
        assert {line["service"] for line in got} <= {"agent"}
    print("特殊符号各查到几条：", seen)
    query(page)
    assert shown(page) >= whole
    logs.shot(page, "查过特殊符号以后日志还在")


@pytest.mark.case("SRH-P05")
def test_srh_p05(
    logs: Logs, cluster: Cluster, on_duty: Open, companies, page_as, api_as, watch: Watch
) -> None:
    company, who = companies["agent"], "甲成员一"
    page = on_duty()
    watch(page, r"/logs/.* 返回 503")
    member = api_as(company, who)
    broken = page.locator("main").get_by_text(re.compile("日志库暂时不可用")).first
    with cluster.stopped("atlas-victorialogs", "atlas-observability"):
        button(page, "查询").click()
        expect(broken).to_be_visible(timeout=60_000)
        print("页面上写着：", broken.inner_text().replace("\n", " "))
        expect(button(page, "重试").first).to_be_visible()
        logs.shot(page, "日志库停着")
        found = logs.api.refusal("GET", f"{LOGS}/search?start={ago(5)}&end={ago(0)}")
        assert found == (503, "LOGS_UNREACHABLE")
        kept = logs.records()[:2]
        assert [k["rows"] for k in kept] == [None, None]
        request_id, status = say(page_as(company, who, "/atlas-ui"), member)
        assert status == "succeeded"
        time.sleep(DOWN_S)
    began = time.monotonic()
    until(lambda: logs.answers(), 120, 3)
    logs.arrived(request_id, "gateway", "agent", limit_s=300)
    print(f"恢复以后 {time.monotonic() - began:.0f} 秒补上")
    button(page, "重试").first.click()
    expect(lines(page).first).to_be_visible(timeout=20_000)
    left = page.locator("main").get_by_text(re.compile("暂时不可用|加载失败")).count()
    logs.shot(page, "点了重试")
    query(page, request_id)
    assert shown(page) >= 2
    logs.shot(page, "停着那段时间的日志补上了")
    assert not left, "列表出来了，上面还留着一条日志库连接失败"
