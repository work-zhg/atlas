from __future__ import annotations

import pytest
from conftest import LIMITS, World

EXPORT = "产品/订单导出.md"


def test_only_that_change_is_undone(world: World) -> None:
    second = world.push({EXPORT: LIMITS.replace("5 万", "10 万")}, "上限改为 10 万行")
    world.push({EXPORT: LIMITS.replace("5 万", "10 万") + "\n示例\n"}, "补充示例")
    work = world.open()
    assert "已保存" in world.revert(second[:10])
    assert "5 万" in world.read(EXPORT) and "示例" in world.read(EXPORT)
    title, _, trailers = world.message().split("\n", 3)[1:]
    assert title == "撤销：上限改为 10 万行"
    assert trailers == f"Edited-By: 通用助手\nConversation: talk-1\nReverts: {second}"
    assert "已经恢复" in world.revert(second)
    world.revert(world.tip)
    assert "恢复：上限改为 10 万行" in world.message()
    assert "10 万" in (work.at / EXPORT).read_text()


def test_the_title_is_in_the_language_of_the_person(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    second = world.push({EXPORT: LIMITS.replace("5 万", "10 万")}, "Raise the limit")
    world.open()
    monkeypatch.setenv("ATLAS_LOCALE", "en-US")
    world.revert(second)
    assert "Undo: Raise the limit" in world.message()
    monkeypatch.setenv("ATLAS_LOCALE", "zh-CN")
    world.revert(world.tip)
    assert "恢复：Raise the limit" in world.message()


def test_later_edits_of_the_same_lines_block_it(world: World) -> None:
    second = world.push({EXPORT: LIMITS.replace("5 万", "10 万")}, "改为 10 万")
    world.push({EXPORT: LIMITS.replace("5 万", "10 万") + "\n示例\n"}, "补充示例")
    world.push({EXPORT: LIMITS.replace("5 万", "20 万") + "\n示例\n"}, "改为 20 万")
    world.open()
    said = world.revert(second)
    assert "请先撤销后续修改" in said and "改为 20 万" in said and "补充示例" not in said
    assert "20 万" in world.read(EXPORT)


def test_a_rename_is_undone_with_its_links(world: World) -> None:
    world.push({"README.md": "[导出](产品/订单导出.md)\n"}, "链接")
    work = world.open()
    (work.at / EXPORT).rename(work.at / "产品/导出.md")
    world.save(message="改名")
    renamed = world.tip
    world.push({"产品/导出.md": LIMITS + "\n新内容\n"}, "改名以后又改")
    world.open()
    assert "已保存" in world.revert(renamed)
    assert "新内容" in world.read(EXPORT) and "产品/导出.md" not in world.files()
    assert world.read("README.md") == "[导出](产品/订单导出.md)"


def test_binary_files_come_back_whole(world: World) -> None:
    world.push({"图.png": b"\x89PNG\0one"}, "图")
    second = world.push({"图.png": b"\x89PNG\0two"}, "换图")
    work = world.open()
    assert "已保存" in world.revert(second)
    assert (work.at / "图.png").read_bytes() == b"\x89PNG\0one"
    third = world.push({"图.png": b"\x89PNG\0three"}, "再换")
    world.push({"图.png": b"\x89PNG\0four"}, "又换")
    world.open()
    assert "又换" in world.revert(third)


def test_what_cannot_be_undone_is_told(world: World) -> None:
    work = world.open()
    assert "第一次提交" in world.revert(world.tip)
    assert "没有「abc123」这次提交" in world.revert("abc123")
    (work.at / EXPORT).write_text("没保存\n")
    assert "还没保存的改动" in world.revert(world.tip)
