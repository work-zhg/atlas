from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens
from atlas_itest.kit import until
from conftest import API, DEV, PM, UI, Lab, decide, goto, hand_in
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def bell(page: Page) -> Locator:
    return page.get_by_title("要你处理的事和动态")


def number(page: Page) -> int:
    found = re.search(r"\d+", bell(page).inner_text())
    return int(found.group()) if found else 0


@pytest.mark.case("NTF-P01")
def test_ntf_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "提醒")
    lab.begin(flow)
    lab.worked(flow, "n1")
    lab.api(DEV).post(f"{API}/notifications/read", {})
    waiting = len(lab.api(DEV).get(f"{API}/todos"))
    other = ui(DEV, f"/projects/{made.project}")
    watch(other)
    expect(bell(other)).to_be_visible()
    until(lambda: number(other) == waiting, 15, 1)
    page = ui(PM, f"/flows/{flow}/n/n1")
    watch(page)
    hand_in(page)
    waited = until(lambda: number(other) == waiting + 1, 90, 1)
    print(f"提交以后 {waited:.0f} 秒，对方右上角的数字加了 1")
    bell(other).click()
    popup = other.locator(".ant-popover:not(.ant-popover-hidden)")
    expect(popup).to_contain_text("要你处理")
    line = popup.locator(".row").filter(has_text=lab.named("提醒")).filter(has_text="等你评审")
    expect(line.first).to_be_visible()
    screens.take(other, "要你处理")
    line.first.click()
    other.wait_for_url(re.compile(rf"{UI}/flows/{flow}/n/n1$"))
    decide(other, "退回修改", "补一行「异常场景：二维码过期」，改完只回复「改好了」")
    until(lambda: len(lab.api(DEV).get(f"{API}/todos")) == waiting, 15, 1)
    goto(lab, page, f"/projects/{made.project}")
    bell(page).click()
    popup = page.locator(".ant-popover:not(.ant-popover-hidden)")
    expect(popup).to_contain_text(re.compile(f"{lab.named('提醒')}.*第 2 轮"), timeout=60_000)
    screens.take(page, "甲产品收到动态")
    lines = popup.locator(".grow").count()
    popup.get_by_text("全部已读").click()
    expect(popup.get_by_text("全部已读")).to_have_count(0)
    assert popup.locator(".grow").count() == lines
    assert lab.api(PM).get(f"{API}/notifications")["unread"] == 0
    for who, count in ((DEV, 1), (PM, None)):
        kept = lab.rows(
            "SELECT * FROM tf_notification WHERE process_uuid = %(p)s AND uid = %(u)s",
            p=flow,
            u=lab[who].id,
        )
        print(who, [(k["text"], bool(k["read_at"])) for k in kept])
        if count:
            assert len(kept) == count
        else:
            assert kept
            assert all(k["read_at"] for k in kept)
    assert waited <= 30, f"过了 {waited:.0f} 秒才提醒"
