from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dept, User
from ..errors import Invalid
from ..i18n import t
from ..kernel.audit import Actor, record
from ..states import Status

__all__ = ["LeaderRule"]


class LeaderRule:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def check(self, dept: Dept, leader_uuid: UUID) -> None:
        leader = await self.session.scalar(select(User).where(User.uuid == leader_uuid))
        if leader is None:
            raise Invalid("SUBJECT_NOT_FOUND", t("user.notFound"))
        if leader.status == Status.DISABLED:
            raise Invalid("LEADER_DISABLED", t("dept.leaderDisabled"))
        if leader.is_digital:
            raise Invalid("DIGITAL_NOT_ALLOWED", t("dept.leaderDigital"))
        if leader.dept_uuid is None or not await self._in_subtree(leader.dept_uuid, dept):
            raise Invalid("LEADER_NOT_IN_DEPT", t("dept.leaderNotMember"))

    async def _in_subtree(self, dept_uuid: UUID, root: Dept) -> bool:
        path = await self.session.scalar(select(Dept.path).where(Dept.uuid == dept_uuid))
        return bool(path and path.startswith(root.path))

    async def clear_invalid(self) -> list[str]:
        ud = Dept.__table__.alias("ud")
        rows = (
            await self.session.execute(
                select(Dept, User)
                .join(User, User.uuid == Dept.leader_uuid)
                .join(ud, ud.c.uuid == User.dept_uuid)
                .where(~ud.c.path.like(Dept.path + "%"))
            )
        ).all()
        cleared = []
        for dept, leader in rows:
            dept.leader_uuid = None
            dept.version += 1
            record(
                self.session,
                Actor.system(),
                "dept.leader_clear",
                "dept",
                dept.uuid,
                dept.name,
                reason=f"{leader.name} 已不在该部门及其下级部门",
            )
            cleared.append(dept.name)
        await self.session.flush()
        return cleared
