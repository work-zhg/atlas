from __future__ import annotations

from atlas_gitdoc import (
    CommitMessage,
    FileChange,
    FileEdit,
    RevertPlanner,
    merge,
    touched_by,
)

OLD = "# 导出\n上限\n5 万行\n说明\n".encode()
NEW = OLD.replace(b"5 ", b"10 ")
WITH_EXAMPLE = NEW + "示例\n".encode()


def test_merge_keeps_both_sides() -> None:
    assert merge(NEW, WITH_EXAMPLE, OLD) == OLD + "示例\n".encode()
    assert merge(b"a\nb\nc\n", b"A\nb\nc\n", b"a\nB\nc\n") == b"A\nB\nc\n"
    assert merge(b"a\nb\n", b"x\nb\n", b"x\nB\n") == b"x\nB\n"
    assert merge(b"a\nb\n", b"a\n1\nb\n", b"a\nB\n") == b"a\n1\nB\n"


def test_merge_refuses_the_same_line_and_binary() -> None:
    assert merge(b"a\nb\n", b"a\nx\n", b"a\ny\n") is None
    assert merge(b"a\nb\n", b"a\n1\nb\n", b"a\n2\nb\n") is None
    assert merge(b"a\x00\nb\n", b"a\x00\nb\nc\n", b"z\x00\nb\n") is None
    assert merge(b"a\x00", b"a\x00", b"z\x00") == b"z\x00"


def test_touched_by_names_only_those_on_the_same_lines() -> None:
    first = WITH_EXAMPLE
    second = ("前言\n".encode()) + first
    third = second.replace(b"10 ", b"8 ")
    fourth = third + b"x\n"
    fifth = fourth.replace(b"8 ", b"9 ")
    assert touched_by(OLD, NEW, [first, second, third, fourth, fifth]) == [2, 4]
    assert touched_by(b"\x001", b"\x002", [b"\x003", b"\x004"]) == [0, 1]


def test_revert_a_modification() -> None:
    change = FileChange("a.md", "a.md", OLD, NEW)
    assert RevertPlanner.plan([change], {"a.md": WITH_EXAMPLE}).edits == [
        FileEdit("a.md", OLD + "示例\n".encode())
    ]
    assert RevertPlanner.plan([change], {"b.md": NEW}, {"a.md": "b.md"}).edits == [
        FileEdit("b.md", OLD)
    ]
    assert RevertPlanner.plan([change], {"a.md": NEW.replace(b"10", b"8")}).blocked == ["a.md"]
    assert RevertPlanner.plan([change], {}).blocked == ["a.md"]


def test_revert_add_and_delete() -> None:
    added = FileChange("a.md", None, None, b"1")
    assert RevertPlanner.plan([added], {"a.md": b"1"}).edits == [FileEdit("a.md")]
    assert RevertPlanner.plan([added], {}).edits == []
    assert RevertPlanner.plan([added], {"a.md": b"2"}).blocked == ["a.md"]
    gone = FileChange(None, "a.md", b"1", None)
    assert RevertPlanner.plan([gone], {}).edits == [FileEdit("a.md", b"1")]
    assert RevertPlanner.plan([gone], {"a.md": b"1"}).edits == []
    assert RevertPlanner.plan([gone], {"a.md": b"2"}).blocked == ["a.md"]


def test_revert_a_rename_keeps_later_content() -> None:
    renamed = FileChange("b.md", "a.md", b"1", b"1")
    assert RevertPlanner.plan([renamed], {"b.md": b"2"}).edits == [FileEdit("a.md", None, "b.md")]
    assert RevertPlanner.plan([renamed], {"c.md": b"1"}, {"b.md": "c.md"}).blocked == ["b.md"]
    assert RevertPlanner.plan([renamed], {"b.md": b"1", "a.md": b"9"}).blocked == ["a.md"]


def test_one_blocked_file_stops_the_whole_revert() -> None:
    plan = RevertPlanner.plan(
        [FileChange("a.md", "a.md", b"1\n", b"2\n"), FileChange("b.md", "b.md", b"1\n", b"2\n")],
        {"a.md": b"2\n", "b.md": b"3\n"},
    )
    assert plan.edits == []
    assert plan.blocked == ["b.md"]


def test_commit_message_round_trip() -> None:
    message = CommitMessage("将上限改为 10 万行", "通用助手", "导出评审纪要 12-28.docx")
    text = message.render()
    assert text == ("将上限改为 10 万行\n\nEdited-By: 通用助手\nSource: 导出评审纪要 12-28.docx\n")
    assert CommitMessage.parse(text) == message
    assert CommitMessage.parse("fix\n\n说明\n") == CommitMessage("fix")
    assert CommitMessage("a\nEdited-By: 冒充").render() == "a Edited-By: 冒充\n"
