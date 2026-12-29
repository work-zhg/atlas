from __future__ import annotations

import hashlib
import random

import pytest
from atlas_coderepo.instances import HostWrite, WriteKind
from atlas_coderepo.instances.adapters.git_patch import git_patch
from git_apply import git_apply

NAMES = ["a.bin", "需求/订单 导出.md", 'q"uo\\te.txt', "tab\there"]


def _id(raw: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("size", [0, 1, 26, 27, 52, 53, 100_000])
def test_any_content_under_any_name(name: str, size: int) -> None:
    raw = random.Random(size).randbytes(size)
    patch = git_patch([HostWrite(WriteKind.CREATE, name, raw)])
    assert git_apply({"keep": b"k"}, patch) == {"keep": b"k", name: raw}


def test_several_kinds_of_change_at_once() -> None:
    files = {"改.md": b"old  \n", "删.md": b"gone", "旧.md": b"same", "搬.md": b"before", "x": b"x"}
    patch = git_patch(
        [
            HostWrite(WriteKind.UPDATE, "改.md", b"new  \r\n", _id(b"old  \n")),
            HostWrite(WriteKind.DELETE, "删.md", None, _id(b"gone")),
            HostWrite(WriteKind.RENAME, "目录/新.md", None, _id(b"same"), "旧.md"),
            HostWrite(WriteKind.RENAME, "搬走.md", b"after", _id(b"before"), "搬.md"),
        ]
    )
    assert git_apply(files, patch) == {
        "改.md": b"new  \r\n",
        "目录/新.md": b"same",
        "搬走.md": b"after",
        "x": b"x",
    }


def test_a_file_someone_else_changed_is_refused() -> None:
    patch = git_patch([HostWrite(WriteKind.UPDATE, "a", b"mine", _id(b"old"))])
    assert isinstance(git_apply({"a": b"theirs"}, patch), str)
