from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, field, row, toast
from conftest import ADMIN, AGENT_MAIL, API, DATA_CODE, UC, Lab, goto, member_url, new_key, public
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def switch(page: Page, choice: str) -> None:
    page.get_by_title("切换实例").click()
    menu = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    menu.get_by_role("menuitem", name=choice).click()


def fill_host(page: Page, url: str, secret: str) -> Locator:
    box = dialog(page, "接入实例")
    box.locator(".ant-radio-button-wrapper").filter(has_text="Gitea").click()
    field(box, "地址").fill(url)
    field(box, "管理员令牌").fill(secret)
    return box


@pytest.mark.case("INS-P01")
def test_ins_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    repos = [host.repo(lab.slug(name)) for name in ("a", "b")]
    common = host.user(lab.slug("plain"), f"{lab.slug('plain')}@itest.invalid")
    page = ui(ADMIN, "/")
    watch(page, "/instances 返回 409")
    button(page, "接入实例").click()
    box = fill_host(page, host.url, host.token(lab.mark, common))
    expect(button(box, "接入")).to_be_disabled()
    button(box, "测试连接").click()
    expect(box.get_by_text("不是管理员").first).to_be_visible()
    expect(button(box, "接入")).to_be_disabled()
    screens.take(page, "普通用户的令牌")
    secret = host.token(f"{lab.mark}-admin")
    field(box, "管理员令牌").fill(secret)
    expect(button(box, "接入")).to_be_disabled()
    button(box, "测试连接").click()
    expect(box.get_by_text("可以接入")).to_be_visible()
    info = box.inner_text()
    assert "Gitea 28" in info, info
    assert host.admin[0] in info
    assert f":{host.ssh_port + 0}" in info or str(host.ssh_port) in info
    assert "能做什么" in info
    screens.take(page, "管理员令牌")
    field(box, "显示名").fill(lab.named("测试实例"))
    field(box, "数字员工邮箱域名").fill(AGENT_MAIL)
    button(box, "接入").click()
    page.wait_for_url(re.compile(r"/i/[0-9a-f-]{36}/projects"))
    for repo in repos:
        page.get_by_placeholder("搜索项目路径").fill(repo)
        expect(row(page, repo)).to_have_count(1)
    screens.take(page, "两个项目")
    each = page.url.split("/i/")[1].split("/")[0]

    switch(page, "接入实例")
    box = fill_host(page, host.url, secret)
    button(box, "测试连接").click()
    expect(box.get_by_text("可以接入")).to_be_visible()
    field(box, "数字员工邮箱域名").fill(AGENT_MAIL)
    button(box, "接入").click()
    expect(box.get_by_text(re.compile("已经接入"))).to_be_visible()
    screens.take(page, "同一个地址")
    kept = lab.rows("SELECT * FROM cr_instance WHERE tenant_uuid = %(t)s", t=lab.company.id)
    assert len(kept) == 1
    assert str(kept[0]["instance_uuid"]) == each
    assert (kept[0]["kind"], kept[0]["health"]) == ("gitea", "ok")
    assert secret not in str(kept[0])
    assert kept[0]["created_by"] == lab.admin_id


@pytest.mark.case("INS-P02")
def test_ins_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    host = lab.hosts[0]
    ops, member = lab.person("甲运维"), lab.person("甲开发")
    repo = host.repo(lab.slug("a"))
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    lab.admin.post(lab.at(instance, f"/members/{lab[member].id}/account"), {"username": None})
    key = {"public_key": public(new_key(tmp_path, lab.slug("key"))), "title": None}
    lab.admin.post(lab.at(instance, f"/members/{lab[member].id}/keys"), key)
    accounts = lab.accounts(instance)
    before = lab.instance(instance["instance_uuid"])[0]["credential_kms"]
    host.revoke(lab.token_name(host))

    theirs = ui(ops, member_url(lab, instance, member))
    told = theirs.get_by_text(re.compile("请(联系)?实例管理员更新令牌"))
    expect(told.first).to_be_visible(timeout=60_000)
    screens.take(theirs, "运维第一次打开")
    wrong = [
        what
        for what, seen in (
            ("还能点「添加公钥」", button(theirs, "添加公钥")),
            ("写着「还没有 SSH 公钥」", theirs.get_by_text("还没有 SSH 公钥")),
        )
        if seen.count() and seen.first.is_enabled()
    ]
    theirs.reload()
    expect(theirs.get_by_text("实例连接失败，暂时不能操作")).to_be_visible(timeout=30_000)
    expect(button(theirs, "添加公钥")).to_have_count(0)
    screens.take(theirs, "运维看到的")
    page = ui(ADMIN, member_url(lab, instance, member))
    expect(page.get_by_text(re.compile("打开「当前实例设置」换令牌"))).to_be_visible(timeout=30_000)
    switch(page, "当前实例设置")
    box = dialog(page, "实例设置")
    common = host.user(lab.slug("plain"), f"{lab.slug('plain')}@itest.invalid")
    secret = box.get_by_placeholder(re.compile("新的管理员令牌"))
    secret.fill(host.token(lab.mark, common))
    button(box, "换上").click()
    expect(box.locator(".ant-alert-error").filter(has_text="管理员")).to_be_visible()
    screens.take(page, "普通令牌换不上")
    assert lab.instance(instance["instance_uuid"])[0]["credential_kms"] == before
    fresh = host.token(f"{lab.mark}-new")
    secret.fill(fresh)
    button(box, "换上").click()
    toast(page, "已换上新令牌，连接恢复正常")
    screens.take(page, "换上新令牌")
    goto(lab, page, member_url(lab, instance, member))
    expect(page.get_by_text(lab.slug("key")).first).to_be_visible()
    goto(lab, page, f"/i/{instance['instance_uuid']}/projects")
    page.get_by_placeholder("搜索项目路径").fill(repo)
    expect(row(page, repo)).to_have_count(1)
    (kept,) = lab.instance(instance["instance_uuid"])
    assert (kept["health"], kept["health_reason"]) == ("ok", None)
    assert kept["credential_kms"] != before
    assert fresh not in str(kept)
    assert [a["account_uuid"] for a in lab.accounts(instance)] == [
        a["account_uuid"] for a in accounts
    ]
    assert wrong == [], "令牌失效以后第一次打开成员页"


@pytest.mark.case("INS-P03")
def test_ins_p03(lab: Lab, ui: Ui, screens: Screens) -> None:
    host = lab.hosts[0]
    ops = lab.person("甲运维")
    repo = host.repo(lab.slug("a"))
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    page = ui(ops, f"/i/{instance['instance_uuid']}/projects")
    expect(page.locator("tbody tr.ant-table-row").first).to_be_visible()
    host.running(False)
    try:
        page.reload()
        said = page.get_by_role("alert").filter(has_text=re.compile("连不上|连接失败|不可用"))
        expect(said.first).to_be_visible(timeout=90_000)
        expect(page.get_by_text("没有找到项目")).to_have_count(0)
        screens.take(page, "停机时的项目页")
        page.get_by_role("link", name="成员").click()
        page.get_by_placeholder(re.compile("搜索姓名")).fill(ops)
        expect(row(page, ops)).to_have_count(1)
        screens.take(page, "停机时的成员页")
    finally:
        host.running(True)
    goto(lab, page, f"/i/{instance['instance_uuid']}/projects")
    page.get_by_placeholder("搜索项目路径").fill(repo)
    expect(row(page, repo)).to_have_count(1, timeout=60_000)
    row(page, repo).click()
    expect(button(page, "添加成员")).to_be_visible(timeout=30_000)
    screens.take(page, "恢复以后")
    assert lab.instance(instance["instance_uuid"])[0]["health"] == "ok"


@pytest.mark.case("INS-P04")
def test_ins_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    host = lab.hosts[0]
    people = [lab.person(f"成员{n}") for n in "一二三"]
    repo = host.repo(lab.slug("a"))
    instance = lab.connect(host)
    users = []
    for who in people:
        made = lab.admin.post(
            lab.at(instance, f"/members/{lab[who].id}/account"), {"username": None}
        )
        users.append(made["username"])
        host.join(repo, made["username"], "write")
    key = {"public_key": public(new_key(tmp_path, lab.slug("key"))), "title": None}
    lab.admin.post(lab.at(instance, f"/members/{lab[people[0]].id}/keys"), key)
    page = ui(ADMIN, f"/i/{instance['instance_uuid']}/projects")
    watch(page, r"/instances/\S+ 返回 404")
    switch(page, "当前实例设置")
    box = dialog(page, "实例设置")
    expect(box.get_by_text(re.compile("只删本系统里关于这个实例的数据"))).to_be_visible()
    cut = button(box, "断开")
    expect(cut).to_be_disabled()
    typed = box.get_by_placeholder(instance["name"])
    typed.fill("不是这个名字")
    expect(cut).to_be_disabled()
    typed.fill(instance["name"])
    screens.take(page, "输对名字")
    cut.click()
    toast(page, f"已断开 {instance['name']}")
    expect(page.get_by_text("还没有接入代码托管实例")).to_be_visible()
    assert lab.instance(instance["instance_uuid"]) == []
    assert lab.accounts(instance) == []
    data = lab.rows(
        "SELECT 1 FROM uc_data_object WHERE data_id = %(i)s",
        "atlas_usercenter",
        i=instance["instance_uuid"],
    )
    assert data == []
    assert all(host.find(name) for name in users)
    assert set(users) <= set(host.members(repo))
    assert len(host.keys(users[0])) == 1

    button(page, "接入实例").click()
    box = fill_host(page, host.url, host.token(f"{lab.mark}-again"))
    button(box, "测试连接").click()
    expect(box.get_by_text("可以接入")).to_be_visible()
    field(box, "数字员工邮箱域名").fill(AGENT_MAIL)
    button(box, "接入").click()
    page.wait_for_url(re.compile(r"/i/[0-9a-f-]{36}/projects"))
    page.get_by_role("link", name="成员").click()
    button(page, "确认邮箱匹配").click()
    box = dialog(page, "确认邮箱匹配")
    for name in users:
        expect(row(box, f"@{name}")).to_have_count(1, timeout=30_000)
    screens.take(page, "按邮箱对得上")
    assert lab.admin.get(f"{UC}/data", scope="all", data_code=DATA_CODE)["total"] == 1
    assert len(lab.admin.get(f"{API}/instances")) == 1
