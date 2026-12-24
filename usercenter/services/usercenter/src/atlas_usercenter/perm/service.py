"""权限管理 · 角色授权与岗位（权限设计 §07、§08）。"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import Actor, record
from ..common import Page, require_text
from ..db.models import App, Dept, Grant, Position, PositionRole, Role, User
from ..errors import Conflict, Invalid, NotFound
from ..states import GrantKind, Status, SubjectType
from .effective import dept_chain, expand_subjects, path_uuids, super_guard

__all__ = ["GrantService", "PositionService"]

POSITION_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")


def _on_depts(grants: Sequence[Grant]) -> bool:
    return any(g.dept_uuid is not None for g in grants)


class GrantService:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    async def get(self, uuid: UUID) -> Grant:
        g = (
            await self.session.execute(select(Grant).where(Grant.uuid == uuid))
        ).scalar_one_or_none()
        if g is None:
            raise NotFound("GRANT_NOT_FOUND", "授权不存在")
        return g

    # ───────────────────────────── 展示

    async def describe(self, grants: list[Grant]) -> list[dict[str, Any]]:
        """授权行 → 展示用字典（名称、部门路径、覆盖人数）。"""
        role_ids = {g.role_uuid for g in grants if g.role_uuid}
        pos_ids = {g.position_uuid for g in grants if g.position_uuid}
        user_ids = {g.user_uuid for g in grants if g.user_uuid}
        roles = (
            {
                r.uuid: r
                for r in await self.session.scalars(select(Role).where(Role.uuid.in_(role_ids)))
            }
            if role_ids
            else {}
        )
        apps = {a.uuid: a.name for a in await self.session.scalars(select(App))}
        positions = (
            {
                p.uuid: p
                for p in await self.session.scalars(
                    select(Position).where(Position.uuid.in_(pos_ids))
                )
            }
            if pos_ids
            else {}
        )
        users = (
            {
                u.uuid: u
                for u in await self.session.scalars(select(User).where(User.uuid.in_(user_ids)))
            }
            if user_ids
            else {}
        )
        depts = {d.uuid: d for d in await self.session.scalars(select(Dept))}
        exact, with_sub = await self._member_counts(depts) if _on_depts(grants) else ({}, {})
        actors = {
            u.uuid: u.name
            for u in await self.session.scalars(
                select(User).where(User.uuid.in_({g.granted_by for g in grants if g.granted_by}))
            )
        }
        out = []
        for g in grants:
            if g.kind == GrantKind.ROLE:
                r = roles[g.role_uuid]  # type: ignore[index]
                target = {
                    "id": str(r.uuid),
                    "name": r.name,
                    "code": r.code,
                    "app": apps.get(r.app_uuid),
                }
            else:
                p = positions[g.position_uuid]  # type: ignore[index]
                target = {"id": str(p.uuid), "name": p.name, "code": p.code}
            if g.subject_type == SubjectType.USER:
                u = users[g.user_uuid]  # type: ignore[index]
                subject = {
                    "type": "user",
                    "id": str(u.uuid),
                    "name": u.name,
                    "account": u.account,
                    "status": u.status,
                }
                covered = 1
            else:
                d = depts[g.dept_uuid]  # type: ignore[index]
                names = [depts[x].name for x in path_uuids(d.path) if x in depts]
                subject = {"type": "dept", "id": str(d.uuid), "name": d.name, "path": names}
                covered = (with_sub if g.include_sub else exact).get(d.uuid, 0)
            out.append(
                {
                    "id": str(g.uuid),
                    "kind": g.kind,
                    "target": target,
                    "subject": subject,
                    "include_sub": g.include_sub,
                    "covered": covered,
                    "granted_by": actors.get(g.granted_by) if g.granted_by else None,
                    "granted_at": g.granted_at.isoformat(),
                }
            )
        return out

    async def _member_counts(
        self, depts: dict[UUID, Dept]
    ) -> tuple[dict[UUID, int], dict[UUID, int]]:
        """每个部门的人数 → (直属, 含下级)。"""
        rows = await self.session.execute(
            select(User.dept_uuid, func.count())
            .where(User.dept_uuid.is_not(None))
            .group_by(User.dept_uuid)
        )
        exact = {d: int(n) for d, n in rows}
        with_sub: dict[UUID, int] = defaultdict(int)
        for dept_uuid, n in exact.items():
            for x in path_uuids(depts[dept_uuid].path):
                with_sub[x] += n
        return exact, with_sub

    async def list(
        self, *, kind: str | None, subject_type: str | None, q: str | None, page: Page
    ) -> dict[str, Any]:
        stmt = select(Grant)
        if kind in GrantKind:
            stmt = stmt.where(Grant.kind == kind)
        if subject_type in SubjectType:
            stmt = stmt.where(Grant.subject_type == subject_type)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Grant.role_uuid.in_(select(Role.uuid).where(Role.name.like(like))),
                    Grant.position_uuid.in_(select(Position.uuid).where(Position.name.like(like))),
                    Grant.user_uuid.in_(
                        select(User.uuid).where(or_(User.name.like(like), User.account.like(like)))
                    ),
                    Grant.dept_uuid.in_(select(Dept.uuid).where(Dept.name.like(like))),
                )
            )
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = list(
            await self.session.scalars(
                stmt.order_by(Grant.granted_at.desc(), Grant.id.desc())
                .offset(page.offset)
                .limit(page.limit)
            )
        )
        return {"total": total, "items": await self.describe(rows)}

    async def subject_grants(self, subject_type: str, uuid: UUID) -> dict[str, Any]:
        """某用户 / 部门的自有授权 + 继承授权（继承的只能在来源处修改）。"""
        if subject_type == SubjectType.USER:
            user = (
                await self.session.execute(select(User).where(User.uuid == uuid))
            ).scalar_one_or_none()
            if user is None:
                raise NotFound("USER_NOT_FOUND", "用户不存在")
            own = list(await self.session.scalars(select(Grant).where(Grant.user_uuid == uuid)))
            inherited = []
            if user.dept_uuid is not None:  # 数字员工没有部门，也就没有继承
                chain = await dept_chain(self.session, user.dept_uuid)
                anc = chain[:-1]
                cond = [Grant.dept_uuid == user.dept_uuid]
                if anc:
                    cond.append(and_(Grant.include_sub.is_(True), Grant.dept_uuid.in_(anc)))
                inherited = list(await self.session.scalars(select(Grant).where(or_(*cond))))
        elif subject_type == SubjectType.DEPT:
            dept = (
                await self.session.execute(select(Dept).where(Dept.uuid == uuid))
            ).scalar_one_or_none()
            if dept is None:
                raise NotFound("DEPT_NOT_FOUND", "部门不存在")
            own = list(await self.session.scalars(select(Grant).where(Grant.dept_uuid == uuid)))
            anc = [UUID(x) for x in dept.path.strip("/").split("/")][:-1]
            inherited = (
                list(
                    await self.session.scalars(
                        select(Grant).where(Grant.include_sub.is_(True), Grant.dept_uuid.in_(anc))
                    )
                )
                if anc
                else []
            )
        else:
            raise Invalid("VALIDATION_FAILED", "授权对象类型只能是 user 或 dept")
        rows = await self.describe([*own, *inherited])
        return {"own": rows[: len(own)], "inherited": rows[len(own) :]}

    # ───────────────────────────── 写操作

    async def _check_subjects(
        self, kind: str, targets: Sequence[Any], subjects: Sequence[tuple[str, UUID]]
    ) -> list[str]:
        """核对授权对象都存在、能授，返回名字（按传进来的次序）。"""
        if any(st not in SubjectType for st, _ in subjects):
            raise Invalid("VALIDATION_FAILED", "授权对象类型只能是 user 或 dept")
        user_ids = {sid for st, sid in subjects if st == SubjectType.USER}
        dept_ids = {sid for st, sid in subjects if st == SubjectType.DEPT}
        users = (
            {
                u.uuid: u
                for u in await self.session.scalars(select(User).where(User.uuid.in_(user_ids)))
            }
            if user_ids
            else {}
        )
        depts: dict[UUID, str] = {}
        if dept_ids:
            rows = await self.session.execute(
                select(Dept.uuid, Dept.name).where(Dept.uuid.in_(dept_ids))
            )
            depts = dict(rows.tuples().all())
        if len(users) != len(user_ids):
            raise Invalid("SUBJECT_NOT_FOUND", "用户不存在")
        if len(depts) != len(dept_ids):
            raise Invalid("SUBJECT_NOT_FOUND", "部门不存在")
        disabled = [u.name for u in users.values() if u.status == Status.DISABLED]
        if disabled:
            raise Invalid("USER_DISABLED", f"不能授权给已停用的用户：{'、'.join(disabled)}")
        digital = [u.name for u in users.values() if u.is_digital]
        if digital:
            await self._check_digital_targets(kind, targets, digital)
        return [users[i].name if st == SubjectType.USER else depts[i] for st, i in subjects]

    async def _check_digital_targets(
        self, kind: str, targets: Sequence[Any], digital: list[str]
    ) -> None:
        """用户中心自身（内置应用）的角色不能授给数字员工，经岗位也不行（数字员工设计 §3.1）：
        Agent 不能管理权限体系本身，否则一次提示注入就能改掉所有授权。"""
        from ..builtin import uc_app_uuid

        uc_app = await uc_app_uuid(self.session)
        if kind == GrantKind.ROLE:
            hit = any(t.app_uuid == uc_app for t in targets)
        else:
            hit = (
                await self.session.scalar(
                    select(Role.uuid)
                    .join(PositionRole, PositionRole.role_uuid == Role.uuid)
                    .where(
                        PositionRole.position_uuid.in_([t.uuid for t in targets]),
                        Role.app_uuid == uc_app,
                    )
                    .limit(1)
                )
                is not None
            )
        if hit:
            raise Invalid(
                "DIGITAL_NOT_ALLOWED",
                f"用户中心的角色不能授给数字员工：{'、'.join(digital)}",
            )

    async def add(
        self,
        kind: str,
        target_uuids: list[UUID],
        subjects: list[tuple[str, UUID]],
        include_sub: bool,
    ) -> dict[str, int]:
        if kind not in ("role", "position"):
            raise Invalid("VALIDATION_FAILED", "授权内容只能是 role 或 position")
        if not target_uuids or not subjects:
            raise Invalid("VALIDATION_FAILED", "请选择授权内容与授权对象")
        model = Role if kind == GrantKind.ROLE else Position
        targets = {
            t.uuid: t
            for t in await self.session.scalars(select(model).where(model.uuid.in_(target_uuids)))
        }
        if len(targets) != len(set(target_uuids)):
            raise Invalid("TARGET_NOT_FOUND", "岗位或角色不存在")
        names = await self._check_subjects(kind, list(targets.values()), subjects)
        added = updated = 0
        col = Grant.role_uuid if kind == GrantKind.ROLE else Grant.position_uuid
        async with super_guard(self.session):  # 改「含下级」可能缩小范围
            existing = {
                (g.role_uuid or g.position_uuid, g.user_uuid or g.dept_uuid): g
                for g in await self.session.scalars(
                    select(Grant).where(
                        Grant.kind == kind,
                        col.in_(list(targets)),
                        or_(
                            Grant.user_uuid.in_({sid for st, sid in subjects if st == "user"}),
                            Grant.dept_uuid.in_({sid for st, sid in subjects if st == "dept"}),
                        ),
                    )
                )
            }
            for tid in targets:
                for st, sid in dict.fromkeys(subjects):
                    ex = existing.get((tid, sid))
                    if ex is not None:
                        if st == "dept" and ex.include_sub != include_sub:
                            ex.include_sub = include_sub
                            updated += 1
                        continue
                    self.session.add(
                        Grant(
                            kind=kind,
                            role_uuid=tid if kind == GrantKind.ROLE else None,
                            position_uuid=tid if kind == GrantKind.POSITION else None,
                            subject_type=st,
                            user_uuid=sid if st == "user" else None,
                            dept_uuid=sid if st == "dept" else None,
                            include_sub=include_sub if st == "dept" else False,
                            granted_by=self.actor.user_uuid,
                        )
                    )
                    added += 1
        if added or updated:
            record(
                self.session,
                self.actor,
                f"grant.add_{kind}",
                kind,
                None,
                "、".join(t.name for t in targets.values()),
                subjects=names,
                include_sub=include_sub,
                added=added,
                updated=updated,
            )
        return {"added": added, "updated": updated}

    async def set_include_sub(self, uuid: UUID, include_sub: bool) -> Grant:
        g = await self.get(uuid)
        if g.subject_type != SubjectType.DEPT:
            raise Invalid("VALIDATION_FAILED", "只有部门授权可以设置「含下级」")
        async with super_guard(self.session):
            g.include_sub = include_sub
        record(
            self.session, self.actor, "grant.scope", "grant", g.uuid, None, include_sub=include_sub
        )
        return g

    async def revoke(self, uuid: UUID, *, dry_run: bool = False) -> dict[str, Any]:
        g = await self.get(uuid)
        info = (await self.describe([g]))[0]
        if dry_run:
            return {"covered": info["covered"]}
        async with super_guard(self.session):
            await self.session.delete(g)
        record(
            self.session,
            self.actor,
            "grant.revoke",
            "grant",
            g.uuid,
            f"{info['target']['name']} → {info['subject']['name']}",
            covered=info["covered"],
        )
        return {"covered": info["covered"]}

    # ───────────────────────────── 角色视角

    async def role_grants(self, role_uuid: UUID) -> dict[str, Any]:
        grants = list(await self.session.scalars(select(Grant).where(Grant.role_uuid == role_uuid)))
        positions = list(
            await self.session.scalars(
                select(Position)
                .join(PositionRole, PositionRole.position_uuid == Position.uuid)
                .where(PositionRole.role_uuid == role_uuid)
            )
        )
        by_position = await self._position_grants([p.uuid for p in positions])
        # 一次描述全部，再按岗位分开
        rows = [*grants, *(g for p in positions for g in by_position[p.uuid])]
        views = iter(await self.describe(rows))
        return {
            "grants": [next(views) for _ in grants],
            "positions": [
                {
                    "id": str(p.uuid),
                    "name": p.name,
                    "grants": [next(views) for _ in by_position[p.uuid]],
                }
                for p in positions
            ],
        }

    async def _position_grants(self, position_uuids: list[UUID]) -> dict[UUID, list[Grant]]:
        """{岗位: 授给它的授权}。"""
        out: dict[UUID, list[Grant]] = {p: [] for p in position_uuids}
        if position_uuids:
            for g in await self.session.scalars(
                select(Grant).where(Grant.position_uuid.in_(position_uuids)).order_by(Grant.id)
            ):
                out[g.position_uuid].append(g)  # type: ignore[index]
        return out

    async def holders(self, role_uuid: UUID, page: Page) -> dict[str, Any]:
        """拥有这个角色的人，分页：角色授给一个大部门时，持有人就是整个部门。"""
        from .effective import role_holders

        mapping = await role_holders(self.session, role_uuid)
        users = list(
            await self.session.scalars(
                select(User)
                .where(User.uuid.in_(list(mapping)))
                .order_by(User.account)
                .offset(page.offset)
                .limit(page.limit)
            )
            if mapping
            else ()
        )
        depts = {d.uuid: d for d in await self.session.scalars(select(Dept))}
        positions = {p.uuid: p.name for p in await self.session.scalars(select(Position))}
        out = []
        for u in users:
            sources = []
            for g in mapping[u.uuid]:
                if g.kind == GrantKind.POSITION:
                    sources.append(f"岗位：{positions.get(g.position_uuid)}")
                elif g.subject_type == SubjectType.USER:
                    sources.append("直接授权")
                else:
                    sources.append(
                        f"部门：{depts[g.dept_uuid].name}{'（含下级）' if g.include_sub else ''}"
                    )
            out.append(
                {
                    "user": {
                        "id": str(u.uuid),
                        "name": u.name,
                        "account": u.account,
                        "status": u.status,
                    },
                    "dept": depts[u.dept_uuid].name if u.dept_uuid else "数字员工",
                    "sources": sorted(set(sources)),
                }
            )
        return {"items": out, "total": len(mapping)}


class PositionService:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    async def get(self, uuid: UUID) -> Position:
        p = (
            await self.session.execute(select(Position).where(Position.uuid == uuid))
        ).scalar_one_or_none()
        if p is None:
            raise NotFound("POSITION_NOT_FOUND", "岗位不存在")
        return p

    async def roles_of(self, position_uuid: UUID) -> list[Role]:
        return list(
            await self.session.scalars(
                select(Role)
                .join(PositionRole, PositionRole.role_uuid == Role.uuid)
                .where(PositionRole.position_uuid == position_uuid)
            )
        )

    async def list(self) -> list[dict[str, Any]]:
        """全部岗位，带角色、数据授权和有多少人。

        不分页：岗位是管理员一个个配的，一个企业几十个；给人选岗位、给岗位排序都要整份。
        """
        positions = list(
            await self.session.scalars(select(Position).order_by(Position.sort, Position.id))
        )
        apps = {a.uuid: a.name for a in await self.session.scalars(select(App))}
        gs = GrantService(self.session, self.actor)
        ids = [p.uuid for p in positions]
        roles: dict[UUID, list[Role]] = defaultdict(list)
        for pid, r in await self.session.execute(
            select(PositionRole.position_uuid, Role)
            .join(Role, Role.uuid == PositionRole.role_uuid)
            .where(PositionRole.position_uuid.in_(ids))
            .order_by(PositionRole.id)
        ):
            roles[pid].append(r)
        grants = await gs._position_grants(ids)
        rows = [g for i in ids for g in grants[i]]
        views = iter(await gs.describe(rows))
        holders: dict[UUID, int] = defaultdict(int)
        for hits in (await expand_subjects(self.session, rows)).values():
            for pid in {g.position_uuid for g in hits}:
                holders[pid] += 1
        return [
            {
                "id": str(p.uuid),
                "code": p.code,
                "name": p.name,
                "version": p.version,
                "roles": [
                    {
                        "id": str(r.uuid),
                        "name": r.name,
                        "code": r.code,
                        "app": apps.get(r.app_uuid),
                    }
                    for r in roles[p.uuid]
                ],
                "grants": [next(views) for _ in grants[p.uuid]],
                "holders": holders[p.uuid],
            }
            for p in positions
        ]

    async def _check_roles(self, role_uuids: list[UUID]) -> list[Role]:
        roles = (
            list(await self.session.scalars(select(Role).where(Role.uuid.in_(role_uuids))))
            if role_uuids
            else []
        )
        if len(roles) != len(set(role_uuids)):
            raise Invalid("TARGET_NOT_FOUND", "角色不存在")
        return roles

    async def create(self, code: str, name: str, role_uuids: list[UUID]) -> Position:
        code = (code or "").strip()
        if not POSITION_CODE_RE.match(code):
            raise Invalid(
                "VALIDATION_FAILED",
                "岗位编码格式：大写字母开头，大写字母、数字、下划线",
                field="code",
            )
        name = require_text(name, "name", "岗位名称", 32)
        if await self.session.scalar(select(Position.uuid).where(Position.code == code)):
            raise Conflict("POSITION_CODE_EXISTS", "岗位编码已存在")
        if await self.session.scalar(select(Position.uuid).where(Position.name == name)):
            raise Conflict("POSITION_NAME_EXISTS", "岗位名称已存在")
        roles = await self._check_roles(role_uuids)
        sort = await self.session.scalar(select(func.coalesce(func.max(Position.sort), 0) + 1))
        p = Position(
            code=code,
            name=name,
            sort=sort,
            created_by=self.actor.user_uuid,
            updated_by=self.actor.user_uuid,
        )
        self.session.add(p)
        await self.session.flush()
        for r in roles:
            self.session.add(PositionRole(position_uuid=p.uuid, role_uuid=r.uuid))
        record(
            self.session,
            self.actor,
            "position.create",
            "position",
            p.uuid,
            name,
            roles=[r.name for r in roles],
        )
        await self.session.flush()
        return p

    async def update(
        self, uuid: UUID, data: dict[str, Any], version: int | None = None
    ) -> Position:
        p = await self.get(uuid)
        if version is not None and version != p.version:
            raise Conflict("VERSION_CONFLICT", "该岗位已被他人修改，请刷新后重试")
        changes: dict[str, Any] = {}
        if "name" in data:
            name = require_text(data["name"], "name", "岗位名称", 32)
            if name != p.name:
                if await self.session.scalar(
                    select(Position.uuid).where(Position.name == name, Position.uuid != p.uuid)
                ):
                    raise Conflict("POSITION_NAME_EXISTS", "岗位名称已存在")
                changes["name"] = [p.name, name]
                p.name = name
        if "role_uuids" in data:
            roles = await self._check_roles(data["role_uuids"])
            before = {r.name for r in await self.roles_of(p.uuid)}
            # 修改默认角色立即影响获得该岗位的所有人 —— 经过超级管理员保护
            async with super_guard(self.session):
                await self.session.execute(
                    PositionRole.__table__.delete().where(PositionRole.position_uuid == p.uuid)
                )
                for r in roles:
                    self.session.add(PositionRole(position_uuid=p.uuid, role_uuid=r.uuid))
            after = {r.name for r in roles}
            if before != after:
                changes["roles"] = {
                    "added": sorted(after - before),
                    "removed": sorted(before - after),
                }
        if changes:
            p.version += 1
            p.updated_by = self.actor.user_uuid
            record(
                self.session,
                self.actor,
                "position.update",
                "position",
                p.uuid,
                p.name,
                changes=changes,
            )
        await self.session.flush()
        return p

    async def delete(self, uuid: UUID) -> None:
        p = await self.get(uuid)
        n = int(
            await self.session.scalar(
                select(func.count()).select_from(Grant).where(Grant.position_uuid == p.uuid)
            )
            or 0
        )
        if n:
            raise Conflict(
                "POSITION_IN_USE", f"该岗位还有 {n} 条授权，请先在角色授权中撤销", grants=n
            )
        await self.session.delete(p)
        record(self.session, self.actor, "position.delete", "position", p.uuid, p.name)
        await self.session.flush()
