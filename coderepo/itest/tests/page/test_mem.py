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
    menu_item,
    row,
    toast,
)
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import ADMIN, API, UC, Lab, goto, member_url, new_key, public
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
ATLAS = "/atlas/v1"


def account_menu(page: Page, name: str) -> None:
    page.locator(".ant-card").first.get_by_role("button", name="更多操作").click()
    menu_item(page, re.compile(name)).click()


def confirm(page: Page, ok: str) -> None:
    box = page.locator(".ant-modal-confirm").last
    button(box, ok).click()


@pytest.mark.case("MEM-P01")
def test_mem_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    ops, new = lab.person("甲运维"), lab.person("甲新人")
    account = lab[new].account
    host.user(account, f"other-{account}@itest.invalid")
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    page = ui(ops, f"/i/{instance['instance_uuid']}/members")
    watch(page, "account 返回 409")
    page.get_by_text(re.compile("^没有账号")).first.click()
    page.get_by_placeholder(re.compile("搜索姓名")).fill(new)
    line = row(page, new)
    expect(line).to_contain_text("未关联")
    line.click()
    expect(page.get_by_text("未关联")).to_be_visible()
    button(page, "创建账号").click()
    box = dialog(page, "创建账号")
    expect(box).to_contain_text("被占用时加数字后缀")
    expect(box).to_contain_text("忘记密码")
    screens.take(page, "创建账号")
    button(box, "创建").click()
    refused = box.get_by_role("alert")
    created = page.locator(".ant-message-notice").filter(has_text="已创建账号")
    expect(refused.or_(created).first).to_be_visible(timeout=20_000)
    wrong = refused.inner_text() if refused.count() else ""
    if wrong:
        screens.take(page, "用户名被占用")
        box.get_by_placeholder(re.compile("用户名")).or_(box.locator("input")).first.fill(
            f"{account}2"
        )
        button(box, "创建").click()
        toast(page, "已创建账号")
    card = page.locator(".ant-card").first
    expect(card).to_contain_text("已关联")
    expect(card).to_contain_text("由本系统创建")
    screens.take(page, "已关联")
    (kept,) = lab.accounts(instance, new)
    assert re.fullmatch(rf"{re.escape(account)}\d+|{re.escape(account)}[-_.]\d+", kept["username"])
    assert (kept["state"], kept["created_by_platform"]) == ("linked", True)
    assert kept["linked_by"] == lab[ops].id
    assert host.call("GET", f"/users/{kept['username']}")["email"] == f"{account}@example.com"
    again = lab.api(ops).refusal(
        "POST", lab.at(instance, f"/members/{lab[new].id}/account"), {"username": None}
    )
    assert again == (409, "ACCOUNT_EXISTS")
    assert wrong == "", "用户名留空时应该自动加数字后缀"


@pytest.mark.case("MEM-P02")
def test_mem_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    ops, yes, no = (lab.person(n) for n in ("甲运维", "对得上", "认错的"))
    users = {
        who: host.user(lab.slug(code), f"{lab[who].account}@example.com")
        for who, code in ((yes, "yes"), (no, "no"))
    }
    stranger = host.user(lab.slug("nobody"), f"{lab.slug('nobody')}@itest.invalid")
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    page = ui(ops, f"/i/{instance['instance_uuid']}/members")
    watch(page)
    button(page, "确认邮箱匹配").click()
    box = dialog(page, "确认邮箱匹配")
    mine = row(box, lab.mark.lower())
    expect(mine).to_have_count(2, timeout=30_000)
    expect(row(box, stranger.name)).to_have_count(0)
    screens.take(page, "两对")
    button(row(box, users[no].name), "不是").click()
    toast(page, "记下了：不是同一个人")
    expect(row(box, users[no].name)).to_have_count(0)
    row(box, users[yes].name).locator("input[type='checkbox']").check()
    box.get_by_role("button", name=re.compile("^确认选中的")).click()
    toast(page, "已确认 1 个")
    expect(row(box, users[yes].name)).to_have_count(0)
    box.get_by_role("button", name=re.compile(r"^关\s*闭$")).last.click()
    page.get_by_placeholder(re.compile("搜索姓名")).fill(yes)
    expect(row(page, yes)).to_contain_text(f"@{users[yes].name}")
    button(page, "确认邮箱匹配").click()
    box = dialog(page, "确认邮箱匹配")
    page.wait_for_timeout(3000)
    expect(row(box, lab.mark.lower())).to_have_count(0)
    box.get_by_role("button", name=re.compile(r"^关\s*闭$")).last.click()
    page.get_by_text("对不上的账号", exact=True).click()
    page.get_by_placeholder("搜索账号、邮箱").fill(lab.mark.lower())
    for name in (users[no].name, stranger.name):
        expect(row(page, name)).to_have_count(1)
    expect(row(page, users[yes].name)).to_have_count(0)
    screens.take(page, "对不上的账号")
    third = lab.person("手工关联的")
    button(row(page, stranger.name), "关联到成员").click()
    box = dialog(page, "关联到平台成员")
    choose(page, box.locator(".ant-select"), third, typed=third)
    button(box, "关联").click()
    toast(page, "已关联")
    (kept,) = lab.accounts(instance, yes)
    assert (kept["state"], kept["created_by_platform"]) == ("linked", False)
    (denied,) = lab.accounts(instance, no)
    assert denied["state"] == "rejected"
    assert lab.accounts(instance, third)[0]["username"] == stranger.name


@pytest.mark.case("MEM-P03")
def test_mem_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    ops, left = lab.person("甲运维"), lab.person("要离职的")
    first, second = (
        lab.connect(host, what) for host, what in zip(lab.hosts, ("第一台", "第二台"), strict=True)
    )
    lab.share(first, ops, "WRITE")
    key = new_key(tmp_path, lab.slug("key"))
    users, repos = [], []
    for host, instance in zip(lab.hosts, (first, second), strict=True):
        user = host.user(lab.slug("left"), f"{lab[left].account}@example.com")
        remote = host.find(user.name)
        assert remote
        base = lab.at(instance, f"/members/{lab[left].id}")
        lab.admin.post(f"{base}/account/link", {"remote_user_id": str(remote["id"])})
        lab.admin.post(f"{base}/keys", {"public_key": public(key), "title": None})
        repo = host.repo(lab.slug("a"))
        host.join(repo, user.name, "read")
        assert host.can_sign_in(user)
        assert host.pull(key, repo)
        users.append(user)
        repos.append(repo)
    lab.admin.post(f"{UC}/users/{lab[left].id}/disable", {"reason": "离职"})
    page = ui(ops, member_url(lab, first, left))
    watch(page)

    def gone() -> bool:
        page.reload()
        quiet(page)
        return page.get_by_text("已离职").count() > 0

    print(f"停用以后 {until(gone, 330, 15):.0f} 秒显示已离职")
    screens.take(page, "已离职")
    button(page, "离职处理").click()
    box = page.locator(".ant-modal-confirm").last
    expect(box).to_contain_text("只停你有读写权限的实例")
    button(box, "停用这些账号").click()
    result = page.locator(".ant-modal-confirm").filter(has_text="离职处理结果")
    expect(result).to_contain_text(f"{first['name']} @{users[0].name}：已停用")
    expect(result).to_contain_text(re.compile(rf"{second['name']} @{users[1].name}：跳过（.+）"))
    screens.take(page, "处理结果")
    assert not lab.hosts[0].can_sign_in(users[0])
    assert not lab.hosts[0].pull(key, repos[0])
    assert lab.hosts[1].can_sign_in(users[1])
    assert lab.hosts[1].pull(key, repos[1])
    states = [a["state"] for i in (first, second) for a in lab.accounts(i, left)]
    assert states == ["linked", "linked"]


@pytest.mark.case("MEM-P04")
def test_mem_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    ops, new = lab.person("甲运维"), lab.person("甲新人")
    user = host.user(lab.slug("new"), f"{lab.slug('new')}@itest.invalid")
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    remote = host.find(user.name)
    assert remote
    base = lab.at(instance, f"/members/{lab[new].id}")
    lab.admin.post(f"{base}/account/link", {"remote_user_id": str(remote["id"])})
    page = ui(ops, member_url(lab, instance, new))
    watch(page)
    card = page.locator(".ant-card").first
    expect(card).to_contain_text("已关联")
    account_menu(page, "解除关联")
    expect(page.locator(".ant-modal-confirm").last).to_contain_text("实例上的账号照常能用")
    screens.take(page, "解除关联")
    confirm(page, "确定")
    toast(page, "已解除关联")
    expect(card).to_contain_text("未关联")
    assert host.can_sign_in(user)
    button(page, "关联已有").click()
    box = dialog(page, "已有的账号")
    choose(page, box.locator(".ant-select"), f"@{user.name}", typed=user.name)
    button(box, "关联").click()
    toast(page, "已关联")
    expect(card).to_contain_text("已关联")
    account_menu(page, "在实例上停用")
    confirm(page, "停用")
    toast(page, "已在实例上停用")
    expect(card).to_contain_text("实例上已停用")
    screens.take(page, "实例上已停用")
    assert not host.can_sign_in(user)
    (kept,) = lab.accounts(instance, new)
    assert (kept["state"], kept["created_by_platform"]) == ("linked", False)


def worker(lab: Lab) -> dict[str, Any]:
    body = {
        "slug": lab.slug("t"),
        "name": lab.named("代码助手"),
        "spec": {
            "system_prompt": "你是测试助手",
            "model": {"model": lab.config.chat_model},
            "approval": {"default_mode": "auto", "allowed_modes": ["auto"]},
        },
        "auth_subject": "agent",
    }
    made = lab.admin.post(f"{ATLAS}/agents", body)
    return lab.admin.get(f"{ATLAS}/agents/{made['id']}/identity")


@pytest.mark.case("MEM-P05")
def test_mem_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    host = lab.hosts[0]
    ops = lab.person("甲运维")
    print("数字员工：", worker(lab))
    hidden, shown = host.repo(lab.slug("a")), host.repo(lab.slug("open"), private=False)
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    page = ui(ops, f"/i/{instance['instance_uuid']}/members")
    watch(page)
    line = row(page, lab.named("代码助手")).filter(has_not_text="MCP ·")

    def listed() -> bool:
        page.reload()
        page.locator("main").get_by_text("数字员工", exact=True).first.click()
        page.get_by_placeholder(re.compile("搜索姓名")).fill(lab.named("代码助手"))
        page.wait_for_timeout(800)
        quiet(page)
        return line.count() == 1

    print(f"新建的数字员工 {until(listed, 330, 15):.0f} 秒出现在名单里")
    expect(line).to_contain_text("所有者")
    line.click()
    expect(page.get_by_text(re.compile(rf"所有者.*{ADMIN}")).first).to_be_visible()
    button(page, "创建账号").click()
    button(dialog(page, "创建账号"), "创建").click()
    toast(page, "已创建账号")
    card = page.locator(".ant-card").first
    expect(card).to_contain_text("@atlas-")
    expect(card).to_contain_text("外部用户")
    screens.take(page, "数字员工的账号")
    (kept,) = [a for a in lab.accounts(instance) if a["username"].startswith("atlas-")]
    assert (kept["state"], kept["created_by_platform"]) == ("linked", True)
    seen = host._http.get(
        "/repos/search",
        params={"q": lab.mark.lower(), "limit": 50},
        auth=host.admin,
        headers={"Sudo": kept["username"]},
    ).json()["data"]
    assert [r["full_name"] for r in seen] == [shown], (hidden, seen)
    assert goto and API
