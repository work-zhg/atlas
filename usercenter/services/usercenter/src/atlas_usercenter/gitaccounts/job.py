from __future__ import annotations

from atlas_jobs import Job, JobContext, NoParams

from .sync import GitAccountSync

__all__ = ["SYNC_EVERY_S", "GitAccountJob"]

SYNC_EVERY_S = 5.0


class GitAccountJob(Job):
    type = "usercenter.git_accounts"
    description = "给新用户开通 Git 账号，停用、重新启用的跟着停用、恢复"

    def __init__(self, sync: GitAccountSync) -> None:
        self._sync = sync

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._sync.run_once()
