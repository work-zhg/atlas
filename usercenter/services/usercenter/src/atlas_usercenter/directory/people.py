"""查人：选人、按 id 或账号取一批、通讯录里的部门。只读。"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TypedDict, overload
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import Page
from ..db.models import Credential, Dept, User
from ..errors import NotFound
from ..states import Status, UserType
from .subjects import path_uuids

__all__ = ["People", "UserBrief", "user_brief"]


class UserBrief(TypedDict):
    """页面上提到一个人时给的几样。"""

    id: str
    name: str
    account: str
    status: Status


@overload
def user_brief(u: User) -> UserBrief: ...
@overload
def user_brief(u: User | None) -> UserBrief | None: ...
def user_brief(u: User | None) -> UserBrief | None:
    if u is None:
        return None
    return {"id": str(u.uuid), "name": u.name, "account": u.account, "status": Status(u.status)}


class People:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def by_ids(self, uuids: Iterable[UUID]) -> list[User]:
        """一批人（含已停用的、数字员工），按账号排。查不到的不在结果里。"""
        ids = set(uuids)
        if not ids:
            return []
        rows = await self.session.scalars(
            select(User).where(User.uuid.in_(ids)).order_by(User.account)
        )
        return list(rows)

    async def by_account(self, account: str) -> User:
        user = await self.session.scalar(select(User).where(User.account == account.lower()))
        if user is None:
            raise NotFound("USER_NOT_FOUND", "用户不存在")
        return user

    async def ids_of(self, accounts: Iterable[str]) -> dict[str, UUID]:
        """{账号: id}；账号已经转成小写。查不到的不在结果里。"""
        wanted = set(accounts)
        if not wanted:
            return {}
        rows = await self.session.execute(
            select(User.account, User.uuid).where(User.account.in_(wanted))
        )
        return dict(rows.tuples().all())

    async def active(self, uuids: Iterable[UUID]) -> set[UUID]:
        """这些人里没停用的。"""
        ids = set(uuids)
        if not ids:
            return set()
        return set(
            await self.session.scalars(
                select(User.uuid).where(User.uuid.in_(ids), User.status == Status.ACTIVE)
            )
        )

    async def credentials(self, uuids: Sequence[UUID]) -> dict[UUID, Credential]:
        """列表上的「待激活、已锁定」要看凭据。"""
        if not uuids:
            return {}
        rows = await self.session.scalars(select(Credential).where(Credential.user_uuid.in_(uuids)))
        return {c.user_uuid: c for c in rows}

    async def pick(
        self, q: str | None, *, digital: bool, limit: int
    ) -> list[tuple[User, str | None]]:
        """管理台选人 → [(人, 部门名)]：只有未停用的。digital：连数字员工一起（没有部门）。"""
        stmt = (
            select(User, Dept.name)
            .outerjoin(Dept, Dept.uuid == User.dept_uuid)
            .where(User.status == Status.ACTIVE)
        )
        if not digital:
            stmt = stmt.where(User.user_type == UserType.HUMAN)
        rows = await self.session.execute(
            _matching(stmt, q).order_by(User.account).limit(min(max(limit, 1), 50))
        )
        return [(u, d) for u, d in rows]

    async def search(
        self,
        q: str | None,
        *,
        types: Iterable[str],
        dept: Dept | None,
        include_sub: bool,
        page: Page,
    ) -> tuple[list[User], int]:
        """业务系统选人 → (一页未停用的人, 总数)。按部门查永远没有数字员工（他们不进组织树）。"""
        stmt = (
            select(User)
            .outerjoin(Dept, Dept.uuid == User.dept_uuid)
            .where(User.status == Status.ACTIVE, User.user_type.in_(set(types)))
        )
        if dept is not None:
            stmt = stmt.where(
                Dept.path.like(dept.path + "%") if include_sub else User.dept_uuid == dept.uuid
            )
        stmt = _matching(stmt, q)
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self.session.scalars(
            stmt.order_by(User.account).offset(page.offset).limit(page.limit)
        )
        return list(rows), int(total or 0)

    async def depts(self) -> list[Dept]:
        """全部部门，上级在前。"""
        return list(
            await self.session.scalars(select(Dept).order_by(Dept.depth, Dept.sort, Dept.name))
        )

    async def dept_paths(self) -> dict[UUID, list[str]]:
        """{部门: 从根到它的名字}。"""
        depts = {d.uuid: d for d in await self.session.scalars(select(Dept))}
        return {
            u: [depts[x].name for x in path_uuids(d.path) if x in depts] for u, d in depts.items()
        }


def _matching[T: Select](stmt: T, q: str | None) -> T:
    if not q:
        return stmt
    like = f"%{q.strip().lower()}%"
    return stmt.where(or_(func.lower(User.name).like(like), User.account.like(like)))
