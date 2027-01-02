from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from uuid import UUID

from atlas_ucclient import UserDetail, UserInfo
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..catalog.repository import ServiceRepository
from ..db.models import AnyService, ApiKey
from ..errors import Forbidden, Invalid, Unauthorized
from ..i18n import t
from .key_access import AccessCache, KeyAccess
from .scopes import KeyScope, KeyScopes, tool_names
from .unmoved import UnmovedKeys
from .usercenter import DATA_SERVER, AclEntry, UserCenter

__all__ = ["MCP_MANAGE", "Access", "Authorization", "Operator"]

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
        if self.owned is None:
            raise RuntimeError("先用 Authorization.with_ownership 取所有者信息")
        return self.owns_all or service in self.owned

    @property
    def grants_anything(self) -> bool:
        return self.can_manage or self.owns_all or bool(self.owned)


@dataclass(frozen=True)
class Access:
    owners: list[AclEntry]
    keys: list[KeyScope]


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
        self._services = services
        self._scopes = KeyScopes(session)
        self._unmoved = UnmovedKeys(session, uc, cache, services)

    async def accesses(self, keys: Collection[ApiKey]) -> dict[UUID, KeyAccess]:
        old = await self._unmoved.accesses([k for k in keys if not k.moved])
        return old | await self._scopes.of([k.uuid for k in keys if k.moved])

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
        op = await self.with_ownership(op)
        for service in services:
            if not op.can_assign(service):
                raise Forbidden(t("grant.serviceForbidden", service=service))
        return op

    async def require_viewer(self, op: Operator, service: str) -> Operator:
        return op if op.can_manage else await self.require_assign(op, service)

    async def require_grantor(self, op: Operator) -> Operator:
        op = op if op.can_manage else await self.with_ownership(op)
        if not op.grants_anything:
            raise Forbidden(t("grant.anyForbidden"))
        return op

    async def on(self, services: Collection[AnyService]) -> dict[str, Access]:
        mine = [s for s in services if not s.platform and not s.drafting]
        acl = await self._uc.acl(DATA_SERVER, [s.name for s in mine])
        old = await self._unmoved.on(mine, acl)
        held = await self._scopes.on([s.uuid for s in mine])
        return {
            s.name: Access(_owners(acl[s.name]), held[s.uuid] + old.get(s.uuid, [])) for s in mine
        }

    async def set_members(
        self,
        svc: AnyService,
        wanted: Mapping[UUID, Collection[str] | None],
        *,
        operator: str,
    ) -> None:
        keys = await self._lock(svc, wanted, operator)
        await self._scopes.put_on(svc.uuid, {k: tool_names(tools) for k, tools in wanted.items()})
        AuditLog.record(
            self._s,
            actor=operator,
            action="scope.set",
            target=svc.name,
            members={k.target: list(tool_names(wanted[k.uuid])) for k in keys},
        )

    async def remove_members(
        self, svc: AnyService, keys: Collection[UUID], *, operator: str
    ) -> None:
        rows = await self._lock(svc, keys, operator)
        await self._scopes.put_on(svc.uuid, {k: () for k in keys})
        AuditLog.record(
            self._s,
            actor=operator,
            action="scope.remove",
            target=svc.name,
            members=[k.target for k in rows],
        )

    async def _lock(self, svc: AnyService, keys: Collection[UUID], operator: str) -> list[ApiKey]:
        rows = await self._scopes.lock(keys)
        # 逐个：只有以前的旧 Key 要先搬过来，搬一把要核对一把
        for key in rows:
            if not key.moved:
                await self._unmoved.move(key, actor=operator, touching=[svc])
        await self._services.lock_many([svc])
        return rows

    async def forget_key(self, key: ApiKey) -> None:
        await self._scopes.forget(key.uuid)

    async def add_owner(self, svc: AnyService, user: str, *, operator: str) -> None:
        info = await self._uc.user(user)
        if info is None or info.get("status") != "active":
            raise Invalid(t("owner.missing"))
        if info.get("user_type") == "digital":
            raise Invalid(t("owner.mustBePerson"))
        if not _owned_by((await self._uc.acl(DATA_SERVER, [svc.name]))[svc.name], user):
            await self._uc.grant(DATA_SERVER, [svc.name], operator, level="OWNER", users=[user])
        AuditLog.record(self._s, actor=operator, action="owner.add", target=svc.name, user=user)

    async def remove_owner(self, svc: AnyService, user: str, *, operator: str) -> None:
        rows = _owned_by((await self._uc.acl(DATA_SERVER, [svc.name]))[svc.name], user)
        await self._uc.revoke([e.id for e in rows], operator)
        AuditLog.record(self._s, actor=operator, action="owner.remove", target=svc.name, user=user)

    async def person(self, uid: str) -> UserDetail | None:
        return await self._uc.user(uid)

    async def people(self, uids: Collection[str]) -> dict[str, UserInfo]:
        return await self._uc.users(uids) if uids else {}

    async def search_people(self, q: str) -> list[UserInfo]:
        return await self._uc.search_users(q)


def _owners(rows: Collection[AclEntry]) -> list[AclEntry]:
    return [e for e in rows if e.level == "OWNER" and e.subject_type == "USER"]


def _owned_by(rows: Collection[AclEntry], user: str) -> list[AclEntry]:
    return [e for e in _owners(rows) if e.subject_id == user]
