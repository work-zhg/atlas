"""授权对象的规则（c4-model/usercenter/code-directory.html SubjectResolver）。

命中的授权 = 授予本人 ∪ 授予所在部门 ∪ 授予上级部门且含下级 —— 角色授权与数据授权同一规则。

★ 放在人员与组织：「部门含下级」要看部门树。角色授权、数据权限都用它，彼此不用认识。
★ 按「一批」算，查询条数固定、不随数量增长。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dept, User
from ..states import SubjectType

__all__ = ["SubjectResolver", "path_uuids", "subject_filter"]


def path_uuids(path: str | None) -> list[UUID]:
    """物化路径 → 部门链：根在前，自己在最后。"""
    return [UUID(p) for p in (path or "").strip("/").split("/") if p]


def subject_filter(  # type: ignore[no-untyped-def]
    model: Any, user_uuid: UUID, dept_uuid: UUID | None, ancestors: Iterable[UUID]
):
    """角色授权与数据授权共用的命中条件。

    ★ 没有部门（数字员工）时只剩「授予本人」：不能写成 dept_uuid == None —— 那是
      IS NULL，会命中所有授给用户的行。
    """
    anc = list(ancestors)
    cond = [model.user_uuid == user_uuid]
    if dept_uuid is not None:
        cond.append(model.dept_uuid == dept_uuid)
    if anc:
        cond.append(and_(model.include_sub.is_(True), model.dept_uuid.in_(anc)))
    return or_(*cond)


class SubjectResolver:
    """两个方向：这些人命中哪些授权行（match）；这些授权行覆盖哪些人（expand）。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def chain(self, dept_uuid: UUID | None) -> list[UUID]:
        """部门链：根在前，自己在最后（由物化路径解析）。数字员工没有部门 → 空。"""
        if dept_uuid is None:
            return []
        return path_uuids(
            await self.session.scalar(select(Dept.path).where(Dept.uuid == dept_uuid))
        )

    async def filter(self, model: Any, user: User) -> Any:
        """这个人命中的条件：给要在 SQL 里分页、聚合的查询用。"""
        chain = await self.chain(user.dept_uuid)
        return subject_filter(model, user.uuid, user.dept_uuid, chain[:-1])

    async def match(self, model: Any, users: Sequence[User], *where: Any) -> dict[UUID, list[Any]]:
        """一批用户各自命中的授权行（model = Grant / DataAcl / DataTypeAcl），一共两条查询。

        命中规则同 subject_filter（那边是给要在 SQL 里分页、聚合的查询用的）。每个用户都在结果里，
        没有命中的是空列表；一行授给部门的授权会出现在它覆盖的每个用户名下。
        """
        if not users:
            return {}
        dept_ids = {u.dept_uuid for u in users if u.dept_uuid is not None}
        chains: dict[UUID, list[UUID]] = {}
        if dept_ids:
            rows = await self.session.execute(
                select(Dept.uuid, Dept.path).where(Dept.uuid.in_(dept_ids))
            )
            chains = {d: path_uuids(path) for d, path in rows}
        related = {x for chain in chains.values() for x in chain}
        cond = model.user_uuid.in_({u.uuid for u in users})
        hits = await self.session.scalars(
            select(model)
            .where(or_(cond, model.dept_uuid.in_(related)) if related else cond, *where)
            .order_by(model.id)
        )
        by_user: dict[UUID, list[Any]] = defaultdict(list)
        by_dept: dict[UUID, list[Any]] = defaultdict(list)
        for r in hits:
            if r.user_uuid is not None:
                by_user[r.user_uuid].append(r)
            else:
                by_dept[r.dept_uuid].append(r)
        out: dict[UUID, list[Any]] = {}
        for u in users:
            mine = list(by_user.get(u.uuid, ()))
            chain = chains.get(u.dept_uuid, []) if u.dept_uuid is not None else []
            for dept_uuid in reversed(chain):  # 所在部门在前，上级在后
                own = dept_uuid == u.dept_uuid
                mine += [r for r in by_dept.get(dept_uuid, ()) if own or r.include_sub]
            out[u.uuid] = mine
        return out

    async def expand(self, rows: Iterable[Any]) -> dict[UUID, list[Any]]:
        """把授权（角色授权或数据授权）展开为用户：返回 用户 → 命中的授权行（按传进来的次序）。"""
        items = list(rows)
        order = {id(r): i for i, r in enumerate(items)}
        out: dict[UUID, list[Any]] = {}
        by_dept: dict[UUID, list[Any]] = defaultdict(list)
        for r in items:
            if r.subject_type == SubjectType.USER:
                out.setdefault(r.user_uuid, []).append(r)
            else:
                by_dept[r.dept_uuid].append(r)
        if not by_dept:
            return out
        paths = dict(
            (
                await self.session.execute(
                    select(Dept.uuid, Dept.path).where(Dept.uuid.in_(list(by_dept)))
                )
            )
            .tuples()
            .all()
        )
        with_sub = {d for d, rs in by_dept.items() if any(r.include_sub for r in rs)}
        # 要看的部门：授权落在的，加上「含下级」的那些的全部下级
        covered = await self.session.execute(
            select(User.uuid, Dept.path)
            .join(Dept, Dept.uuid == User.dept_uuid)
            .where(
                or_(
                    User.dept_uuid.in_(list(by_dept)),
                    *(Dept.path.like(paths[d] + "%") for d in with_sub),
                )
            )
            .order_by(User.id)
        )
        for uid, path in covered:
            chain = path_uuids(path)
            for dept_uuid in chain:
                own = dept_uuid == chain[-1]
                hits = [r for r in by_dept.get(dept_uuid, ()) if own or r.include_sub]
                if hits:
                    out.setdefault(uid, []).extend(hits)
        for rs in out.values():
            rs.sort(key=lambda r: order[id(r)])
        return out
