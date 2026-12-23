"""智能体的领域事件（c4-model/agent/agents/code-agents-config.html · AgentArchived）。

★ 智能体领域只发事件，不认识会话：会话怎么跟着归档由会话领域自己定（ThreadService）。谁来听在
  组合根（deps.py）接上，在同一个事务里同步处理，失败整个归档回滚。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

__all__ = ["AgentArchived", "AgentArchivedListener"]


@dataclass(frozen=True)
class AgentArchived:
    agent_uuid: UUID
    #: 归档它的人；不经接口的内部调用为 None
    archived_by: UUID | None


class AgentArchivedListener(Protocol):
    async def on_agent_archived(self, event: AgentArchived) -> int:
        """返回跟着归档了几个会话（接口告诉用户）。"""
        ...
