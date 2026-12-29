from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal
from uuid import UUID

from atlas_ucclient import UserDetail, UserInfo
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..catalog.repository import ServiceRepository
from ..db.models import AnyService
from ..errors import Conflict, Forbidden, Invalid, Unauthorized
from ..i18n import t
from .key_access import AccessCache, KeyAccess
from .objects import DataObjectRegistry
from .usercenter import DATA_SERVER, DATA_TOOL, AclEntry, NewObject, UserCenter, tool_data_id

__all__ = [
    "MCP_MANAGE",
    "Authorization",
    "GrantScope",
    "GrantedScope",
    "Operator",
    "ScopeChange",
    "ServerGrants",
    "SubjectScope",
]

MCP_MANAGE = "mcp:manage"


@dataclass(frozen=True)
class Operator:
    uid: str
    auth_uid: str
    operations: frozenset[str] = frozenset()
    owned: frozenset[str] | None = None
    owns_all: bool = False

    @property
    def can_manage(self) -> bool:
        return MCP_MANAGE in self.operations

    def can_assign(self, service: str) -> bool:
        if self.can_manage:
            return True
        if self.owned is None:
            raise RuntimeError("先用 Authorization.with_ownership 取所有者信息")
        return self.owns_all or service in self.owned

    @property
    def grants_anything(self) -> bool:
        return self.can_manage or self.owns_all or bool(self.owned)


class GrantScope(StrEnum):
    """一个主体在一个服务上只有一种范围。公开服务不需要授权。"""

    ALL = "all"
    TOOLS = "tools"
    NONE = "none"


type GrantedScope = Literal[GrantScope.ALL, GrantScope.TOOLS]


@dataclass(frozen=True)
class SubjectScope:
    subject: str
    scope: GrantedScope
    tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScopeChange:
    service: AnyService
    scope: GrantScope
    tools: tuple[str, ...] = ()

    def checked(self, existing: Collection[str]) -> ScopeChange:
        if self.service.visibility == "public" and self.scope is not GrantScope.NONE:
            raise Invalid(t("grant.publicService"))
        if self.scope is not GrantScope.TOOLS:
            return replace(self, tools=())
        wanted = tuple(dict.fromkeys(self.tools))
        unknown = [n for n in wanted if n not in existing]
        if unknown:
            raise Invalid(t("tool.missingFrom", service=self.service.name, unknown=list(unknown)))
        if not wanted:
            raise Invalid(t("grant.selectTool"))
        return replace(self, tools=wanted)


@dataclass(frozen=True)
class ServerGrants:
    owners: list[AclEntry]
    subjects: list[SubjectScope]


class Authorization:
    def __init__(
        self,
        session: AsyncSession,
        uc: UserCenter,
        cache: AccessCache,
        services: ServiceRepository,
    ) -> None:
        self._s = session
        self._uc = uc
        self._cache = cache
        self._services = services
        self._objects = DataObjectRegistry(session)

    async def access_of(self, subject: str) -> KeyAccess:
        return await self._cache.get(subject)

    async def accesses(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        found = await self._uc.key_access(subjects)
        return {s: found.get(s, KeyAccess()) for s in subjects}

    async def operator(self, uid: str, auth_uid: str, tenant: UUID) -> Operator:
        snap = await self._uc.authz(auth_uid, tenant)
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized(t("common.tenantMismatch"))
        return Operator(uid=uid, auth_uid=auth_uid, operations=snap.operations)

    async def with_ownership(self, op: Operator) -> Operator:
        if op.owned is not None:
            return op
        owned, owns_all = await self._uc.owned(op.auth_uid)
        return replace(op, owned=owned, owns_all=owns_all)

    async def require_assign(self, op: Operator, *services: str) -> Operator:
        op = op if op.can_manage else await self.with_ownership(op)
        for service in services:
            if not op.can_assign(service):
                raise Forbidden(t("grant.serviceForbidden", service=service))
        return op

    async def require_grantor(self, op: Operator) -> Operator:
        op = op if op.can_manage else await self.with_ownership(op)
        if not op.grants_anything:
            raise Forbidden(t("grant.anyForbidden"))
        return op

    async def grants_of(self, svc: AnyService) -> ServerGrants:
        acl = (await self._uc.acl(DATA_SERVER, [svc.name]))[svc.name]
        scopes: dict[str, tuple[GrantedScope, list[str]]] = {
            e.subject_id: (GrantScope.ALL, []) for e in acl if e.level == "READ"
        }
        tools = [o.data_id for o in await self._objects.tools_of([svc.uuid])]
        for data_id, rows in (await self._uc.acl(DATA_TOOL, tools)).items():
            tool = data_id.partition("/")[2]
            for e in rows:
                if e.level != "READ":
                    continue
                scope, names = scopes.setdefault(e.subject_id, (GrantScope.TOOLS, []))
                if scope is GrantScope.TOOLS:
                    names.append(tool)
        return ServerGrants(
            _owners(acl),
            [SubjectScope(s, scope, tuple(sorted(names))) for s, (scope, names) in scopes.items()],
        )

    async def set_scopes(
        self, subject: str, changes: Sequence[ScopeChange], *, operator: str
    ) -> None:
        await self._services.lock_many([c.service for c in changes])
        tools = await self._services.tools_of([c.service for c in changes])
        changes = [c.checked({t.name for t in tools[c.service.uuid]}) for c in changes]
        servers = await self._uc.acl(DATA_SERVER, [c.service.name for c in changes])
        registered = await self._uc.acl(
            DATA_TOOL,
            [o.data_id for o in await self._objects.tools_of([c.service.uuid for c in changes])],
        )

        def mine(rows: Collection[AclEntry]) -> list[AclEntry]:
            return [e for e in rows if e.subject_id == subject]

        to_servers: list[str] = []
        to_tools: list[str] = []
        new_tools: dict[str, tuple[ScopeChange, NewObject]] = {}
        revoked: list[str] = []
        for c in changes:
            name = c.service.name
            on_server = mine(servers[name])
            if c.scope is not GrantScope.ALL:
                revoked += [e.id for e in on_server]
            elif not on_server:
                to_servers.append(name)
            wanted = {tool_data_id(name, t): t for t in c.tools}
            for data_id, rows in registered.items():
                if data_id.partition("/")[0] == name and data_id not in wanted:
                    revoked += [e.id for e in mine(rows)]
            for data_id, tool in wanted.items():
                if data_id not in registered:
                    new_tools[data_id] = (
                        c,
                        NewObject(
                            data_id,
                            f"{c.service.display_name or name} · {tool}",
                            owners=tuple(e.subject_id for e in _owners(servers[name])),
                            readers=(subject,),
                        ),
                    )
                elif not mine(registered[data_id]):
                    to_tools.append(data_id)

        await self._uc.grant(DATA_SERVER, to_servers, operator, level="READ", users=[subject])
        await self._uc.revoke(revoked, operator)
        await self._uc.grant(DATA_TOOL, to_tools, operator, level="READ", users=[subject])
        if new_tools:
            await self._register_tools([o for _, o in new_tools.values()])
            await self._objects.add(
                DATA_TOOL, {i: c.service.uuid for i, (c, _) in new_tools.items()}
            )
        self._cache.forget(subject)
        for c in changes:
            AuditLog.record(
                self._s,
                actor=operator,
                action="grant.set",
                target=f"{c.service.name}:{subject}",
                scope=c.scope.value,
                tools=list(c.tools),
            )

    async def _register_tools(self, objects: Sequence[NewObject]) -> None:
        try:
            await self._uc.register(DATA_TOOL, objects)
        except Conflict:
            await self._uc.drop(DATA_TOOL, [o.data_id for o in objects])
            await self._uc.register(DATA_TOOL, objects)

    async def add_owner(self, svc: AnyService, user: str, *, operator: str) -> None:
        info = await self._uc.user(user)
        if info is None or info.get("status") != "active":
            raise Invalid(t("owner.missing"))
        if info.get("user_type") == "digital":
            raise Invalid(t("owner.mustBePerson"))
        servers, tools = await self._acl_with_tools(svc)
        for data_code, acl in ((DATA_SERVER, servers), (DATA_TOOL, tools)):
            missing = [i for i, rows in acl.items() if not _owned_by(rows, user)]
            await self._uc.grant(data_code, missing, operator, level="OWNER", users=[user])
        AuditLog.record(self._s, actor=operator, action="owner.add", target=svc.name, user=user)

    async def remove_owner(self, svc: AnyService, user: str, *, operator: str) -> None:
        servers, tools = await self._acl_with_tools(svc)
        rows = [e for acl in (servers, tools) for r in acl.values() for e in _owned_by(r, user)]
        await self._uc.revoke([e.id for e in rows], operator)
        AuditLog.record(self._s, actor=operator, action="owner.remove", target=svc.name, user=user)

    async def _acl_with_tools(
        self, svc: AnyService
    ) -> tuple[dict[str, list[AclEntry]], dict[str, list[AclEntry]]]:
        tools = [o.data_id for o in await self._objects.tools_of([svc.uuid])]
        return (
            await self._uc.acl(DATA_SERVER, [svc.name]),
            await self._uc.acl(DATA_TOOL, tools),
        )

    async def register_subject(self, *, ref: str, name: str, owner: str) -> str:
        return await self._uc.create_subject(ref=ref, name=name, owner=owner)

    async def set_subject_active(self, uid: str, active: bool) -> None:
        await self._uc.set_subject_active(uid, active)

    async def person(self, uid: str) -> UserDetail | None:
        return await self._uc.user(uid)

    async def search_people(self, q: str) -> list[UserInfo]:
        return await self._uc.search_users(q)


def _owners(rows: Collection[AclEntry]) -> list[AclEntry]:
    return [e for e in rows if e.level == "OWNER" and e.subject_type == "USER"]


def _owned_by(rows: Collection[AclEntry], user: str) -> list[AclEntry]:
    return [e for e in _owners(rows) if e.subject_id == user]
