"""ActionPolicy：动作 → 要求，一处写全（c4-model/teamflow/code-access.html）。"""

from __future__ import annotations

from enum import Enum, auto
from typing import ClassVar

from atlas_ucclient import Level

__all__ = ["Action", "ActionPolicy"]


class Action(Enum):
    """入口会问的动作。流程里的执行、评审在这里只判读写。"""

    TEAM_CREATE = auto()
    TEAM_CONFIG = auto()
    FLOW_CONFIG = auto()
    PROCESS_RUN = auto()
    PROCESS_VIEW = auto()


class ActionPolicy:
    #: 动作 → (操作码, 最低团队级别)；新建团队时还没有团队，只判操作码
    _rules: ClassVar[dict[Action, tuple[str, Level | None]]] = {
        Action.TEAM_CREATE: ("team:create", None),
        Action.TEAM_CONFIG: ("team:config", Level.OWNER),
        Action.FLOW_CONFIG: ("flow:config", Level.OWNER),
        Action.PROCESS_RUN: ("process:run", Level.WRITE),
        Action.PROCESS_VIEW: ("process:view", Level.READ),
    }

    @classmethod
    def rule(cls, action: Action) -> tuple[str, Level | None]:
        return cls._rules[action]
