from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, row, row_action
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import PROXY, UI, Alarm, drawer, shut
from playwright.sync_api import Page, expect

Ui = Callable[[str], Page]
Watch = Callable[..., PageProblems]
SYSTEM = "atlas-system"
BROKEN = "业务告警失灵"
BROKEN_S = 660
QUIET_S = 300
TOLD = 3


@pytest.mark.case("NTF-P04")
def test_ntf_p04(alarm: Alarm, ui: Ui, watch: Watch, screens: Screens) -> None:
    alarm.watch("发不出去")
    print(f"{alarm.fire():.0f} 秒后触发")
    until(lambda: bool(alarm.told()) and alarm.told()[0]["attempts"] > 0, 180, 3)
    unlike = []
    page = ui("/channels")
    watch(page)
    button(page, "发送记录").click()
    line = row(drawer(page), alarm.name)
    said = line.inner_text().replace("\n", " ")
    print("发送记录：", said)
    if "待发送" not in said:
        unlike.append(f"第一次被拒绝就不再重试，写的是：{said}")
    screens.take(page, "发送记录")

    def failed() -> int:
        (channel,) = alarm.rows(
            "SELECT failures FROM mon_channel WHERE channel_uuid = %(c)s", c=alarm.channel
        )
        return channel["failures"]

    waited = until(lambda: failed() >= TOLD, 300, 5)
    print(f"没人动它，{waited:.0f} 秒以后自己又试了几次：", alarm.told())
    page.reload()
    quiet(page)
    button(page, "发送记录").click()
    line = row(drawer(page), alarm.name)
    print("自动重试以后：", line.inner_text().replace("\n", " "))
    shut(page)
    expect(row(page, alarm.channel_name)).to_contain_text("异常")
    screens.take(page, "渠道标着异常")

    def broken() -> list[dict]:
        listed = alarm.api.get(f"{PROXY}/alerts")["data"]
        return [a for a in listed if a["name"] == BROKEN and alarm.channel_name in a["summary"]]

    print(f"连着 {TOLD} 次以后 {until(lambda: bool(broken()), BROKEN_S, 5):.0f} 秒，出现{BROKEN}")
    page = ui("/alerts")
    line = row(page, BROKEN)
    expect(line).to_contain_text("系统告警")
    expect(line).to_contain_text(alarm.channel_name)
    screens.take(page, "系统告警里写着渠道")
    print("现在：", alarm.told())
    assert unlike == []


@pytest.mark.case("NTF-P05")
def test_ntf_p05(alarm: Alarm, ui: Ui, watch: Watch, screens: Screens) -> None:
    alarm.watch("重启不丢")
    alarm.replicas(3)
    began = time.monotonic()
    alarm.cluster.kubectl(f"-n {SYSTEM} delete pod -l app=atlas-monitoring --wait=false")
    alarm.cluster.kubectl(f"-n {SYSTEM} rollout status deployment atlas-monitoring --timeout=120s")
    up = time.monotonic() - began
    print(f"监控告警服务 {up:.0f} 秒起来")
    time.sleep(QUIET_S)
    page = ui("/alerts")
    watch(page)
    lines = row(page, alarm.name)
    expect(lines).to_have_count(1)
    screens.take(page, "列表里只有一条")
    alerts, told = alarm.alerts(), alarm.told()
    print("告警", len(alerts), "条，通知", told)
    assert [a["ended_at"] for a in alerts] == [None]
    assert len(told) == 1
    assert up < 60


@pytest.mark.case("ALT-P04")
def test_alt_p04(alarm: Alarm, ui: Ui, watch: Watch, screens: Screens) -> None:
    alarm.watch("看不到数")
    print(f"{alarm.fire():.0f} 秒后触发")
    until(lambda: bool(alarm.told()), 120, 3)
    (first,) = alarm.open_ones()
    before = alarm.system_ones()
    with alarm.blind():
        time.sleep(QUIET_S)
        page = ui("/alerts")
        watch(page)
        expect(row(page, alarm.name)).to_have_count(1)
        screens.take(page, "Prometheus 停着，还在未恢复里")
        assert (alarm.open_ones(), len(alarm.alerts())) == ([first], 1)
        assert alarm.told(recovery=True) == []
        lost = [a for a in before if a not in alarm.system_ones()]
    until(alarm.answers, 180, 3)
    time.sleep(180)
    assert (alarm.open_ones(), len(alarm.alerts())) == ([first], 1)
    assert (len(alarm.told()), alarm.told(recovery=True)) == (1, [])
    page.reload()
    quiet(page)
    expect(row(page, alarm.name)).to_have_count(1)
    screens.take(page, "恢复以后还是这一条")
    alarm.replicas(1)
    took = until(lambda: alarm.alerts()[0]["ended_at"] is not None, 600, 5)
    print(f"副本调回来 {took:.0f} 秒后恢复")
    until(lambda: bool(alarm.told(recovery=True)), 60, 3)
    assert len(alarm.alerts()) == 1
    page.reload()
    quiet(page)
    expect(row(page, alarm.name)).to_have_count(0)
    screens.take(page, "正常恢复")
    assert lost == [], "Prometheus 停着的时候，这些系统告警被当成恢复了"


@pytest.mark.case("RUL-P05")
def test_rul_p05(alarm: Alarm, ui: Ui, watch: Watch, screens: Screens) -> None:
    alarm.watch("换不上新规则")
    kept = alarm.config()["live_version"]
    page = ui(f"/configs/edit?id={alarm.rule}")
    page.on("dialog", lambda d: d.accept())
    watch(page, r"/configs/[0-9a-f-]+/publish\S* 返回 50\d")
    expression = page.get_by_label("表达式", exact=True)
    with alarm.blind():
        expression.fill("value > 5")
        button(page, "发布").click()
        note = page.locator(".ant-message-notice, .ant-alert-error").filter(has_text="Prometheus")
        expect(note.first).to_be_visible(timeout=40_000)
        print("停着的时候发布：", note.first.inner_text().replace("\n", " "))
        screens.take(page, "停着的时候发布")
        now = alarm.config()
        assert (now["state"], now["live_version"]) == ("on", kept)
        assert now["live"]["rules"][0]["expression"] == "value > 2"
    until(alarm.answers, 180, 3)
    expect(page.locator(".ant-message-notice")).to_have_count(0, timeout=20_000)
    unlike = []
    if not button(page, "发布").is_enabled():
        unlike.append("发布失败以后「发布」变灰，要刷新页面才能再点")
        screens.take(page, "发布按钮变灰")
        page.goto(f"{page.url.split(UI)[0]}{UI}/configs/edit?id={alarm.rule}")
        quiet(page)
        expect(expression).to_have_value("value > 5")
    button(page, "发布").click()
    until(lambda: alarm.release()["status"] == "applying", 40, 0.5)
    with alarm.blind():
        listed = ui("/configs")
        watch(listed)
        line = row(listed, alarm.name)
        expect(line).to_contain_text("发布中")
        screens.take(listed, "发布中")
        took = until(lambda: alarm.release()["status"] == "reverted", 420, 5)
        print(f"{took:.0f} 秒后放弃，原因：", alarm.release()["reason"])
        listed.reload()
        quiet(listed)
        for text in ("启用", "发布失败", "有未发布的修改"):
            expect(line).to_contain_text(text)
        line.get_by_text("发布失败").hover()
        expect(listed.locator(".ant-tooltip").last).to_contain_text("Prometheus")
        screens.take(listed, "发布失败和原因")
        now = alarm.config()
        assert (now["state"], now["live_version"]) == ("on", kept)
        assert now["live"]["rules"][0]["expression"] == "value > 2"
        assert now["draft"]["rules"][0]["expression"] == "value > 5"
    until(alarm.answers, 180, 3)
    page.goto(f"{page.url.split(UI)[0]}{UI}/configs/edit?id={alarm.rule}")
    quiet(page)
    expect(expression).to_have_value("value > 5")
    button(page, "发布").click()
    until(lambda: alarm.release()["status"] == "live", 240, 3)
    listed.reload()
    quiet(listed)
    expect(line).not_to_contain_text("发布失败")
    expect(line).to_contain_text("> 5")
    screens.take(listed, "再发布就成功")
    releases = alarm.rows(
        "SELECT status, reason FROM mon_release WHERE config_uuid = %(r)s ORDER BY id"
    )
    print("各次发布：", releases)
    assert [r["status"] for r in releases] == ["live", "reverted", "live"]
    assert releases[1]["reason"]
    now = alarm.config()
    assert (now["state"], now["draft"]) == ("on", None)
    assert unlike == []
