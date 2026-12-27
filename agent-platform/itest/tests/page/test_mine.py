from __future__ import annotations

import re
import zipfile
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, menu_item, row, toast
from conftest import ATLAS, MEMBER, WORKER, Chat, Lab
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def credential(lab: Lab, name: str) -> list[dict[str, Any]]:
    return lab.rows("SELECT * FROM credential WHERE name = %(n)s", n=name)


@pytest.mark.case("CRD-P01")
def test_crd_p01_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(MEMBER, "/credentials")
    watch(page)
    api = lab.api(MEMBER)
    name, secret = lab.named("测试令牌"), f"demo_{lab.mark}_first"
    page.get_by_role("button", name="添加凭据").first.click()
    menu_item(page, re.compile("令牌")).click()
    box = dialog(page, re.compile("添加.*令牌"))
    box.get_by_placeholder("例如：GitHub 令牌").fill(name)
    box.get_by_text("其他地址").click()
    host = f"{lab.mark.lower()}.example.com"
    box.get_by_placeholder("api.example.com").fill(host)
    box.get_by_role("button", name=re.compile(r"^添\s*加$")).first.click()
    box.get_by_placeholder("粘贴令牌").fill(secret)
    screens.take(page, "填好令牌")
    box.locator(".ant-modal-footer").get_by_role("button", name=re.compile(r"添\s*加")).click()
    toast(page, "已添加")
    line = page.locator("[class*='_row__']").filter(has_text=name).last
    expect(line).to_be_visible()
    assert secret not in page.content()
    page.reload()
    expect(page.get_by_text(name)).to_be_visible()
    assert secret not in page.content()
    screens.take(page, "列表里")

    def open_menu(item: str) -> None:
        page.locator("[class*='_row__']").filter(has_text=name).last.locator("button").last.click()
        menu_item(page, item).click()

    open_menu("编辑")
    edit = dialog(page, re.compile("编辑.*令牌"))
    expect(edit.get_by_placeholder("已保存，不修改请留空")).to_have_value("")
    assert secret not in page.content()
    (kept,) = credential(lab, name)
    each = str(kept["credential_uuid"])
    assert secret not in str(api.get(f"{ATLAS}/credentials"))
    assert secret not in str(api.get(f"{ATLAS}/credentials/{each}"))
    assert (kept["kind"], kept["owner_kind"], kept["enabled"]) == ("token", "user", True)
    assert str(kept["owner_uuid"]) == lab[MEMBER].id
    assert kept["sealed"]
    assert secret not in str(kept)

    fresh = f"demo_{lab.mark}_second"
    edit.get_by_placeholder("已保存，不修改请留空").fill(fresh)
    button(edit, "保存").click()
    toast(page, "已保存")
    (changed,) = credential(lab, name)
    assert changed["version"] == kept["version"] + 1
    assert changed["sealed"] != kept["sealed"]
    expect(page.locator("[class*='_row__']").filter(has_text=name).last).to_contain_text("更新于")
    screens.take(page, "更换以后")
    open_menu("删除")
    button(dialog(page, "删除"), "删除").click()
    toast(page, "已删除")
    expect(page.get_by_text(name)).to_have_count(0)
    assert credential(lab, name) == []
    slots = lab.rows("SELECT 1 FROM credential_slot WHERE credential_uuid = %(c)s", c=each)
    assert slots == []
    events = lab.rows(
        "SELECT kind, summary FROM credential_event WHERE credential_uuid = %(c)s ORDER BY id",
        c=each,
    )
    assert len(events) == 3
    assert not any(secret in str(e) or fresh in str(e) for e in events)


@pytest.mark.case("DEV-P01")
def test_dev_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(MEMBER, "/devices")
    watch(page)
    expect(page.get_by_text("还没有配对电脑")).to_be_visible()

    def pair() -> str:
        page.get_by_role("button", name="添加设备").first.click()
        box = dialog(page, "添加设备")
        expect(box.get_by_text(re.compile(r"\d+ 分 \d+ 秒内有效"))).to_be_visible()
        expect(box).to_contain_text("atlas-connect pair")
        expect(box).to_contain_text("atlas-connect run")
        found = re.search(r"--code (\S+)", box.inner_text())
        assert found
        screens.take(page, "配对码")
        button(box, "关闭").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        return found.group(1)

    first, second = pair(), pair()
    assert first != second
    api = lab.api(MEMBER)
    issued = api.post(f"{ATLAS}/devices/pairing")
    assert issued["code"]
    assert issued["expires_at"]
    assert api.get(f"{ATLAS}/devices")["data"] == []
    owned = lab.rows("SELECT 1 FROM device WHERE owner_uuid = %(u)s", u=lab[MEMBER].id)
    assert owned == []


def upload(page: Page, files: list[str]) -> None:
    page.locator("input[type='file']:not([webkitdirectory])").first.set_input_files(files)


def make_folder(page: Page, name: str) -> None:
    button(page, "新建文件夹").click()
    box = dialog(page, "新建文件夹")
    box.locator("input").fill(name)
    button(box, "创建").click()
    toast(page, "已创建文件夹")


def more(page: Page, line: Locator, item: str) -> None:
    line.hover()
    line.get_by_role("button", name="更多", exact=True).click()
    menu_item(page, item).click()


@pytest.mark.case("WSP-P01")
def test_wsp_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    who = lab.person("成员", {"atlas": "ATLAS_MEMBER"})
    api = lab.api(who)
    one, two = tmp_path / "采购合同.txt", tmp_path / "租赁合同.txt"
    one.write_text("采购" * 700, encoding="utf-8")
    two.write_text("租赁" * 300, encoding="utf-8")
    page = ui(who, "/workspace")
    watch(page)

    def listed(folder: str = "") -> dict[str, int]:
        found = api.get(f"{ATLAS}/workspace/entries", dir=folder)
        kept = [*found["dirs"], *found["files"]]
        return {e["name"]: e["size"] for e in kept if not e["name"].startswith(".")}

    make_folder(page, "合同")
    row(page, "合同").click()
    expect(page.get_by_role("navigation", name="位置")).to_contain_text("合同")
    upload(page, [str(one), str(two)])
    expect(row(page, one.name)).to_contain_text(re.compile(r"4\.1 ?KI?B", re.I))
    expect(row(page, two.name)).to_contain_text(re.compile(r"1\.8 ?KI?B", re.I))
    assert listed("合同") == {one.name: 4200, two.name: 1800}
    screens.take(page, "上传以后")
    page.get_by_placeholder("搜索文件和文件夹").fill("租赁")
    expect(row(page, two.name)).to_contain_text("合同")
    expect(row(page, one.name)).to_have_count(0)
    page.get_by_placeholder("搜索文件和文件夹").fill("")
    more(page, row(page, one.name), "重命名")
    box = dialog(page, "重命名文件")
    box.locator("input").fill("采购合同终稿.txt")
    button(box, "确定").click()
    expect(row(page, "采购合同终稿.txt")).to_be_visible()
    assert listed("合同") == {"采购合同终稿.txt": 4200, two.name: 1800}
    more(page, row(page, two.name), "移动")
    box = dialog(page, "移动")
    expect(button(box, "移到这里")).to_be_disabled()
    button(box, "我的工作空间").click()
    button(box, "移到这里").click()
    toast(page, "已移到「我的工作空间」")
    expect(row(page, two.name)).to_have_count(0)
    assert listed("合同") == {"采购合同终稿.txt": 4200}
    page.goto(f"{lab.config.base_url}/atlas-ui/workspace")
    line = row(page, two.name)
    expect(line).to_be_visible()
    line.hover()
    with page.expect_download() as got:
        line.get_by_role("button", name="下载", exact=True).click()
    kept = Path(got.value.path()).read_bytes()
    assert sha256(kept).digest() == sha256(two.read_bytes()).digest()
    more(page, row(page, re.compile("^合同")), "删除")
    box = page.get_by_role("dialog").last
    expect(box).to_contain_text("1")
    screens.take(page, "删除文件夹")
    button(box, "删除").click()
    expect(row(page, re.compile("^合同"))).to_have_count(0)
    assert listed() == {two.name: 1800}


@pytest.mark.case("WSP-P03")
def test_wsp_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    who = lab.person("成员", {"atlas": "ATLAS_MEMBER"})
    api = lab.api(who)
    big = bytes(range(256)) * 4 * 1024 * 9
    files = {
        "资料/说明.txt": "说明".encode(),
        "资料/空文件.txt": b"",
        "资料/二层/三层/大文件.bin": big,
    }
    for path, data in files.items():
        api.call("PUT", f"{ATLAS}/workspace/files", params={"path": path}, content=data)
    page = ui(who, "/workspace")
    watch(page)
    line = row(page, "资料")
    line.hover()
    with page.expect_download(timeout=120_000) as got:
        line.get_by_role("button", name="下载（zip）").click()
    saved = tmp_path / "资料.zip"
    got.value.save_as(saved)
    with zipfile.ZipFile(saved) as z:
        inside = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    assert {n.split("/", 1)[-1] if n.startswith("资料/") else n for n in inside} == {
        p.split("/", 1)[1] for p in files
    }
    for path, data in files.items():
        name = next(n for n in inside if n.endswith(path.split("/")[-1]))
        assert inside[name] == data, path


@pytest.mark.case("WSP-P02")
def test_wsp_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    folder = lab.named("周报")
    api = lab.api(MEMBER)
    api.post(f"{ATLAS}/workspace/folders", {"path": folder})
    agent = lab.agent("写周报", WORKER, ["filesystem"])
    lab.chatted(MEMBER, agent, "不用工具，只回复「收到」")
    page = ui(MEMBER, "/workspace")
    watch(page)
    line = row(page, folder)
    line.hover()
    line.get_by_role("button", name="在这个目录新建对话").first.click()
    page.wait_for_url(re.compile(r"dir="))
    chat = Chat(page)
    chat.pick("选择智能体", agent.name)
    chat.ask("写一个文件 第一周.md，内容是「完成合同审阅」，然后只回复「写好了」")
    expect(chat.answers.last).to_contain_text("写好了")
    screens.take(page, "写好了")
    page.goto(f"{lab.config.base_url}/atlas-ui/workspace?dir={folder}")
    expect(row(page, "第一周.md")).to_be_visible()
    thread = lab.rows(
        "SELECT workspace_dir FROM thread WHERE agent_uuid = %(a)s AND created_by_uuid = %(u)s",
        a=agent.id,
        u=lab[MEMBER].id,
    )
    assert [t["workspace_dir"] for t in thread].count(folder) == 1
    found = api.get(f"{ATLAS}/workspace/search", q="第一周.md")
    assert [f["path"] for f in found["files"] if lab.mark in f["path"]] == [f"{folder}/第一周.md"]
