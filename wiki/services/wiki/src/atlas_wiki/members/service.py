from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from atlas_servicekit import Sessions
from atlas_ucclient import Grant
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Level, UserCenterGateway
from ..errors import NotFound
from ..i18n import t
from ..repo import RepoHost
from .model import GitMembers, InheritedRole, MemberRow, RoleSync, SyncIssue
from .repository import SyncRepository
from .sync import RoleSyncer

__all__ = ["MemberService"]

ISSUES = 100


class MemberService:
    def __init__(
        self, sessions: Sessions, uc: UserCenterGateway, host: RepoHost, syncer: RoleSyncer
    ) -> None:
        self._sessions = sessions
        self._uc = uc
        self._host = host
        self._syncer = syncer

    async def members(self, project: UUID) -> list[MemberRow]:
        return [
            MemberRow(g["id"], g["subject"], g["permission"], g["include_sub"])
            for g in await self._uc.grants(project)
        ]

    async def issues(self, project: UUID) -> list[SyncIssue]:
        async with self._sessions() as session:
            rows = await SyncRepository(session).unsynced(project, ISSUES)
        people = await self._uc.users([str(m.subject_uid) for m in rows])
        return [
            SyncIssue(
                m.subject_uid,
                people[uid]["name"] if (uid := str(m.subject_uid)) in people else uid,
                m.wanted is None,
                m.problem,
            )
            for m in rows
        ]

    async def in_git(self, project: UUID) -> GitMembers:
        at = await self._host.info(project)
        there = await self._host.members(project, inherited=True)
        roster = (await self._uc.rosters([project])).get(project, {})
        async with self._sessions() as session:
            sync = await SyncRepository(session).get(project)
        everyone = sync.level_for_everyone if sync is not None else Level.NONE
        ours = sync is not None and not sync.one_by_one
        above = {
            m.uid: m.level
            for m in there
            if m.uid is not None
            and m.inherited
            and m.level > max(roster.get(m.uid, Level.NONE), everyone)
        }
        people = await self._uc.users([str(uid) for uid in above])
        return GitMembers(
            at.rules_url,
            [m for m in there if m.uid is None and not (ours and m.inherited)],
            [
                InheritedRole(uid, people[str(uid)]["name"], level)
                for uid, level in above.items()
                if str(uid) in people
            ],
        )

    async def drop_unlinked(self, project: UUID, username: str) -> None:
        await self._host.drop_unlinked(project, username)

    async def add(self, project: UUID, grants: Sequence[Grant], *, operator: str) -> None:
        await self._uc.write_grants(project, grants, operator=operator)

    async def _known(self, project: UUID, grant_id: str) -> None:
        if all(m.grant_id != grant_id for m in await self.members(project)):
            raise NotFound("MEMBER_NOT_FOUND", t("member.grantMissing"))

    async def change(self, project: UUID, grant_id: str, level: Level, *, operator: str) -> None:
        await self._known(project, grant_id)
        await self._uc.change_grant(grant_id, level, operator=operator)

    async def remove(self, project: UUID, grant_id: str, *, operator: str) -> None:
        await self._known(project, grant_id)
        await self._uc.revoke(grant_id, operator=operator)

    @staticmethod
    def track(
        session: AsyncSession, project: UUID, everyone: bool, *, one_by_one: bool = False
    ) -> None:
        session.add(RoleSync(project_uuid=project, everyone_wanted=everyone, one_by_one=one_by_one))

    @staticmethod
    async def open_to_everyone(session: AsyncSession, project: UUID, on: bool) -> None:
        sync = await SyncRepository(session).get(project)
        if sync is not None:
            sync.everyone_wanted = on

    async def sync(self, project: UUID) -> None:
        await self._syncer.run(project)

    async def compare_with_git(self, project: UUID) -> None:
        await self._syncer.check(project)

    async def admit(self, project: UUID, uid: UUID, *, visitor: bool) -> None:
        await self._syncer.admit(project, uid, visitor=visitor)

    @staticmethod
    async def forget(session: AsyncSession, project: UUID) -> None:
        await SyncRepository(session).forget(project)
