"""实例级别（c4-model/coderepo/code-access.html 的 InstanceLevel）。"""

from __future__ import annotations

from enum import IntEnum
from typing import Any

__all__ = ["LEVEL_TEXT", "InstanceLevel"]


class InstanceLevel(IntEnum):
    """对一个实例的有效级别 = max(单个实例, 全部实例)。

    只读   看成员、账号和项目
    读写   管账号、公钥和所有项目的成员
    Owner  还能换令牌、改设置、断开
    接入新实例要「全部实例」读写。
    """

    NONE = 0
    READ = 1
    WRITE = 2
    OWNER = 3

    @classmethod
    def parse(cls, value: Any) -> InstanceLevel:
        return cls.__members__.get(str(value or "NONE").upper(), cls.NONE)


LEVEL_TEXT = {
    InstanceLevel.NONE: "无",
    InstanceLevel.READ: "只读",
    InstanceLevel.WRITE: "读写",
    InstanceLevel.OWNER: "Owner",
}
