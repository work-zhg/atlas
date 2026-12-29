from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from ..db.models import MemoryInstance, Scope
from ..errors import Forbidden, Unauthorized
from ..i18n import t
from ..instance.key import ScopeKey
from ..instance.registry import InstanceRegistry
from .identity import Caller
from .permissions import DataPermissions, Level

__all__ = ["AccessControl", "Grant", "PermissionPolicy", "Registration"]


@dataclass
class Grant:
    scope: Scope
    key: ScopeKey
    instance: MemoryInstance | None
    caller: Caller | None
    level: Level


@dataclass(frozen=True)
class Registration:
    scope: Scope
    key: ScopeKey
    instance: MemoryInstance
    owner_written: bool


class PermissionPolicy:
    def __init__(self, perms: DataPermissions) -> None:
        self._perms = perms

    async def check(
        self, scope: Scope, inst: MemoryInstance | None, caller: Caller | None, need: Level
    ) -> None:
        if not scope.check_permission:
            return
        user = self.require_caller(caller)
        if inst is None or not inst.uc_registered:
            raise Forbidden(t("access.noOwner"), code="NOT_REGISTERED")
        assert scope.data_code
        raw = await self._perms.level(user.auth_uid, scope.data_code, str(inst.uuid))
        if Level.of(raw) < need:
            raise Forbidden(
                t("access.instanceDenied"), code="NO_PERMISSION", need=need.name, level=raw
            )

    @staticmethod
    def require_caller(caller: Caller | None) -> Caller:
        if caller is None:
            raise Unauthorized(t("access.noUser"))
        return caller


class AccessControl:
    def __init__(self, registry: InstanceRegistry, perms: DataPermissions) -> None:
        self._registry = registry
        self._perms = perms
        self._policy = PermissionPolicy(perms)

    async def open(
        self, scope_code: str, raw_key: str, caller: Caller | None, need: Level
    ) -> Grant:
        scope = await self._registry.scope(scope_code)
        key = ScopeKey.parse(scope.key_fields, raw_key)
        inst = await self._registry.find(scope, key)
        await self._policy.check(scope, inst, caller, need)
        return Grant(scope, key, inst, caller, need)

    async def lock(self, grant: Grant) -> MemoryInstance:
        inst = await self._registry.lock(grant.scope, grant.key, create=True)
        assert inst is not None
        grant.instance = inst
        return inst

    async def lock_existing(self, grant: Grant) -> MemoryInstance | None:
        grant.instance = await self._registry.lock(grant.scope, grant.key, create=False)
        return grant.instance

    async def visible(
        self, scope_code: str, given: Mapping[str, str], caller: Caller | None, *, limit: int
    ) -> list[MemoryInstance]:
        scope = await self._registry.scope(scope_code)
        partial = {k: v for k, v in given.items() if k in scope.key_fields}
        if partial:
            ScopeKey.of(list(partial), partial)
        only: set[UUID] | None = None
        if scope.check_permission:
            user = PermissionPolicy.require_caller(caller)
            assert scope.data_code
            ids, type_level = await self._perms.accessible(
                user.auth_uid, scope.data_code, Level.READ.name
            )
            if Level.of(type_level) < Level.READ:
                only = {UUID(i) for i in ids}
        return await self._registry.list(scope, partial, only=only, limit=limit)

    async def register(self, scope_code: str, raw_key: str, owner_uid: str) -> Registration:
        scope = await self._registry.scope(scope_code)
        key = ScopeKey.parse(scope.key_fields, raw_key)
        inst = await self._registry.lock(scope, key, create=True)
        assert inst is not None
        if not scope.check_permission or inst.uc_registered:
            return Registration(scope, key, inst, owner_written=False)
        assert scope.data_code
        name = f"{scope.description or scope.code}：{inst.key_text}"
        written = await self._perms.register(scope.data_code, str(inst.uuid), name, owner_uid)
        inst.mark_registered(owner_uid if written else None)
        return Registration(scope, key, inst, owner_written=written)

    async def release(self, grant: Grant) -> None:
        inst, scope = grant.instance, grant.scope
        if inst is not None and scope.check_permission and inst.uc_registered:
            assert scope.data_code
            await self._perms.cleanup(scope.data_code, str(inst.uuid))
