from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import Sessions
from atlas_ucclient import GrantLevel
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Level, UserCenterGateway
from ..errors import Conflict, WikiError
from ..i18n import t
from ..locks import Locks
from ..repo import RepoHost
from .model import RoleSync, SyncedMember
from .repository import SyncRepository

__all__ = ["RoleSyncer"]

logger = logging.getLogger(__name__)

RETRY_AFTER = timedelta(minutes=1)
_WAIT_S = 5.0


def _code(level: Level) -> GrantLevel | None:
    code = level.code
    return None if code == "NONE" else code


class RoleSyncer:
    def __init__(
        self, sessions: Sessions, uc: UserCenterGateway, host: RepoHost, locks: Locks
    ) -> None:
        self._sessions = sessions
        self._uc = uc
        self._host = host
        self._locks = locks

    async def run(self, project: UUID, roster: Mapping[UUID, Level] | None = None) -> None:
        async with self._locks.hold("members", project, wait_s=_WAIT_S) as held:
            if not held:
                await self._compare_soon(project)
                return
            if roster is None:
                roster = (await self._uc.rosters([project])).get(project)
            async with self._sessions() as session:
                rows = SyncRepository(session)
                sync = await rows.get(project)
                if sync is None:
                    return
                known = await rows.members(project)
                if roster is not None:
                    visitors = await self._visitors(sync, known, roster)
                    self._want(session, project, known, roster, visitors)
                    sync.compared_at = utcnow()
                    await session.commit()
                await self._push(session, sync, known)

    async def _visitors(
        self, sync: RoleSync, known: Mapping[UUID, SyncedMember], roster: Mapping[UUID, Level]
    ) -> set[UUID]:
        if not sync.one_by_one or not sync.everyone_wanted:
            return set()
        found = [str(uid) for uid, m in known.items() if m.visitor and uid not in roster]
        if not found:
            return set()
        people = await self._uc.users(found)
        return {UUID(uid) for uid, p in people.items() if p["status"] == "active"}

    async def _compare_soon(self, project: UUID) -> None:
        async with self._sessions() as session:
            sync = await SyncRepository(session).get(project)
            if sync is not None:
                sync.compared_at = None
            await session.commit()

    @staticmethod
    def _want(
        session: AsyncSession,
        project: UUID,
        known: dict[UUID, SyncedMember],
        roster: Mapping[UUID, Level],
        visitors: Collection[UUID],
    ) -> None:
        for uid, level in roster.items():
            member = known.get(uid)
            if member is None:
                member = known[uid] = SyncedMember(project_uuid=project, subject_uid=uid)
                session.add(member)
            member.wanted = _code(level)
        for uid, member in known.items():
            if uid not in roster:
                member.wanted = "READ" if uid in visitors else None

    async def _push(
        self, session: AsyncSession, sync: RoleSync, known: Mapping[UUID, SyncedMember]
    ) -> None:
        if sync.one_by_one:
            sync.everyone_applied = sync.everyone_wanted
        elif sync.everyone_wanted != sync.everyone_applied:
            try:
                await self._host.share_with_everyone(sync.project_uuid, sync.everyone_wanted)
                sync.everyone_applied = sync.everyone_wanted
            except WikiError as exc:
                logger.warning("项目 %s 改全体成员只读没成：%s", sync.project_uuid, exc.message)
                sync.compared_at = None
            await session.commit()
        todo = {uid: m for uid, m in known.items() if not (m.in_sync or m.waiting)}
        settled = [m for m in known.values() if m.in_sync]
        for member in settled:
            member.problem = member.retry_at = None
        if todo:
            await self._set(sync, todo)
        gone = [m.id for m in known.values() if m.wanted is None and m.applied is None]
        await session.flush()
        if gone:
            await SyncRepository(session).drop_members([i for i in gone if i is not None])
        await session.commit()

    async def _set(self, sync: RoleSync, todo: Mapping[UUID, SyncedMember]) -> None:
        later = utcnow() + RETRY_AFTER
        try:
            done = await self._host.set_members(
                sync.project_uuid, {uid: m.wanted_level for uid, m in todo.items()}
            )
        except WikiError as exc:
            for member in todo.values():
                member.problem, member.retry_at = exc.message, later
            return
        for result in done:
            member = todo[result.uid]
            if result.done:
                member.applied, member.problem, member.retry_at = member.wanted, None, None
            elif sync.one_by_one and result.no_account:
                member.waiting, member.problem, member.retry_at = True, None, None
            else:
                member.problem, member.retry_at = result.reason, later

    async def check(self, project: UUID) -> None:
        there = {m.uid: m.level for m in await self._host.members(project) if m.uid is not None}
        async with self._locks.hold("members", project, wait_s=_WAIT_S) as held:
            if not held:
                return
            async with self._sessions() as session:
                rows = SyncRepository(session)
                known = await rows.members(project)
                for uid, level in there.items():
                    member = known.get(uid)
                    if member is None:
                        session.add(
                            SyncedMember(
                                project_uuid=project, subject_uid=uid, applied=_code(level)
                            )
                        )
                    else:
                        member.applied = _code(level)
                for uid, member in known.items():
                    member.waiting = False
                    if uid not in there:
                        member.applied = None
                await session.commit()
        await self.run(project)

    async def admit(self, project: UUID, uid: UUID, *, visitor: bool) -> None:
        if await self._can_pull(project, uid):
            return
        opened = await self._host.open_account(project, str(uid))
        if not opened.done:
            raise Conflict("GIT_ACCOUNT_MISSING", opened.reason or t("member.accountFailed"))
        async with (
            self._locks.hold("members", project, wait_s=_WAIT_S) as held,
            self._sessions() as session,
        ):
            member = await SyncRepository(session).member(project, uid) if held else None
            if held and member is None:
                member = SyncedMember(project_uuid=project, subject_uid=uid)
                session.add(member)
            if member is not None:
                member.visitor, member.waiting = visitor, False
            await session.commit()
        await self.run(project)
        if not await self._can_pull(project, uid):
            raise Conflict("GIT_ACCESS_PENDING", t("member.syncing"))

    async def _can_pull(self, project: UUID, uid: UUID) -> bool:
        async with self._sessions() as session:
            member = await SyncRepository(session).member(project, uid)
            return member is not None and member.can_pull
