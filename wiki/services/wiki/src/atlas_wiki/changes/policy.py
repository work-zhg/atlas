from __future__ import annotations

from pathlib import PurePosixPath

from ..content import Tree, extension_of
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..params import Limits
from ..repo import TreeEntry

__all__ = ["FilePolicy"]

_MAX_NAME = 200


class FilePolicy:
    @staticmethod
    def name(raw: str) -> str:
        name = " ".join(raw.split())
        if not name or name.startswith(".") or len(name) > _MAX_NAME:
            raise Invalid("FILE_NAME_INVALID", t("file.nameInvalid"))
        if any(c in '/\\:*?"<>|' or ord(c) < 32 for c in name):
            raise Invalid("FILE_NAME_INVALID", t("file.nameCharacters"))
        return name

    @classmethod
    def folder(cls, raw: str) -> str:
        return "/".join(cls.name(part) for part in PurePosixPath(raw.strip("/")).parts)

    @staticmethod
    def size(name: str, size: int, limits: Limits) -> None:
        if size > limits.file_bytes:
            most = limits.file_bytes // (1024 * 1024)
            raise Invalid("FILE_TOO_LARGE", t("file.tooLarge", name=name, most=most))

    @staticmethod
    def count(tree: Tree, added: int, limits: Limits) -> None:
        if len(tree.entries) + added > limits.files:
            raise Invalid("PROJECT_TOO_LARGE", t("file.tooMany", count=limits.files))

    @staticmethod
    def current(tree: Tree, path: str, expected: str) -> TreeEntry:
        entry = tree.find(path)
        if entry is None:
            raise NotFound("FILE_NOT_FOUND", t("file.missing"))
        if entry.blob_id != expected:
            name = PurePosixPath(path).name
            raise Conflict("FILE_STALE", t("file.changed", name=name), path=path)
        return entry

    @staticmethod
    def free(tree: Tree, path: str) -> None:
        if tree.find(path) is not None:
            name = PurePosixPath(path).name
            raise Conflict("FILE_EXISTS", t("file.nameTaken", name=name), path=path)

    @staticmethod
    def not_home(tree: Tree, entry: TreeEntry, refusal: str) -> None:
        if entry is tree.home():
            raise Conflict("HOME_FIXED", refusal)

    @staticmethod
    def same_type(path: str, name: str) -> None:
        if extension_of(path) != extension_of(name):
            raise Invalid(
                "FILE_TYPE_CHANGED", t("file.sameExtension", extension=extension_of(path))
            )
