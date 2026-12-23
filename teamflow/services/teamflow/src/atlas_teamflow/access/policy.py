"""ActionPolicy、TeamLevel：动作 → 要求，一处写全（c4-model/teamflow/code-access.html）。"""

from __future__ import annotations

from enum import Enum, StrEnum, auto
from typing import ClassVar

__all__ = ["Action", "ActionPolicy", "TeamLevel"]


class TeamLevel(StrEnum):
    """团队级别（用户中心「团队」数据权限的级别），从低到高。"""

    NONE = "NONE"
    READ = "READ"
    WRITE = "WRITE"
    OWNER = "OWNER"

    @classmethod
    def parse(cls, value: str) -> TeamLevel:
        """用户中心回了不认识的级别，当没有权限。"""
        return cls(value) if value in cls._value2member_map_ else cls.NONE

    def at_least(self, need: TeamLevel) -> bool:
        order = list(TeamLevel)
        return order.index(self) >= order.index(need)

    @staticmethod
    def effective(single: TeamLevel, everywhere: TeamLevel) -> TeamLevel:
        """单条授权和「全部团队」编码级授权里高的那个。"""
        return single if single.at_least(everywhere) else everywhere


class Action(Enum):
    """入口会问的动作。流程里的执行、评审在这里只判读写。"""

    TEAM_CREATE = auto()
    TEAM_CONFIG = auto()
    FLOW_CONFIG = auto()
    PROCESS_RUN = auto()
    PROCESS_VIEW = auto()


class ActionPolicy:
    #: 动作 → (操作码, 最低团队级别)；新建团队时还没有团队，只判操作码
    _rules: ClassVar[dict[Action, tuple[str, TeamLevel | None]]] = {
        Action.TEAM_CREATE: ("team:create", None),
        Action.TEAM_CONFIG: ("team:config", TeamLevel.OWNER),
        Action.FLOW_CONFIG: ("flow:config", TeamLevel.OWNER),
        Action.PROCESS_RUN: ("process:run", TeamLevel.WRITE),
        Action.PROCESS_VIEW: ("process:view", TeamLevel.READ),
    }

    @classmethod
    def rule(cls, action: Action) -> tuple[str, TeamLevel | None]:
        return cls._rules[action]
