"""数据权限的级别：只读 < 读写 < Owner；多来源取最高。"""

from __future__ import annotations

from collections.abc import Iterable
from enum import IntEnum
from typing import Any, Literal, cast

from ..errors import Invalid

__all__ = ["GrantLevel", "Level", "LevelName", "grant_level", "highest", "level_name"]

#: 授权能授的级别
type GrantLevel = Literal["READ", "WRITE", "OWNER"]
#: 有效级别：没有权限是 NONE
type LevelName = Literal["NONE", "READ", "WRITE", "OWNER"]


class Level(IntEnum):
    READ = 1
    WRITE = 2
    OWNER = 3

    @property
    def label(self) -> str:
        """审计里显示的。"""
        return {Level.READ: "只读", Level.WRITE: "读写", Level.OWNER: "Owner"}[self]

    @classmethod
    def parse(cls, value: Any) -> Level:
        if isinstance(value, int) and value in cls:
            return cls(value)
        level = cls.__members__.get(str(value or "").upper())
        if level is None:
            raise Invalid("LEVEL_INVALID", "权限级别只能是 READ / WRITE / OWNER")
        return level


def highest(hits: Iterable[Any]) -> int:
    """一批授权里最高的级别；一条都没有是 0。"""
    return max((a.level for a in hits), default=0)


def grant_level(level: int) -> GrantLevel:
    """一条授权的级别在接口里的写法。"""
    return cast(GrantLevel, Level(level).name)


def level_name(level: int | None) -> LevelName:
    """有效级别在接口里的写法；没有权限是 NONE。"""
    return grant_level(level) if level else "NONE"
