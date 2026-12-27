from __future__ import annotations

import base64
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.kit import until
from conftest import API, FIRST, PM, VIEWER, Lab, goto
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP4z8CAFWEXHbQSACj/P8Fu7N9hAAAAAElFTkSuQmCC"
)
PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)


@pytest.mark.case("SPC-P01")
def test_spc_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    made = lab.setup()
    flow = lab.start(made, "文件")
    page = ui(PM, f"/flows/{flow}/space")
    watch(page, r"/space\S* 返回 4")
    contents = {
        "说明.md": f"# 登录\n\n扫码登录 {lab.mark}\n".encode(),
        "示意图.png": PNG,
        "合同.pdf": PDF,
        "压缩包.zip": b"PK\x05\x06" + b"\0" * 18,
    }
    paths = []
    for name, content in contents.items():
        (tmp_path / name).write_bytes(content)
        paths.append(tmp_path / name)
    page.locator("input[type='file']").set_input_files(paths)
    for name in contents:
        expect(page.locator(".wsfile").filter(has_text=name)).to_be_visible(timeout=20_000)
    screens.take(page, "都在列表里")

    def look(name: str) -> None:
        page.locator(".wsfile a").filter(has_text=name).first.click()

    look("说明.md")
    expect(page.locator(".mdoc h1")).to_have_text("登录")
    look("示意图.png")
    image = page.locator(".card.pad img")
    expect(image).to_be_visible()
    until(lambda: image.evaluate("el => el.naturalWidth") > 0, 10, 0.5)
    look("合同.pdf")
    expect(page.locator(".card.pad iframe, .card.pad embed, .card.pad object")).to_be_visible()
    screens.take(page, "PDF")
    look("压缩包.zip")
    expect(page.get_by_text("这种文件不能直接预览")).to_be_visible()

    lab.begin(flow)
    folder = page.locator(".wsdir").filter(has_text=FIRST)
    lab.worked(flow, "n1")
    page.wait_for_timeout(20_000)
    by_itself = bool(folder.count())
    if not by_itself:
        screens.take(page, "做完以后没有自己出现")
        page.reload()
    folder.click()
    made_file = page.locator(".wsfile").filter(has_text="需求.md")
    expect(made_file).to_be_visible(timeout=60_000)
    screens.take(page, "数字员工写的文件")
    look("需求.md")
    shown = page.locator(".mdoc")
    expect(shown).to_contain_text("扫码")
    with page.expect_download() as got:
        made_file.get_by_role("link", name=re.compile("^下载")).or_(
            made_file.get_by_role("button", name=re.compile("^下载"))
        ).first.click()
    saved = tmp_path / "下载的.md"
    got.value.save_as(saved)
    assert saved.read_text().strip() in shown.inner_text() or shown.inner_text().strip() in (
        saved.read_text()
    )

    limit = lab.api(PM).get(f"{API}/processes/{flow}/space")["upload_max_bytes"]
    print(f"单个文件上限 {limit / 1024 / 1024:.0f} MB")
    big = tmp_path / "太大的.bin"
    with big.open("wb") as out:
        out.truncate(limit + 1024 * 1024)
    page.locator("input[type='file']").set_input_files(big)
    said = page.locator(".ant-message-notice").filter(has_text=re.compile("太大|超过|不能超过"))
    expect(said.first).to_be_visible(timeout=120_000)
    print("超限时说：", said.first.inner_text())
    screens.take(page, "传不上去")
    names = lab.files(flow, "资料")
    assert names == sorted(contents)
    assert "需求.md" in lab.files(flow, FIRST)
    assert by_itself, "数字员工写完 20 秒了，不刷新页面看不到文件"


@pytest.mark.case("SPC-P02")
def test_spc_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "只读看文件")
    lab.upload(flow, "资料/说明.md", f"扫码登录 {lab.mark}\n".encode())
    page = ui(VIEWER, f"/flows/{flow}/space")
    watch(page)
    page.locator(".wsdir").filter(has_text="资料").click()
    line = page.locator(".wsfile").filter(has_text="说明.md")
    line.locator("a").first.click()
    expect(page.locator(".mdoc")).to_contain_text(lab.mark)
    with page.expect_download() as got:
        line.get_by_role("link", name=re.compile("^下载")).or_(
            line.get_by_role("button", name=re.compile("^下载"))
        ).first.click()
    assert lab.mark in Path(got.value.path()).read_text()
    expect(button(page, "上传资料")).to_have_count(0)
    screens.take(page, "只读成员看文件")
    goto(lab, page, f"/flows/{flow}")
    url = f"{API}/processes/{flow}/space"
    refused = lab.api(VIEWER)._send("PUT", url, params={"path": "资料/偷传.md"}, content=b"x")
    assert refused.status_code == 403
