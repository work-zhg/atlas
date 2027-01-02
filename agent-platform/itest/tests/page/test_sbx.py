from __future__ import annotations

import re
import zlib
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

import pytest
from atlas_itest.browser import PageProblems, Screens
from atlas_itest.kit import until
from conftest import ATLAS, MEMBER, WORKER, Chat, Lab
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def in_folder(lab: Lab, ui: Ui, what: str, tools: list[str]) -> Chat:
    folder = lab.named("沙箱")
    lab.api(MEMBER).post(f"{ATLAS}/workspace/folders", {"path": folder})
    agent = lab.agent(what, WORKER, tools)
    page = ui(MEMBER, f"/?agent={agent.id}&dir={folder}")
    expect(page.get_by_role("button", name="选择智能体")).to_contain_text(agent.name)
    return Chat(page)


def read(lab: Lab, thread: str, path: str) -> bytes:
    return lab.api(MEMBER).raw(f"{ATLAS}/threads/{thread}/files/download", path=path)


@pytest.mark.case("SBX-P01")
def test_sbx_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = in_folder(lab, ui, "改文件", ["filesystem"])
    page = chat.page
    watch(page)
    chat.send(
        "用文件工具依次做这几步，每步一次调用：1. 写 a.txt，内容是「旧的合同」；"
        "2. 写 b.txt，内容是「乙」；3. 读 a.txt；4. 把 a.txt 里的「旧」改成「新」；"
        "5. 在文件里搜「新」；6. 删除 b.txt。最后只回复「完成」"
    )
    chat.wait_answered(limit_s=400)
    rows = chat.open_steps()
    assert rows.count() >= 6
    screens.take(page, "每一步")
    drawer = chat.files()
    expect(drawer.get_by_text("a.txt", exact=True)).to_be_visible()
    expect(drawer.get_by_text("b.txt", exact=True)).to_have_count(0)
    with page.context.expect_page() as opened:
        drawer.get_by_text("a.txt", exact=True).click()
    preview = opened.value
    expect(preview.locator("body")).to_contain_text("新的合同")
    screens.take(preview, "点开 a.txt")
    thread = chat.thread
    assert read(lab, thread, "a.txt").decode().strip() == "新的合同"
    assert set(lab.files(MEMBER, thread)) == {"a.txt"}
    (run,) = lab.runs(thread)
    assert run["status"] == "succeeded"
    assert run["step_count"] >= 4
    assert lab.events(run["uuid"], "file.written")
    assert lab.events(run["uuid"], "tool.failed") == []
    assert lab.events(run["uuid"], "file.deleted"), "删了文件，没有对应的事件"


@pytest.mark.case("SBX-P02")
def test_sbx_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = in_folder(lab, ui, "跑命令", ["bash"])
    page = chat.page
    watch(page)
    chat.send(
        "用命令工具分三次调用，依次执行这三条，不要合并："
        "echo 一号输出；sh -c 'exit 3'；sh -c 'echo 三号错误 >&2'。最后只回复「完成」"
    )
    chat.wait_answered(limit_s=400)
    expect(chat.answers.last).to_contain_text("完成")
    rows = chat.open_steps()
    expect(rows).to_have_count(3)
    for each in rows.all():
        each.click()
    details = page.locator("[class*='stepDetail']")
    expect(details).to_have_count(3)
    expect(details.nth(0)).to_contain_text("一号输出")
    expect(details.nth(1)).to_contain_text("3")
    expect(details.nth(2)).to_contain_text("三号错误")
    screens.take(page, "三条命令")
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    ran = lab.events(run["uuid"], "tool.completed", "tool.failed")
    assert [e["data"]["outcome"] for e in ran] == ["done"] * 3
    assert "exit code 3" in ran[1]["data"]["result"]
    assert lab.rows("SELECT 1 FROM tool_call WHERE run_uuid = %(r)s", r=run["uuid"]) == []
    boxes = lab.rows(
        "SELECT status FROM user_sandbox WHERE user_uuid = %(u)s AND template_code <> 'cli'",
        u=lab[MEMBER].id,
    )
    assert boxes == [{"status": "ready"}]


@pytest.mark.case("SBX-P03")
def test_sbx_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    table, picture = tmp_path / "销售明细.csv", tmp_path / "图片.png"
    table.write_text("月份,金额\n一月,10\n二月,20\n三月,15\n", encoding="utf-8")
    raw = zlib.compress(b"\x00" + b"\xff\x00\x00")

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return len(data).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")

    head = (1).to_bytes(4, "big") * 2 + bytes([8, 2, 0, 0, 0])
    picture.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    )
    chat = in_folder(lab, ui, "用附件", ["bash", "filesystem"])
    page = chat.page
    watch(page)
    page.locator("input[type='file']").first.set_input_files([str(table), str(picture)])
    expect(page.get_by_role("button", name=f"移除 {table.name}")).to_be_visible()
    chat.send(
        "用命令工具：先对两个附件分别执行 sha256sum；"
        "再把销售明细.csv 的金额加起来，写成 结果.csv，两行：第一行「合计」，第二行是数字。"
        "最后把两个 sha256 值原样回复给我"
    )
    expect(chat.mine).to_contain_text(table.name)
    chat.wait_answered(limit_s=400)
    screens.take(page, "用附件算")
    thread = chat.thread
    said = chat.answers.last.inner_text()
    for local in (table, picture):
        assert sha256(local.read_bytes()).hexdigest() in said, local.name
    kept = lab.files(MEMBER, thread)
    by_name = {p.split("/")[-1]: f for p, f in kept.items()}
    assert {table.name, picture.name, "结果.csv"} <= set(by_name)
    assert by_name[table.name]["size"] == table.stat().st_size
    assert by_name[picture.name]["size"] == picture.stat().st_size
    path = next(p for p in kept if p.endswith("结果.csv"))
    drawer = chat.files()
    drawer.get_by_role("button", name=re.compile(rf"下载 .*{re.escape('结果.csv')}")).click()
    assert "45" in read(lab, thread, path).decode()


@pytest.mark.case("SBX-P04")
def test_sbx_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = in_folder(lab, ui, "很多输出", ["bash", "filesystem"])
    page = chat.page
    watch(page)
    lab.api(MEMBER).call(
        "PUT",
        f"{ATLAS}/workspace/files",
        params={"path": f"{lab.named('沙箱')}/很多.py"},
        content=b"for i in range(200000):\n    print(str(i).zfill(9))\n",
    )
    chat.send(
        "用命令工具执行一次，命令一个字都不要改，不要重定向：python3 很多.py"
        "。不要读完整输出，最后只回复「完成」"
    )
    chat.wait_answered(limit_s=400)
    rows = chat.open_steps()
    rows.first.click()
    shown = page.locator("[class*='stepDetail']").first.inner_text()
    screens.take(page, "两兆输出")
    assert len(shown) < 200_000
    assert re.search("省略|截|完整|还有|truncated|共", shown), shown[-600:]
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    result = str(lab.events(run["uuid"], "tool.completed")[0]["data"])
    where = re.search(r"/data/[\w./一-鿿-]+", result)
    assert where, result[-500:]


@pytest.mark.case("SBX-P05")
def test_sbx_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = in_folder(lab, ui, "停命令", ["bash"])
    page = chat.page
    watch(page)
    chat.send(
        "用命令工具执行这一条，在前台等它跑完："
        "for i in $(seq 1 300); do echo $i >> log.txt; sleep 1; done"
    )
    thread_ready = re.compile(r"/chat/[0-9a-f-]{36}")
    page.wait_for_url(thread_ready)
    thread = chat.thread
    until(lambda: "log.txt" in lab.files(MEMBER, thread), 180, 2)
    page.wait_for_timeout(5000)
    chat.stop_button.click()
    expect(page.get_by_text("已取消", exact=True)).to_be_visible(timeout=10_000)
    screens.take(page, "停止以后")
    page.wait_for_timeout(5000)
    first = len(read(lab, thread, "log.txt").split())
    page.wait_for_timeout(10_000)
    assert len(read(lab, thread, "log.txt").split()) == first
    until(lambda: lab.runs(thread)[-1]["status"] == "cancelled", 15, 1)


@pytest.mark.case("SBX-P06")
def test_sbx_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("预览")
    folder = lab.named("网页")
    api = lab.api(MEMBER)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">'
        '<rect width="40" height="40"/></svg>'
    )
    html = "<html><body><h1>预览标题</h1><img id='p' src='pic.svg'></body></html>"
    for name, data in {"index.html": html, "pic.svg": svg}.items():
        api.call(
            "PUT",
            f"{ATLAS}/workspace/files",
            params={"path": f"{folder}/{name}"},
            content=data.encode(),
        )
    thread = lab.thread(MEMBER, agent, workspace_dir=folder)
    page = ui(MEMBER, f"/chat/{thread}")
    chat = Chat(page)
    drawer = chat.files()
    drawer.get_by_text("全部文件").click()
    with page.context.expect_page() as opened:
        drawer.get_by_text("index.html", exact=True).click()
    preview = opened.value
    frame = preview.frame_locator("iframe").first
    expect(frame.get_by_text("预览标题")).to_be_visible()
    until(lambda: frame.locator("#p").evaluate("e => e.complete && e.naturalWidth > 0"), 15, 1)
    screens.take(preview, "网页预览")
    issued = api.post(f"{ATLAS}/threads/{thread}/files/preview", {"path": "index.html"})
    assert issued["expires_at"]
    source = preview.locator("iframe").first.get_attribute("src") or ""
    assert source
    token = max(re.findall(r"[\w.-]{16,}", source.split("//", 1)[-1].split("/", 1)[1]), key=len)
    wrong = token[:-1] + ("a" if token[-1] != "a" else "b")
    refused = preview.request.get(urljoin(preview.url, source.replace(token, wrong)))
    assert refused.status in (401, 403, 404, 410)
