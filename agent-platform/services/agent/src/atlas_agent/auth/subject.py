"""AuthSubjectPolicy：权限类型只在这一处起作用（c4-model/agent/agents/code-agents-identity.html）。"""

from __future__ import annotations

from uuid import UUID

from ..db.models import Agent
from ..errors import Conflict

__all__ = ["AuthSubjectPolicy"]


class AuthSubjectPolicy:
    """这一轮按谁的权限判，会话的文件归谁。子 run 沿用父 run 记下的主体，不再判。"""

    @staticmethod
    def auth_uid_for(agent: Agent, requested: UUID | None) -> UUID | None:
        """这一轮按谁的权限判（数字员工设计 §7.1、§7.3）—— 权限类型只在这一处起作用。

        以人为权限：请求里的 auth-uid（人直接操作时就是发起人）。
        以 Agent 为权限：数字员工，与发起人无关；还没有数字员工时拒绝（不回退到发起人 ——
        回退会让「行为一致」悄悄失效）。
        """
        if not agent.acts_as_itself:
            return requested
        if agent.digital_employee_uid is None:
            raise Conflict(
                "这个智能体以 Agent 为权限，但还没有数字员工，暂时不能使用，请联系管理员",
                agent_id=str(agent.agent_uuid),
            )
        return agent.digital_employee_uid

    @classmethod
    def workspace_owner(cls, agent: Agent, creator: UUID) -> tuple[UUID, str]:
        """会话的文件归谁 → (文件主体, 种类 user | agent)。和 auth_uid_for 是同一条规则的两面：
        以人为权限是创建人，以数字员工为权限是数字员工（sandbox/design-workspace-subject.html 原理
        1）。

        建会话时调一次、存在会话上，之后不改：改了权限类型只影响新会话。
        """
        if not agent.acts_as_itself:
            return creator, "user"
        subject = cls.auth_uid_for(agent, None)  # 还没有数字员工时拒绝
        assert subject is not None
        return subject, "agent"
