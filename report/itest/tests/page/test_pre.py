from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.config import Config
from atlas_itest.walk import quiet
from conftest import API, UI
from playwright.sync_api import Page, expect

BOARD = "主机与容器"
MEASURE = "free -b | awk '/^Mem/{print 100*($2-$7)/$2}'; df --output=pcent / | tail -1"
CLOSE = 5


@pytest.mark.case("PRE-P01")
def test_pre_p01(
    config: Config,
    ops: Api,
    console: Callable[..., Page],
    watch: Callable[..., PageProblems],
    screens: Screens,
) -> None:
    page = console(f"{UI}/dashboards")
    watch(page)
    quiet(page)
    line = page.get_by_text(BOARD, exact=True).first
    line.click()
    page.wait_for_url(re.compile(r"/dashboards/[0-9a-f-]{36}"))
    quiet(page)
    page.wait_for_timeout(3000)
    expect(page.get_by_text("系统预置", exact=True)).to_be_visible()
    expect(page.get_by_text("每 30 秒自动刷新")).to_be_visible()
    screens.take(page, "主机与容器")
    dashboard = page.url.rsplit("/", 1)[1].split("?")[0]
    doc = ops.get(f"{API}/dashboards/{dashboard}")
    cards = page.locator(".rp-card")
    assert cards.count() == len(doc["charts"])
    shown = {}
    for at, chart in enumerate(doc["charts"]):
        card = cards.nth(at)
        card.scroll_into_view_if_needed()
        page.wait_for_timeout(700)
        text = card.inner_text()
        shown[chart["title"]] = shown.get(chart["title"]) or text
        drawn = card.locator("canvas, table, .rp-kpi").count()
        assert drawn or "暂无数据" in text, f"{chart['title']}：{text}"
        assert not re.search(r"失败|出错|NaN|undefined", text), text
    screens.take(page, "往下翻")
    out = subprocess.run(
        [config.server_shell, MEASURE], capture_output=True, text=True, check=True
    ).stdout
    real = [float(n) for n in re.findall(r"[\d.]+", out)]
    pairs = {}
    for title, value in zip(("主机内存使用率", "磁盘使用率"), real, strict=True):
        number = re.search(r"([\d.]+)\s*%", shown[title])
        pairs[title] = (float(number[1]) if number else None, round(value, 1))
    print("看板上的，服务器上的：", pairs)
    assert all(a is not None and abs(a - b) <= CLOSE for a, b in pairs.values()), pairs

    page.evaluate("() => scrollTo(0, 0)")
    asked: list[float] = []
    page.on(
        "request",
        lambda r: asked.append(time.monotonic()) if r.method == "POST" and API in r.url else None,
    )
    page.wait_for_timeout(65_000)
    rounds = [t for at, t in enumerate(asked) if not at or t - asked[at - 1] > 10]
    print("不动它 65 秒，自己刷新了", len(rounds), "轮，一共", len(asked), "次请求")
    assert len(rounds) >= 2
    for name in ("编辑", "删除"):
        assert not button(page, name).count()
        assert not page.get_by_role("link", name=name).count()
    expect(button(page, "复制到我的看板")).to_be_visible()
    keep = ("name", "group", "description", "style", "charts", "filters", "version")
    refused = ops.refusal("PUT", f"{API}/dashboards/{dashboard}", {k: doc[k] for k in keep})
    assert refused == (403, "PRESET_READONLY")
