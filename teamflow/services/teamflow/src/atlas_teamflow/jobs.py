from __future__ import annotations

from atlas_jobs import Job, JobContext, NoParams

from .collab.dispatcher import InstructionDispatcher
from .inbox.notifier import Notifier
from .teams.sync import AgentSync

__all__ = ["DispatchSweep", "Notify", "SyncAgents"]


class DispatchSweep(Job):
    type = "teamflow.dispatch_sweep"
    description = "扫描排着的指令、要取消的 run"

    def __init__(self, dispatcher: InstructionDispatcher) -> None:
        self._dispatcher = dispatcher

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._dispatcher.sweep()


class Notify(Job):
    type = "teamflow.notify"
    description = "按流程事件生成通知"

    def __init__(self, notifier: Notifier) -> None:
        self._notifier = notifier

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        while await self._notifier.run() >= self._notifier.batch:
            pass


class SyncAgents(Job):
    type = "teamflow.sync_agents"
    description = "把数字员工现在的名字、说明、能不能用同步到团队里"

    def __init__(self, agents: AgentSync) -> None:
        self._agents = agents

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._agents.run()
