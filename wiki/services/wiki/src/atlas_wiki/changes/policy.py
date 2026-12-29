from __future__ import annotations

from pathlib import PurePosixPath

from ..content import Tree, extension_of
from ..errors import Conflict, Invalid, NotFound
from ..params import Limits
from ..repo import TreeEntry

__all__ = ["FilePolicy"]

_MAX_NAME = 200


class FilePolicy:
    @staticmethod
    def name(raw: str) -> str:
        name = " ".join(raw.split())
        if not name or name.startswith(".") or len(name) > _MAX_NAME:
            raise Invalid("FILE_NAME_INVALID", "文件名不能为空、不能以点开头，最长 200 个字")
        if any(c in '/\\:*?"<>|' or ord(c) < 32 for c in name):
            raise Invalid("FILE_NAME_INVALID", '文件名不能包含 / \\ : * ? " < > |')
        return name

    @classmethod
    def folder(cls, raw: str) -> str:
        return "/".join(cls.name(part) for part in PurePosixPath(raw.strip("/")).parts)

    @staticmethod
    def size(name: str, size: int, limits: Limits) -> None:
        if size > limits.file_bytes:
            most = limits.file_bytes // (1024 * 1024)
            raise Invalid("FILE_TOO_LARGE", f"「{name}」超过 {most} MB，不能上传")

    @staticmethod
    def count(tree: Tree, added: int, limits: Limits) -> None:
        if len(tree.entries) + added > limits.files:
            raise Invalid("PROJECT_TOO_LARGE", f"一个项目最多 {limits.files} 个文件")

    @staticmethod
    def current(tree: Tree, path: str, expected: str) -> TreeEntry:
        entry = tree.find(path)
        if entry is None:
            raise NotFound("FILE_NOT_FOUND", "没有这个文件，可能已经改名或删除")
        if entry.blob_id != expected:
            name = PurePosixPath(path).name
            raise Conflict("FILE_STALE", f"「{name}」已更新，请重试", path=path)
        return entry

    @staticmethod
    def free(tree: Tree, path: str) -> None:
        if tree.find(path) is not None:
            name = PurePosixPath(path).name
            raise Conflict("FILE_EXISTS", f"已有同名文件「{name}」", path=path)

    @staticmethod
    def not_home(tree: Tree, entry: TreeEntry, action: str) -> None:
        if entry is tree.home():
            raise Conflict("HOME_FIXED", f"首页不能{action}")

    @staticmethod
    def same_type(path: str, name: str) -> None:
        if extension_of(path) != extension_of(name):
            raise Invalid("FILE_TYPE_CHANGED", f"新版本的扩展名必须是 .{extension_of(path)}")
