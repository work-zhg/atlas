from __future__ import annotations

from collections.abc import Iterable
from enum import IntEnum
from typing import Any, Literal, cast

from ..errors import Invalid
from ..i18n import t

__all__ = ["GrantLevel", "Level", "LevelName", "grant_level", "highest", "level_name"]

type GrantLevel = Literal["READ", "WRITE", "OWNER"]
type LevelName = Literal["NONE", "READ", "WRITE", "OWNER"]


class Level(IntEnum):
    READ = 1
    WRITE = 2
    OWNER = 3

    @property
    def label(self) -> str:
        return {Level.READ: t("level.read"), Level.WRITE: t("level.write"), Level.OWNER: "Owner"}[
            self
        ]

    @classmethod
    def parse(cls, value: Any) -> Level:
        if isinstance(value, int) and value in cls:
            return cls(value)
        level = cls.__members__.get(str(value or "").upper())
        if level is None:
            raise Invalid("LEVEL_INVALID", t("level.invalid"))
        return level


def highest(hits: Iterable[Any]) -> int:
    return max((a.level for a in hits), default=0)


def grant_level(level: int) -> GrantLevel:
    return cast(GrantLevel, Level(level).name)


def level_name(level: int | None) -> LevelName:
    return grant_level(level) if level else "NONE"
