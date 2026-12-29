from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infra-platform/itest"))
from atlas_itest.words import Words

OURS = {
    "common.save": "保存",
    "project.new": "新建项目",
    "project.confirmDelete": "删除「{name}」？",
    "project.count": "{count} 个项目",
    "project.gone": "删除后无法恢复，<b>文件一并删除</b>",
    "doc.new": "新建项目",
    "size.unit": "{count}",
}
THEIRS = {
    "common.save": "Save",
    "project.new": "New project",
    "project.confirmDelete": "Delete “{name}”?",
    "project.count_one": "{count} project",
    "project.count_other": "{count} projects",
    "project.gone": "This can't be undone. <b>Files are deleted too.</b>",
    "doc.new": "Create a project",
    "size.unit": "{count}",
}


@pytest.fixture
def words(tmp_path: Path) -> Words:
    folder = tmp_path / "wiki/web/src/locales"
    folder.mkdir(parents=True)
    (folder / "zh-CN.json").write_text(json.dumps(OURS), encoding="utf-8")
    (folder / "en-US.json").write_text(json.dumps(THEIRS), encoding="utf-8")
    return Words("en-US", tmp_path)


def _finds(wanted: str | re.Pattern[str], text: str) -> bool:
    return wanted in text if isinstance(wanted, str) else bool(wanted.search(text))


def test_a_phrase_with_two_translations_matches_both(words: Words) -> None:
    wanted = words.looked_for("新建项目", exact=True)
    assert _finds(wanted, "New project")
    assert _finds(wanted, " Create a project ")
    assert not _finds(wanted, "New project template")


def test_names_typed_by_the_test_stay_as_they_are(words: Words) -> None:
    assert words.looked_for("周报助手") == "周报助手"
    assert _finds(words.looked_for("删除「周报」？"), "Delete “周报”?")


def test_singular_and_plural_are_both_accepted(words: Words) -> None:
    wanted = words.looked_for("1 个项目", exact=True)
    assert _finds(wanted, "1 project")
    assert _finds(words.looked_for("3 个项目", exact=True), "3 projects")


def test_half_a_sentence_finds_the_whole_one(words: Words) -> None:
    text = "This can't be undone. Files are deleted too."
    assert _finds(words.looked_for("文件一并删除"), text)
    assert words.looked_for("文件一并删除", exact=True) == "文件一并删除"


def test_patterns_keep_their_anchors_and_still_match_typed_text(words: Words) -> None:
    save = words.matched_by(re.compile(r"^保\s*存$"))
    assert _finds(save, "Save")
    assert not _finds(save, "Save as")
    assert _finds(words.matched_by(re.compile("新建|周报")), "周报")
    assert words.matched_by(re.compile(r"^\d+$")).pattern == r"^\d+$"


def test_chinese_left_on_an_english_page_is_reported(words: Words) -> None:
    assert words.left("Projects\n保存\n周报助手\n2 个项目\nSave") == ["2 个项目", "保存"]
