"""岗位（权限设计 §07）：企业里的岗位，如「产品经理」，带一组角色。"""

from __future__ import annotations

import builtins
import re
from collections import defaultdict
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import require_text
from ..db.models import App, Grant, Position, PositionRole, Role
from ..directory.subjects import SubjectResolver
from ..errors import Conflict, Invalid, NotFound
from ..kernel.audit import Actor, record
from .grants import GrantOut, GrantService
from .super_admin import SuperAdminGuard

__all__ = ["PositionService"]


POSITION_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")


class PositionRoleOut(TypedDict):
    id: str
    name: str
    code: str
    app: str | None


class PositionOut(TypedDict):
    id: str
    code: str
    name: str
    version: int
    roles: list[PositionRoleOut]
    grants: list[GrantOut]
    holders: int


class PositionService:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor
        self.guard = SuperAdminGuard(session, actor)
        self.subjects = SubjectResolver(session)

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

    async def list(self) -> list[PositionOut]:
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
        grants = await gs.of_positions(ids)
        rows = [g for i in ids for g in grants[i]]
        views = iter(await gs.describe(rows))
        holders: dict[UUID, int] = defaultdict(int)
        for hits in (await self.subjects.expand(rows)).values():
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

    async def _check_roles(self, role_uuids: builtins.list[UUID]) -> builtins.list[Role]:
        roles = (
            list(await self.session.scalars(select(Role).where(Role.uuid.in_(role_uuids))))
            if role_uuids
            else []
        )
        if len(roles) != len(set(role_uuids)):
            raise Invalid("TARGET_NOT_FOUND", "角色不存在")
        return roles

    async def create(self, code: str, name: str, role_uuids: builtins.list[UUID]) -> Position:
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
            async with self.guard.protect():
                await self.session.execute(
                    PositionRole.table().delete().where(PositionRole.position_uuid == p.uuid)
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
