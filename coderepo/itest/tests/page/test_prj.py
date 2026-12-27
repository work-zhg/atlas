from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    row,
    row_action,
    toast,
)
from conftest import Lab, goto, member_url, new_key, public
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def own_account(lab: Lab, instance: dict[str, Any], who: str) -> str:
    base = lab.at(instance, f"/members/{lab[who].id}/account")
    return lab.admin.post(base, {"username": None})["username"]


def open_project(lab: Lab, page: Page, instance: dict[str, Any], repo: str) -> None:
    goto(lab, page, f"/i/{instance['instance_uuid']}/projects")
    page.get_by_placeholder("搜索项目路径").fill(repo)
    row(page, repo).click()
    page.wait_for_url(re.compile(r"/projects/projects/\d+"))


@pytest.mark.case("PRJ-P01")
def test_prj_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    dev, new, reader = (lab.person(n) for n in ("甲开发", "甲新人", "甲只读"))
    mine, other = host.repo(lab.slug("a")), host.repo(lab.slug("b"))
    instance = lab.connect(host)
    host.join(mine, own_account(lab, instance, dev), "admin")
    known = own_account(lab, instance, reader)
    page = ui(dev, "/")
    watch(page)
    lines = page.locator("tbody tr.ant-table-row")
    expect(lines).to_have_count(1, timeout=30_000)
    expect(lines.first).to_contain_text(mine)
    expect(page.get_by_role("link", name="成员")).to_have_count(0)
    screens.take(page, "只有自己能管的项目")
    seen = lab.api(dev).get(lab.at(instance, "/projects"))["items"]
    assert [p["path"] for p in seen] == [mine], other
    lines.first.click()
    button(page, "添加成员").click()
    box = dialog(page, "添加成员")
    subjects = box.locator(".ant-select").first
    for who in (new, reader):
        choose(page, subjects, who, typed=who)
        page.wait_for_timeout(500)
    page.keyboard.press("Escape")
    choose(page, box.locator(".ant-select").nth(1), "写入")
    screens.take(page, "添加两个人")
    button(box, "添加").click()
    toast(page, re.compile("已添加 2 人，并创建了账号 @"))
    screens.take(page, "已添加")
    for who in (new, reader):
        expect(row(page, who)).to_contain_text("直接")
    created = lab.accounts(instance, new)[0]
    assert (created["state"], created["created_by_platform"]) == ("linked", True)
    assert created["linked_by"] == lab[dev].id
    roles = host.members(mine)
    assert roles[created["username"]] == roles[known] == "write"


@pytest.mark.case("PRJ-P02")
def test_prj_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    host = lab.hosts[0]
    ops, new = lab.person("甲运维"), lab.person("甲新人")
    repo = host.repo(lab.slug("a"))
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    user = own_account(lab, instance, new)
    host.join(repo, user, "write")
    key = new_key(tmp_path, lab.slug("key"))
    base = lab.at(instance, f"/members/{lab[new].id}/keys")
    lab.admin.post(base, {"public_key": public(key), "title": None})
    copy = tmp_path / "copy"
    assert host.git(key, "clone", "-q", host.ssh_url(repo), "copy", at=tmp_path).returncode == 0

    def push(name: str) -> bool:
        who = ("-c", "user.name=t", "-c", "user.email=t@itest.invalid")
        (copy / name).write_text(name)
        host.git(key, "add", name, at=copy)
        assert host.git(key, *who, "commit", "-qm", name, at=copy).returncode == 0
        return host.git(key, "push", "-q", at=copy).returncode == 0

    assert push("one")
    page = ui(ops, f"/i/{instance['instance_uuid']}/projects")
    watch(page)
    open_project(lab, page, instance, repo)
    line = row(page, new)
    choose(page, line.locator(".ant-select"), "读取")
    toast(page, "已改角色")
    screens.take(page, "改成读取")
    assert host.members(repo)[user] == "read"
    assert not push("two")
    assert host.pull(key, repo)
    row_action(page, line, "移除")
    button(page.locator(".ant-modal-confirm").last, "移除").click()
    toast(page, "已移除")
    expect(line).to_have_count(0)
    page.reload()
    expect(
        page.get_by_role("heading", name="成员").or_(page.get_by_text("成员")).first
    ).to_be_visible()
    expect(row(page, new)).to_have_count(0)
    screens.take(page, "移除以后")
    assert user not in host.members(repo)
    assert not host.pull(key, repo)


@pytest.mark.case("PRJ-P03")
def test_prj_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    ops, claimed = lab.person("甲运维"), lab.person("被认领的")
    repo = host.repo(lab.slug("a"))
    first, second = (host.user(lab.slug(n), f"{lab.slug(n)}@itest.invalid") for n in ("one", "two"))
    host.join(repo, first.name, "write")
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    page = ui(ops, f"/i/{instance['instance_uuid']}/projects")
    watch(page)
    open_project(lab, page, instance, repo)
    strangers = page.locator(".ant-card").filter(has_text="对不上平台成员的账号")
    expect(row(strangers, first.name)).to_have_count(1)
    screens.take(page, "对不上的账号")
    row_action(page, row(strangers, first.name), "关联到成员")
    box = dialog(page, "关联到平台成员")
    choose(page, box.locator(".ant-select"), claimed, typed=claimed)
    button(box, "关联").click()
    toast(page, "已关联")
    expect(row(page.locator(".ant-card").first, claimed)).to_contain_text(f"@{first.name}")
    host.join(repo, second.name, "read")
    page.reload()
    row_action(page, row(strangers, second.name), "移除")
    button(page.locator(".ant-modal-confirm").last, "移除").click()
    toast(page, "已移除")
    expect(page.get_by_text(second.name)).to_have_count(0)
    screens.take(page, "认领和移除以后")
    assert second.name not in host.members(repo)
    (kept,) = lab.accounts(instance, claimed)
    assert (kept["state"], kept["username"]) == ("linked", first.name)


@pytest.mark.case("PRJ-P04")
def test_prj_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    host = lab.hosts[0]
    reader, other = lab.person("甲只读"), lab.person("甲开发")
    repo = host.repo(lab.slug("a"))
    instance = lab.connect(host)
    lab.share(instance, reader, "READ")
    host.join(repo, own_account(lab, instance, other), "write")
    key = {"public_key": public(new_key(tmp_path, lab.slug("key"))), "title": None}
    lab.admin.post(lab.at(instance, f"/members/{lab[other].id}/keys"), key)
    page = ui(reader, f"/i/{instance['instance_uuid']}/projects")
    watch(page)
    open_project(lab, page, instance, repo)
    expect(row(page, other)).to_have_count(1)
    expect(button(page, "添加成员")).to_have_count(0)
    expect(page.get_by_text("你对这个实例只读，只能查看")).to_be_visible()
    screens.take(page, "只读看项目")
    goto(lab, page, member_url(lab, instance, other))
    expect(page.get_by_text(lab.slug("key")).first).to_be_visible()
    add = button(page, "添加公钥")
    expect(add).to_be_disabled()
    add.locator("xpath=..").hover()
    expect(page.locator(".ant-tooltip").filter(has_text="读写").first).to_be_visible()
    screens.take(page, "说明要读写权限")
    page.mouse.move(5, 500)
    expect(page.locator(".ant-tooltip:visible")).to_have_count(0)
    page.locator(".ant-card").first.get_by_role("button", name="更多操作").click()
    menu = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    for item in menu.get_by_role("menuitem").all():
        expect(item).to_have_attribute("aria-disabled", "true")
    refused = lab.api(reader).refusal(
        "POST", lab.at(instance, f"/members/{lab[other].id}/account/block")
    )
    assert refused[0] == 403
