from __future__ import annotations

from atlas_jobs import Job, JobContext, NoParams

from .collab.dispatcher import InstructionDispatcher
from .i18n import t
from .inbox.notifier import Notifier
from .teams.sync import AgentSync

__all__ = ["DispatchSweep", "Notify", "SyncAgents"]


class DispatchSweep(Job):
    type = "teamflow.dispatch_sweep"
    description = t("job.dispatch")

    def __init__(self, dispatcher: InstructionDispatcher) -> None:
        self._dispatcher = dispatcher

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._dispatcher.sweep()


class Notify(Job):
    type = "teamflow.notify"
    description = t("job.notify")

    def __init__(self, notifier: Notifier) -> None:
        self._notifier = notifier

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        while await self._notifier.run() >= self._notifier.batch:
            pass


class SyncAgents(Job):
    type = "teamflow.sync_agents"
    description = t("job.syncAgents")

    def __init__(self, agents: AgentSync) -> None:
        self._agents = agents

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._agents.run()
