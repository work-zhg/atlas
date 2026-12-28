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
    search,
    toast,
)
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import BASIC, OPS, UI, Desk, confirm, head_action, tab
from playwright.sync_api import Locator, Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
SECRET_KEY = re.compile(r"password|secret|token|api_?key|private|credential", re.IGNORECASE)
PLAIN = re.compile(r"[\d\s.]*|（空）.*")
SECRET_VALUE = re.compile(r"\b(sk-|ghp_|xox|AKIA|eyJ)\w{6,}|-----BEGIN")
UNITS = {"秒": 1, "分钟": 60, "小时": 3600}
TEMPLATE_LIST = "/atlas-ops-ui/templates"
PARAM, PARAMS = "signup.sweep_s", f"{OPS}/systems/opscenter/proxy/configs"
APPS = "/usercenter-ops-ui/apps"
HOME = "/uc-ui/me"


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
    print("能点的：", sorted(changeable))
    assert not [x for x in changeable if re.search("删除|停用|重置", x[2])]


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


@pytest.mark.case("PRM-P01")
def test_prm_p01(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    kept = desk.api.get(f"{PARAMS}/{PARAM}")
    assert not kept["overridden"]
    (began,) = desk.rows("atlas_opscenter", "SELECT now() AS at")
    page = console(f"{UI}/params?system=opscenter")
    watch(page, r"/configs/signup\.sweep_s 返回 422")
    note = f"集成测试 {desk.mark}"
    line = row(page, PARAM)

    def edit(value: str) -> Locator:
        button(line, "编辑").click()
        drawer = page.locator(".ant-drawer-open").last
        drawer.locator(".ant-drawer-body input").first.fill(value)
        return drawer

    try:
        search(page, "搜索参数说明、参数键", PARAM)
        drawer = edit("1800")
        drawer.get_by_placeholder("例如：评测期间临时放宽").fill(note)
        screens.take(page, "改之前的对比")
        button(drawer, "保存").click()
        toast(page, "已保存")
        expect(line).to_contain_text("1800")
        expect(line).to_contain_text("已修改")
        expect(line).to_contain_text("运营：")
        page.get_by_role("checkbox", name="仅显示已修改").check()
        expect(line).to_have_count(1)
        screens.take(page, "改完以后的列表")
        drawer = edit("-1")
        button(drawer, "保存").click()
        said = drawer.locator(".ant-alert-error, .ant-typography-danger").first
        expect(said).to_be_visible()
        print("填 -1 时说：", said.inner_text())
        screens.take(page, "超出范围")
        assert desk.api.get(f"{PARAMS}/{PARAM}")["effective"] == 1800
        drawer.get_by_role("button", name=re.compile("^取\\s*消$")).click()
        expect(page.locator(".ant-drawer-open")).to_have_count(0)
        row_action(page, line, "修改记录")
        past = page.locator(".ant-drawer-open").last
        expect(past).to_contain_text(note)
        lines = past.locator("tbody tr.ant-table-row")
        count = lines.count()
        button(lines.nth(1), "回滚").click()
        ask = page.locator(".ant-modal-confirm").last
        screens.take(page, "回滚前的对比")
        button(ask, "回滚").click()
        toast(page, "已回滚到版本")
        expect(lines).to_have_count(count + 1)
        screens.take(page, "修改记录")
        assert desk.api.get(f"{PARAMS}/{PARAM}")["effective"] == kept["effective"]
        past.locator(".ant-drawer-footer button").click()
        expect(page.locator(".ant-drawer-open")).to_have_count(0)
        page.get_by_role("checkbox", name="仅显示已修改").uncheck()
        expect(line).not_to_contain_text("已修改")
        drawer = edit("1200")
        button(drawer, "保存").click()
        toast(page, "已保存")
        expect(line).to_contain_text("1200")
        button(line, "编辑").click()
        button(page.locator(".ant-drawer-open").last, "恢复默认值").click()
        toast(page, "已恢复默认值")
        expect(line).not_to_contain_text("已修改")
        screens.take(page, "恢复默认值")
    finally:
        now = desk.api.get(f"{PARAMS}/{PARAM}")
        if now["overridden"]:
            back = {"value": None, "expected_version": now["version"], "note": note}
            desk.api.put(f"{PARAMS}/{PARAM}", back)
    assert desk.api.get(f"{PARAMS}/{PARAM}")["effective"] == kept["effective"]
    audits = desk.rows(
        "atlas_opscenter",
        "SELECT action, result, operator_name FROM ops_audit WHERE at >= %(t)s"
        " AND (detail::text LIKE %(k)s OR target::text LIKE %(k)s OR action LIKE '%%config%%')"
        " ORDER BY id",
        t=began["at"],
        k=f"%{PARAM}%",
    )
    print("审计：", [tuple(a.values()) for a in audits])
    assert [a["result"] for a in audits if a["result"] == "OK"] == ["OK"] * 4
    assert len({a["operator_name"] for a in audits}) == 1


def once(page: Page) -> dict[str, str]:
    box = dialog(page, "应用凭据")
    lines = box.locator(".ops-once-row")
    expect(lines.first).to_be_visible(timeout=30_000)
    print("凭据弹窗写着：", box.inner_text().replace("\n", " / ")[:80])
    found = {
        one.locator(".ops-muted").inner_text().strip(): one.locator(".ops-mono").inner_text()
        for one in lines.all()
    }
    button(box, "完成").click()
    expect(box).to_have_count(0)
    return found


@pytest.mark.case("APP-P01")
def test_app_p01(
    desk: Desk, console: Console, page_as, companies, watch: Watch, screens: Screens
) -> None:
    base = desk.config.base_url
    company = desk.open("用新应用", *BASIC)
    code, name = desk.code()[:31], f"测试应用{desk.mark}"
    role, home = f"itest_{desk.mark}_admin".upper(), f"{base}{HOME}"
    page = console(APPS)
    watch(page, r"POST .*/apps 返回 4\d\d")

    def fill(title: str, ok: str, **values: str) -> Locator:
        box = dialog(page, title)
        for label, value in values.items():
            field(box, label).fill(value)
        button(box, ok).click()
        return box

    button(page, "接入应用").click()
    fill("接入应用", "接入", 应用名称=name, 应用编码=code, 入口地址=home)
    first = once(page)
    assert set(first) == {"App Key", "App Secret"}
    button(page, "接入应用").click()
    box = fill("接入应用", "接入", 应用名称=f"{name}二", 应用编码=code)
    said = box.locator(".ant-alert").or_(page.locator(".ant-message-notice")).first
    expect(said).to_contain_text("已存在")
    print("编码重复时说：", said.inner_text())
    screens.take(page, "编码重复")
    button(box, "取消").click()
    row(page, code).locator("td").first.click()
    expect(page.locator("h1")).to_contain_text(name)
    app = page.url.rsplit("/", 1)[1]
    try:
        pane = tab(page, "操作码")
        for n, what in enumerate(("看合同", "建合同"), 1):
            button(pane, "新建操作码").click()
            fill("新建操作码", "保存", 名称=what, 编码=f"contract:op{n}", 模块="合同")
            expect(row(pane, what)).to_have_count(1)
        pane = tab(page, "菜单")
        button(pane, "新建菜单").click()
        fill("新建菜单", "保存", 名称="合同列表", 编码="contracts", 路径="/contracts")
        expect(row(pane, "合同列表")).to_contain_text("按角色")
        pane = tab(page, "内置角色")
        button(pane, "新建角色").click()
        fill("新建角色", "保存", 名称="合同管理员", 编码=role)
        box = dialog(page, "编辑角色")
        for what in ("看合同", "建合同"):
            box.locator("label.ops-opt").filter(has_text=what).click()
        box.get_by_role("tab", name="菜单权限").click()
        box.locator("label.ops-opt").filter(has_text="合同列表").click()
        expect(box.locator("label.ops-opt input:checked")).to_have_count(3)
        screens.take(page, "给角色勾上菜单")
        button(box, "保存").click()
        toast(page, "已保存，对所有企业生效")
        screens.take(page, "应用详情")
        page.goto(f"{base}{UI}/tenants/{company.id}")
        pane = tab(page, "应用")
        pane.get_by_role("switch", name=f"启用 {name}").click()
        toast(page, "已启用")
        screens.take(page, "开给企业")

        mine = page_as(company, "丙管理员", "/uc-ui/perm/grants")
        watch(mine)
        mine.locator(".ant-segmented-item").filter(has_text="人员").click()
        mine.locator(".uc-panel .ant-select").click()
        mine.keyboard.type("丙管理员")
        popup = mine.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
        popup.locator(".ant-select-item-option").filter(has_text="丙管理员").click()
        button(mine, "授予角色").click()
        box = dialog(mine, "授予角色")
        box.locator("label.uc-opt").filter(has_text=role).locator("input").check()
        screens.take(mine, "能选到新应用的角色")
        button(box, "授权").click()
        toast(mine, "已授予 1 项")
        link = mine.locator("a").filter(has_text=name)
        mine.goto(f"{base}/uc-ui/me")
        mine.get_by_role("button", name="切换应用").click()
        expect(link).to_be_visible()
        assert link.get_attribute("href") == home
        screens.take(mine, "切换应用里有它")
        link.click()
        mine.wait_for_url(re.compile(re.escape(HOME)))

        page.goto(f"{base}{APPS}/{app}")
        head_action(page, "重置 App Secret")
        button(page.locator(".ant-modal-confirm").last, "重置").click()
        again = once(page)
        assert again["App Secret"] != first["App Secret"]
        head_action(page, "停用")
        ask = page.locator(".ant-modal-confirm").last
        expect(ask).to_contain_text("所有企业都无法访问该应用")
        button(ask, "停用").click()
        toast(page, "已停用")
        screens.take(page, "停用以后")
        mine.goto(f"{base}/uc-ui/me")
        mine.get_by_role("button", name="切换应用").click()
        expect(mine.locator("a[href*='/atlas-ui']").first).to_be_visible()
        expect(link).to_have_count(0)
        screens.take(mine, "切换应用里没有了")
    finally:
        path = f"{OPS}/systems/usercenter/proxy/apps/{app}"
        if desk.api.get(path)["status"] == "active":
            desk.api.post(f"{path}/disable")
    (kept,) = desk.rows(
        "atlas_usercenter",
        "SELECT status, secret_hash FROM uc_app WHERE uuid = %(a)s",
        a=app,
    )
    assert kept["status"] == "disabled"
    assert again["App Secret"] not in kept["secret_hash"]
    granted = desk.rows(
        "atlas_usercenter",
        "SELECT g.id FROM uc_grant g JOIN uc_role r ON r.uuid = g.role_uuid"
        " WHERE r.code = %(r)s AND g.tenant_uuid = %(t)s",
        r=role,
        t=company.id,
    )
    assert len(granted) == 1
