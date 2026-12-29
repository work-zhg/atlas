from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import LIMITS, World
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from wikiskill.git import Git
from wikiskill.workcopy import Pushed, WorkCopy

EXPORT = "产品/订单导出.md"
SKILL = Path(__file__).resolve().parents[1]


def book(*, chart: bool = True, note: bool = True, rows: int = 3) -> bytes:
    made = Workbook()
    sheet = made.active
    assert sheet is not None
    for n in range(1, rows + 1):
        sheet.append([f"第 {n} 月", n * 10])
    if chart:
        bars = BarChart()
        bars.add_data(Reference(sheet, min_col=2, min_row=1, max_row=rows))
        sheet.add_chart(bars, "E2")
    if note:
        sheet["A1"].comment = Comment("核对过", "同事")
    out = io.BytesIO()
    made.save(out)
    return out.getvalue()


def test_saves_one_commit_signed_by_the_person_who_asked(world: World) -> None:
    work = world.open(EXPORT)
    assert (work.at / EXPORT).read_text() == LIMITS and "共 2 个文件" in world.said
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    said = world.save(EXPORT, message="将上限改为 10 万行", source="评审纪要.docx")
    assert "修改 产品/订单导出.md（增加 1 行，减少 1 行）" in said
    assert f"提交号：{world.tip}" in said and "/wiki-ui/" not in said
    assert "10 万行" in world.read(EXPORT) and world.commits() == 2
    assert world.message() == (
        "林晓 <linxiao@example.com>\n将上限改为 10 万行\n\n"
        "Edited-By: 通用助手\nSource: 评审纪要.docx\nConversation: talk-1"
    )
    assert "没有要提交的改动" in world.save()


def test_only_the_referenced_files_are_committed(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS + "\n补充\n")
    (work.at / "README.md").write_text("# 顺手改的\n")
    (work.at / "产品/~$订单导出.docx").write_text("锁")
    said = world.save(EXPORT)
    assert "- 修改 README.md" in said and "~$订单导出.docx" in said.split("没有提交")[1]
    assert world.read("README.md") == "# 订单后台" and len(world.files()) == 2
    assert (work.at / "README.md").read_text() == "# 顺手改的\n"
    assert "引用范围内没有改动" in world.save(EXPORT)
    assert "不在这个项目里" in world.save("../别处.md")


def test_a_referenced_folder_takes_everything_inside_and_nothing_else(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS + "\n补充\n")
    (work.at / "产品/新功能.md").write_text("# 新功能\n")
    (work.at / "产品说明.md").write_text("# 别的\n")
    said = world.save("产品/")
    assert "- 新建 产品/新功能.md" in said and "产品说明.md" in said.split("没有提交")[1]
    assert set(world.files()) == {"README.md", EXPORT, "产品/新功能.md"}


def test_a_commit_outside_any_conversation_names_none(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_THREAD_ID")
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS + "\n补充\n")
    world.save()
    assert "Conversation" not in world.message()


def test_temporary_and_converted_files_never_go_in(world: World) -> None:
    work = world.open()
    (work.at / "登记表.xlsx").write_bytes(book())
    (work.at / "登记表.pdf").write_bytes(b"%PDF-1.7")
    (work.at / "说明.pdf").write_bytes(b"%PDF-1.7")
    (work.at / "草稿.tmp").write_text("x")
    world.save()
    assert {"登记表.xlsx", "说明.pdf"} == set(world.files()) - {"README.md", EXPORT}


def test_other_files_changed_meanwhile_are_kept(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    world.push({"README.md": "# 订单后台\n\n新的介绍\n", "客服.md": "话术\n"}, "同事")
    assert "已保存" in world.save(EXPORT)
    assert "新的介绍" in world.read("README.md") and "10 万" in world.read(EXPORT)
    assert (work.at / "客服.md").read_text() == "话术\n"


def test_different_lines_of_one_file_merge(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    world.push({EXPORT: LIMITS + "\n示例：12 月\n"}, "补充示例")
    said = world.save(EXPORT)
    assert "两边的改动都保留了" in said
    assert "10 万" in world.read(EXPORT) and "示例" in world.read(EXPORT)
    assert "示例" in (work.at / EXPORT).read_text()


def test_the_same_line_is_handed_back_on_the_latest_text(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    (work.at / "README.md").write_text("# 新首页\n")
    world.push({EXPORT: LIMITS.replace("5 万", "8 万")}, "同事改成 8 万")
    said = world.save()
    assert "没有保存" in said and "+上限 8 万行" in said and "8 万" in world.read(EXPORT)
    latest = (work.at / EXPORT).read_text()
    assert "8 万" in latest and (work.at / "README.md").read_text() == "# 新首页\n"
    (work.at / EXPORT).write_text(latest.replace("8 万", "10 万"))
    assert "已保存" in world.save()
    assert "10 万" in world.read(EXPORT) and world.read("README.md") == "# 新首页"


def test_stops_after_losing_three_times(world: World) -> None:
    work = world.open()
    for n in range(3):
        (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
        world.push({EXPORT: LIMITS.replace("5 万", f"{n + 6} 万")}, f"第 {n} 次")
        said = world.save()
        assert ("正在被频繁修改" in said) is (n == 2)
    assert "8 万" in world.read(EXPORT)


def test_a_push_that_loses_the_race_is_repeated(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    push, left = WorkCopy.push, [1]

    def raced(self: WorkCopy, commit: str) -> Pushed:
        if left:
            left.pop()
            world.push({"退款.md": "流程\n"}, "抢先")
        return push(self, commit)

    monkeypatch.setattr(WorkCopy, "push", raced)
    assert "已保存" in world.save(EXPORT)
    assert "10 万" in world.read(EXPORT) and world.read("退款.md") == "流程"
    assert world.commits() == 3


@pytest.mark.parametrize("arrived", [True, False])
def test_running_again_after_the_network_broke(
    world: World, monkeypatch: pytest.MonkeyPatch, arrived: bool
) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    world.push({"README.md": "# 改过\n"}, "同事")
    push = WorkCopy.push

    def broken(self: WorkCopy, commit: str) -> Pushed:
        if arrived:
            push(self, commit)
        return Pushed.UNKNOWN

    with monkeypatch.context() as patched:
        patched.setattr(WorkCopy, "push", broken)
        assert "不确定有没有保存成功" in world.save(EXPORT)
    if arrived:
        world.push({"客服.md": "话术\n"}, "又一位")
    said = world.save(EXPORT)
    assert "已保存" in said and "修改 产品/订单导出.md" in said
    assert world.read("README.md") == "# 改过" and "10 万" in world.read(EXPORT)
    assert world.commits() == (4 if arrived else 3)
    assert "没有要提交的改动" in world.save(EXPORT)
    assert (work.at / "README.md").read_text() == "# 改过\n"


def test_a_refused_push_says_why(world: World) -> None:
    hook = world.remote / "hooks/pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho 只读成员不能推送 >&2\nexit 1\n")
    hook.chmod(0o755)
    work = world.open()
    (work.at / EXPORT).write_text("改了\n")
    said = world.save()
    assert "仓库拒绝了这次推送" in said and "只读成员不能推送" in said
    assert (work.at / EXPORT).read_text() == "改了\n" and world.commits() == 1


def test_renames_and_deletes_carry_the_links(world: World) -> None:
    world.push(
        {
            "README.md": "看[导出](产品/订单导出.md)和[旧规则](旧.md)\n",
            "旧.md": "旧\n",
            "产品/退款.md": "见[导出](订单导出.md#上限)\n",
            EXPORT: LIMITS + "\n[首页](../README.md)\n",
        },
        "互相链接",
    )
    work = world.open()
    (work.at / "规则").mkdir()
    (work.at / EXPORT).rename(work.at / "规则/导出.md")
    (work.at / "旧.md").unlink()
    said = world.save(EXPORT, "旧.md")
    assert "产品/订单导出.md 改名为 规则/导出.md" in said and "删除 旧.md" in said
    assert "更新了指向改名或删除文件的链接" in said
    assert world.read("README.md") == "看[导出](规则/导出.md)和旧规则"
    assert world.read("产品/退款.md") == "见[导出](../规则/导出.md#上限)"
    assert (work.at / "README.md").read_text() == "看[导出](规则/导出.md)和旧规则\n"


def test_moving_a_folder_keeps_links_between_its_files(world: World) -> None:
    world.push(
        {"甲/一.md": "[二](二.md) [首页](../README.md)\n", "甲/二.md": "[一](一.md)\n"}, "甲"
    )
    work = world.open()
    (work.at / "乙/丙").mkdir(parents=True)
    for name in ("一.md", "二.md"):
        (work.at / "甲" / name).rename(work.at / "乙/丙" / name)
    world.save()
    assert world.read("乙/丙/一.md") == "[二](二.md) [首页](../../README.md)"
    assert world.read("乙/丙/二.md") == "[一](一.md)"


def test_edits_follow_a_file_someone_renamed(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text(LIMITS.replace("5 万", "10 万"))
    world.push({EXPORT: None, "产品/导出.md": LIMITS}, "改名")
    assert "已保存" in world.save(EXPORT)
    assert "10 万" in world.read("产品/导出.md") and EXPORT not in world.files()


def test_a_file_someone_deleted_is_not_brought_back(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text("改了\n")
    world.push({EXPORT: None}, "删除")
    said = world.save(EXPORT)
    assert "别人刚删除了这个文件" in said and not (work.at / EXPORT).exists()


def test_office_files_must_not_lose_parts(world: World) -> None:
    world.push({"登记表.xlsx": book()}, "登记表")
    work = world.open()
    (work.at / "登记表.xlsx").write_bytes(book(chart=False, note=False, rows=4))
    said = world.save()
    assert "图表从 1 个变成 0 个" in said and "批注从 1 条变成 0 条" in said
    assert world.commits() == 2
    assert "已保存" in world.save(allow_loss=True)


def test_office_files_must_open(world: World) -> None:
    world.push({"登记表.xlsx": book()}, "登记表")
    work = world.open()
    (work.at / "登记表.xlsx").write_bytes(book()[:-40])
    assert "打不开了" in world.save()
    world.open(discard=True)
    load_workbook(work.at / "登记表.xlsx")


def test_two_people_in_one_workbook_take_turns(world: World) -> None:
    world.push({"登记表.xlsx": book()}, "登记表")
    work = world.open()
    (work.at / "登记表.xlsx").write_bytes(book(rows=5))
    latest = book(rows=4)
    world.push({"登记表.xlsx": latest}, "同事")
    assert "别人刚改了同一处内容" in world.save()
    assert (work.at / "登记表.xlsx").read_bytes() == latest


def test_a_folder_is_a_valid_place_to_work_in(world: World) -> None:
    world.open("产品/", "没有的/")
    assert "没有「产品/」" not in world.said and "没有「没有的/」" in world.said


def test_opening_again_never_drops_unsaved_work(world: World) -> None:
    work = world.open()
    (work.at / EXPORT).write_text("没保存\n")
    world.push({"README.md": "# 新\n"}, "同事")
    world.open("没有的.md", "别处/README.md")
    assert "还没保存的改动" in world.said and "修改 产品/订单导出.md" in world.said
    assert "没有「没有的.md」" in world.said and "名称相同的有：README.md" in world.said
    assert (work.at / "README.md").read_text() == "# 订单后台\n"
    world.open(discard=True)
    assert (work.at / EXPORT).read_text() == LIMITS
    assert (work.at / "README.md").read_text() == "# 新\n"


def test_each_conversation_has_its_own_folder(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = world.open()
    monkeypatch.setenv("ATLAS_THREAD_ID", "talk-2")
    second = world.open()
    (first.at / EXPORT).write_text("第一段对话\n")
    assert (second.at / EXPORT).read_text() == LIMITS


def test_large_files_need_git_lfs(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    pointer = f"version https://git-lfs.github.com/spec/v1\noid sha256:{'a' * 64}\nsize 9\n"
    world.push({".gitattributes": "*.docx filter=lfs -text\n", "手册.docx": pointer}, "大文件")
    monkeypatch.setattr(WorkCopy, "has_lfs", property(lambda _: False))
    work = world.open()
    assert "1 个大文件" in world.said
    (work.at / "手册.docx").write_bytes(b"PK")
    assert "没有安装 Git LFS" in world.save()


def test_no_access_is_told_plainly(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.open()
    told = b"fatal: unable to access 'https://git.example.com/a.git/': error: 403"
    monkeypatch.setattr(
        Git, "call", lambda *_, **__: subprocess.CompletedProcess([], 128, b"", told)
    )
    assert "没有这个项目的权限" in world.save()


def test_the_packed_skill_runs_on_its_own(world: World, tmp_path: Path) -> None:
    out = tmp_path / "wiki"
    subprocess.run([sys.executable, SKILL / "pack.py", out], check=True, capture_output=True)
    assert (out / "SKILL.md").is_file() and (out / "scripts/atlas_gitdoc/links.py").is_file()
    env = {**os.environ, "ATLAS_AGENT_NAME": "文档助手"}
    env.pop("PYTHONPATH", None)

    def script(name: str, *args: str, at: Path = tmp_path) -> str:
        command = [sys.executable, "-S", str(out / "scripts" / name), *args]
        done = subprocess.run(command, cwd=at, env=env, capture_output=True)
        return done.stdout.decode() + done.stderr.decode()

    who = ["--project", "p9", "--author", "林晓 <linxiao@example.com>"]
    said = script("open.py", f"file://{world.remote}", "main", *who)
    at = Path(said.split("目录：")[1].splitlines()[0])
    (at / EXPORT).write_text("脚本改的\n")
    assert "已保存" in script("save.py", "--message", "脚本", "--only", EXPORT, at=at)
    assert "Edited-By: 文档助手" in world.message()
    assert "已保存" in script("revert.py", world.tip, at=at / "产品")
    assert world.read(EXPORT) == LIMITS.strip()
    assert not list(out.rglob("__pycache__"))
    assert "不是用 open.py 打开的项目" in script("save.py", "--message", "x")
    state = json.loads((at / ".git/atlas-wiki.json").read_text())
    assert state["pending"] is None and state["project"] == "p9"


def test_formulas_get_fresh_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from wikiskill.recalc import Recalc, Recalculated

    made = Workbook()
    sheet = made.active
    assert sheet is not None
    sheet["A1"], sheet["A2"], sheet["A3"] = 40, 46, "=SUM(A1:A2)"
    at = tmp_path / "表.xlsx"
    made.save(at)

    def computed(data: bytes) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as pack, zipfile.ZipFile(out, "w") as done:
            for name in pack.namelist():
                raw = pack.read(name)
                done.writestr(name, raw.replace(b"</f></c>", b"</f><v>86</v></c>"))
        return out.getvalue()

    monkeypatch.setattr(Recalc, "_computed", staticmethod(lambda _: None))
    assert Recalc.run(at) is Recalculated.FAILED
    monkeypatch.setattr(Recalc, "_computed", staticmethod(computed))
    assert [Recalc.run(at), Recalc.run(at)] == [Recalculated.FRESH, Recalculated.SAME]
    assert load_workbook(at, data_only=True).active["A3"].value == 86  # type: ignore[index]
    assert load_workbook(at).active["A3"].value == "=SUM(A1:A2)"  # type: ignore[index]
