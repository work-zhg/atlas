from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    dialog,
    field,
    options,
    pick,
    row,
    row_action,
    toast,
)
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import OPS, UI, Desk, confirm, head_action
from playwright.sync_api import Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
SECRET_KEY = re.compile(r"password|secret|token|api_?key|private|credential", re.IGNORECASE)
PLAIN = re.compile(r"[\d\s.]*|（空）.*")
SECRET_VALUE = re.compile(r"\b(sk-|ghp_|xox|AKIA|eyJ)\w{6,}|-----BEGIN")
UNITS = {"秒": 1, "分钟": 60, "小时": 3600}
TEMPLATE_LIST = "/atlas-ops-ui/templates"


@pytest.mark.case("ACC-P01")
def test_acc_p01(desk: Desk, companies, page_as, api_as, watch: Watch, screens: Screens) -> None:
    jia, who = companies["jia"], "甲管理员"
    page = page_as(jia, who, "/uc-ui/me")
    watch(page, r"/opscenter/api/me 返回 403")
    page.get_by_role("button", name="切换应用").click()
    expect(page.locator("a[href*='/atlas-ui']").first).to_be_visible()
    expect(page.locator("a[href*='/opscenter-ui']")).to_have_count(0)
    screens.take(page, "切换应用里没有运营中心")
    page.goto(f"{desk.config.base_url}{UI}/tenants")
    expect(page.get_by_text("未开通运营中心")).to_be_visible(timeout=20_000)
    expect(page.get_by_text("请联系平台管理员开通")).to_be_visible()
    expect(page.locator("nav a, aside a")).to_have_count(0)
    screens.take(page, "没有开通")
    assert api_as(jia, who).refusal("GET", f"{OPS}/tenants") == (403, "NOT_OPERATOR")


@pytest.mark.case("AUD-P01")
def test_aud_p01(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    company = desk.open("查审计", "atlas")
    page = console(f"{UI}/tenants/{company.id}")
    watch(page)
    head_action(page, "停用")
    confirm(page, "停用「", "停用", "查审计用")
    expect(page.locator("h1")).to_contain_text("已停用", timeout=60_000)
    desk.settled(company)
    head_action(page, "恢复")
    toast(page, "正在恢复")
    expect(page.locator("h1")).to_contain_text("正常", timeout=60_000)
    desk.settled(company)
    page.goto(f"{desk.config.base_url}{UI}/audit")
    pick(page, "操作类型", "企业")
    quiet(page)
    for what in ("停用企业", "恢复企业"):
        line = row(page, company.code).filter(has_text=what)
        expect(line).to_have_count(1)
        expect(line).to_contain_text("管理员")
        expect(line).to_contain_text("成功")
    screens.take(page, "停用和恢复")
    row(page, company.code).filter(has_text="停用企业").locator("td").first.click()
    drawer = page.locator(".ant-drawer-open")
    expect(drawer).to_contain_text("查审计用")
    expect(drawer).to_contain_text("操作时间")
    expect(drawer).to_contain_text("完成时间")
    screens.take(page, "停用那条的详情")
    page.wait_for_timeout(500)
    drawer.get_by_role("link", name=company.code).click()
    page.wait_for_url(re.compile(f"/tenants/{company.id}"))
    expect(page.locator("h1")).to_contain_text(company.name)
    page.goto(f"{desk.config.base_url}{UI}/audit")
    quiet(page)
    more = button(page, "加载更多")
    if more.count():
        more.click()
        quiet(page)
        page.wait_for_timeout(1000)
    lines = page.locator("tbody tr.ant-table-row")
    ids = lines.evaluate_all("rows => rows.map(r => r.dataset.rowKey)")
    times = [t.split("\t")[-1].split("\n")[-1] for t in lines.all_inner_texts()]
    print(f"审计一共看到 {len(ids)} 条")
    assert len(set(ids)) == len(ids)
    assert times == sorted(times, reverse=True)
    kept = desk.audits(company, "tenant.suspend") + desk.audits(company, "tenant.resume")
    assert [(k["result"], k["operator_name"]) for k in kept] == [("OK", "管理员")] * 2
    assert all(k["finished_at"] for k in kept)


def period(text: str) -> float:
    found = re.search(r"每 ([\d.]+) (秒|分钟|小时)", text)
    assert found, text
    return float(found[1]) * UNITS[found[2]]


@pytest.mark.case("JOB-P01")
def test_job_p01(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    page = console(f"{UI}/jobs")
    watch(page)
    quiet(page)
    lines = page.locator("tbody tr.ant-table-row")
    shortest: tuple[float, str, str] = (1e9, "", "")
    incomplete, failing = [], []
    systems = options(page, "系统")
    for system in systems:
        pick(page, "系统", system, system)
        quiet(page)
        page.wait_for_timeout(800)
        assert lines.count(), f"{system} 没有任务"
        for text in lines.all_inner_texts():
            parts = [p for p in re.split(r"[\t\n]+", text) if p]
            every = next(p for p in parts if p.startswith("每 "))
            if "—" in parts:
                incomplete.append((system, parts))
            if "异常" in parts:
                failing.append((system, parts[0]))
            shortest = min(shortest, (period(every), system, parts[0]))
        pick(page, "状态", "异常")
        page.wait_for_timeout(300)
        if lines.count():
            assert all("异常" in t for t in lines.all_inner_texts())
        else:
            expect(page.get_by_text("没有符合条件的任务")).to_be_visible()
        page.locator(".ant-select").nth(1).hover()
        page.locator(".ant-select-clear").click()
    screens.take(page, "最后一个系统的任务")
    print("有任务的系统：", systems)
    print("缺最近执行或耗时的：", incomplete)
    print("正在失败的任务：", failing)
    every, system, name = shortest
    pick(page, "系统", system, system)
    quiet(page)
    line = row(page, name).first
    expect(line).to_be_visible()
    before = line.locator("td").nth(2).inner_text()

    def ran() -> bool:
        page.reload()
        quiet(page)
        return line.locator("td").nth(2).inner_text() != before

    print(
        f"{system} 的「{name}」周期 {every:.0f} 秒，{until(ran, every * 2 + 60, 5):.0f} 秒后又跑了"
    )
    line.click()
    drawer = page.locator(".ant-drawer-open")
    head = drawer.locator("thead").inner_text()
    assert all(w in head for w in ("实例", "最近执行", "耗时", "下次执行")), head
    expect(drawer.locator("tbody tr.ant-table-row").first).to_be_visible()
    screens.take(page, "一个任务的各个实例")


@pytest.mark.case("PRM-P02")
def test_prm_p02(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    page = console(f"{UI}/params")
    watch(page)
    quiet(page)
    lines = page.locator("tbody tr.ant-table-row")
    systems = {
        s["name"]: s["code"]
        for s in desk.api.get(f"{OPS}/systems")
        if "settings" in s["capabilities"]
    }
    assert set(options(page, "系统")) == set(systems)
    seen, leaked, blank = {}, [], []
    for system, code in systems.items():
        page.goto(f"{desk.config.base_url}{UI}/params?system={code}")
        quiet(page)
        page.wait_for_timeout(800)
        assert not page.locator("main .ant-alert-error").count(), f"{system} 取参数报错"
        texts: list[list[str]] = []
        while True:
            for line in lines.all():
                texts.append(line.locator("td").all_inner_texts())
            after = page.locator(".ant-pagination-next:not(.ant-pagination-disabled) button")
            if not after.count():
                break
            after.click()
            page.wait_for_timeout(300)
        seen[system] = len(texts)
        for name, value, *_ in texts:
            key = name.strip().split("\n")[-1]
            if not name.strip().split("\n")[0]:
                blank.append((system, key))
            secret = SECRET_KEY.search(key) and not re.fullmatch(
                r"[\d\s.]*|（空）.*", value.strip()
            )
            if secret or SECRET_VALUE.search(value):
                leaked.append((system, key, len(value)))
        if len(seen) == 1:
            screens.take(page, "一个系统的参数")
    print("每个系统的参数个数：", seen)
    print("名字像机密、值不是空也不是数字的：", leaked)
    empty = [s for s, n in seen.items() if not n]
    assert (empty, blank) == ([], [])


@pytest.mark.case("APP-P02")
def test_app_p02(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    page = console("/usercenter-ops-ui/apps")
    watch(page)
    changeable, empty = set(), []
    for app in ("用户中心", "Atlas"):
        page.goto(f"{desk.config.base_url}/usercenter-ops-ui/apps")
        quiet(page)
        row(page, re.compile(rf"{app}")).first.locator("td").first.click()
        expect(page.locator("h1")).to_contain_text(app)
        print(app, "标成", page.locator("h1 .ant-tag").first.inner_text())
        for name in ("操作码", "菜单", "数据编码", "内置角色"):
            page.get_by_role("tab", name=name).click()
            quiet(page)
            pane = page.locator(".ant-tabs-tabpane-active")
            expect(pane.locator("tbody tr").first).to_be_visible()
            if not pane.locator("tbody tr.ant-table-row").count():
                empty.append((app, name))
            for made in pane.locator("button:visible").all():
                label = re.sub(r"\s", "", made.inner_text())
                if re.search("新建|删除|编辑", label) and made.is_enabled():
                    changeable.add((app, name, label))
            screens.take(page, f"{app}-{name}")
    assert empty == [("用户中心", "数据编码")]
    assert changeable == set()


@pytest.mark.case("MKT-P03")
def test_mkt_p03(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    page = console(TEMPLATE_LIST)
    watch(page, r"POST .*/sandbox-templates 返回 4")
    quiet(page)
    lines = page.locator("tbody tr.ant-table-row")
    before = lines.count()
    button(page, "新建模板").click()
    box = dialog(page, "新建模板")
    field(box, "名称").fill("集成测试写错的模板")
    field(box, "编码").fill(desk.code())
    field(box, "模板内容（YAML）").fill("spec:\n  containers: [\n - name: : bad")
    button(box, "新建").click()
    said = box.locator(".ant-alert")
    expect(said).to_be_visible(timeout=20_000)
    print("YAML 写错时说：", said.inner_text())
    screens.take(page, "YAML 写错")
    button(box, "取消").click()
    expect(box).to_have_count(0)
    page.reload()
    quiet(page)
    assert lines.count() == before
    row_action(page, lines.first, "编辑")
    drawer = page.locator(".ant-drawer-open").last
    content = field(drawer, "模板内容（YAML）")
    kept = content.input_value()
    assert kept
    content.fill(f"{kept}\n# 改了又取消")
    button(drawer, "取消").click()
    page.wait_for_timeout(600)
    page.reload()
    quiet(page)
    row_action(page, lines.first, "编辑")
    expect(content).to_have_value(kept)
