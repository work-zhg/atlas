"""AtlasSessions：调 Agent 平台的会话接口（c4-model/teamflow/code-collab.html）。

★ 请求头带的是当前出站身份（outbound.acting_as）：会话归发起人，人发的消息用作者；X-Caller-App 写
  teamflow，Agent 平台只接受建会话的应用来开新 run。
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ..agentplatform import AgentPlatform

__all__ = ["MCP_SERVICE", "AtlasSessions"]

#: TeamFlow 在 MCP 网关登记的平台服务（deploy/server/mcp-teamflow.yaml）：读表单、改表单两个工具
MCP_SERVICE = "teamflow"


class AtlasSessions:
    def __init__(self, atlas: AgentPlatform) -> None:
        self._atlas = atlas

    async def create_thread(self, agent_id: str, *, app_workspace: UUID, title: str) -> str:
        """工作目录 = 流程空间的应用工作空间。→ 会话编号。

        ★ 表单工具随会话带上，不要求在每个数字员工上配：配漏了它就填不了流程信息，而那个人往往
          不是发起流程的人。
        """
        return await self._atlas.create_thread(
            agent_id,
            title=title,
            app_workspace=app_workspace,
            platform_services=[MCP_SERVICE],
        )

    async def send(self, thread_id: str, content: list[dict[str, Any]], *, idem: str) -> str:
        """开一次 run → run 编号。上一次还没结束抛 RunBusy；同一个幂等键重发拿到同一个 run。"""
        return await self._atlas.create_run(thread_id, content, idempotency_key=idem)

    async def cancel(self, run_id: str) -> None:
        """已经结束的当取消成功。"""
        await self._atlas.cancel_run(run_id)
