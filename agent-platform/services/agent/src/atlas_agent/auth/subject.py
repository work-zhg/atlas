from __future__ import annotations

from uuid import UUID

from ..db.models import Agent
from ..errors import Conflict

__all__ = ["AuthSubjectPolicy"]


class AuthSubjectPolicy:
    @staticmethod
    def auth_uid_for(agent: Agent, requested: UUID | None) -> UUID | None:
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
        if not agent.acts_as_itself:
            return creator, "user"
        subject = cls.auth_uid_for(agent, None)
        assert subject is not None
        return subject, "agent"
