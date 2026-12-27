from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, row, row_action, toast
from conftest import Lab, member_url, new_key, public
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
KEY_BOX = re.compile("^ssh-ed25519")


def add_key(page: Page, text: str) -> None:
    button(page, "添加公钥").click()
    box = dialog(page, "添加 SSH 公钥")
    box.get_by_placeholder(KEY_BOX).fill(text)
    button(box, "添加").click()


@pytest.mark.case("PUB-P01")
def test_pub_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    host = lab.hosts[0]
    ops, new = lab.person("甲运维"), lab.person("甲新人")
    repo = host.repo(lab.slug("a"))
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    base = lab.at(instance, f"/members/{lab[new].id}")
    user = lab.admin.post(f"{base}/account", {"username": None})["username"]
    host.join(repo, user, "read")
    comment = lab.slug("laptop")
    key = new_key(tmp_path, comment)
    assert not host.pull(key, repo)
    page = ui(ops, member_url(lab, instance, new))
    watch(page)
    add_key(page, public(key))
    toast(page, "已添加公钥")
    line = row(page, comment)
    expect(line).to_have_count(1)
    expect(line).to_contain_text("SHA256:")
    expect(line).to_contain_text("ED25519")
    screens.take(page, "加了一把")
    assert host.pull(key, repo)
    add_key(page, public(key))
    expect(page.get_by_role("dialog")).to_have_count(0, timeout=20_000)
    expect(line).to_have_count(1)
    again = lab.api(ops).post(f"{base}/keys", {"public_key": public(key), "title": None})
    (kept,) = host.keys(user)
    assert str(again["id"]) == str(kept["id"])
    row_action(page, line, "删除")
    button(page.locator(".ant-modal-confirm").last, "删除").click()
    toast(page, "已从实例删除")
    expect(line).to_have_count(0)
    screens.take(page, "删掉以后")
    assert host.keys(user) == []
    assert not host.pull(key, repo)


@pytest.mark.case("PUB-P02")
def test_pub_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path) -> None:
    host = lab.hosts[0]
    ops, new, other = (lab.person(n) for n in ("甲运维", "甲新人", "甲开发"))
    instance = lab.connect(host)
    lab.share(instance, ops, "WRITE")
    names = {}
    for who in (new, other):
        base = lab.at(instance, f"/members/{lab[who].id}")
        names[who] = lab.admin.post(f"{base}/account", {"username": None})["username"]
    taken = new_key(tmp_path, lab.slug("taken"))
    lab.admin.post(
        lab.at(instance, f"/members/{lab[other].id}/keys"),
        {"public_key": public(taken), "title": None},
    )
    private = new_key(tmp_path, lab.slug("secret")).read_text()
    page = ui(ops, member_url(lab, instance, new))
    watch(page, "/keys 返回 4")
    tries = (
        ("私钥", private, "私钥", (422, "PRIVATE_KEY_REJECTED")),
        ("乱写", "随便写的一段文字", "格式", (422, "INVALID_PUBLIC_KEY")),
        ("别人的", public(taken), "已经挂在", (409, "KEY_TAKEN")),
    )
    for name, text, says, code in tries:
        add_key(page, text)
        box = dialog(page, "添加 SSH 公钥")
        expect(box.locator(".ant-alert-error")).to_contain_text(says)
        screens.take(page, name)
        button(box, "取消").click()
        got = lab.api(ops).refusal(
            "POST",
            lab.at(instance, f"/members/{lab[new].id}/keys"),
            {"public_key": text, "title": None},
        )
        assert got == code
    assert host.keys(names[new]) == []
    (Path(lab.config.work_dir) / "private-body").write_text(private.splitlines()[2])
