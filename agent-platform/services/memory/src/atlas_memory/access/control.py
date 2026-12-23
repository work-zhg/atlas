"""实例接口的权限入口（§3.7）：定位实例、校验调用用户的级别、加锁，登记归属和清理授权。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from ..db.models import MemoryInstance, Scope
from ..errors import Forbidden, Unauthorized
from ..instance.key import ScopeKey
from ..instance.registry import InstanceRegistry
from .identity import Caller
from .permissions import DataPermissions, Level

__all__ = ["AccessControl", "Grant", "PermissionPolicy", "Registration"]


@dataclass
class Grant:
    """一次访问的结果。"""

    scope: Scope
    key: ScopeKey
    #: 未建的实例为 None（开关关闭的作用域：读到空目录，第一次写入时建）
    instance: MemoryInstance | None
    caller: Caller | None
    #: 这次访问校验过的级别
    level: Level


@dataclass(frozen=True)
class Registration:
    scope: Scope
    key: ScopeKey
    instance: MemoryInstance
    #: 这次是否写入了 Owner；早已登记过、或开关关闭时为 False
    owner_written: bool


class PermissionPolicy:
    def __init__(self, perms: DataPermissions) -> None:
        self._perms = perms

    async def check(
        self, scope: Scope, inst: MemoryInstance | None, caller: Caller | None, need: Level
    ) -> None:
        """数据权限开关打开时：调用用户对这个实例的级别要够。没登记的实例一律拒绝。"""
        if not scope.check_permission:
            return
        user = self.require_caller(caller)
        if inst is None or not inst.uc_registered:
            raise Forbidden("实例还没有登记归属，不能访问", code="NOT_REGISTERED")
        assert scope.data_code
        raw = await self._perms.level(user.auth_uid, scope.data_code, str(inst.uuid))
        if Level.of(raw) < need:
            raise Forbidden("没有访问该实例的权限", code="NO_PERMISSION", need=need.name, level=raw)

    @staticmethod
    def require_caller(caller: Caller | None) -> Caller:
        if caller is None:
            raise Unauthorized("该作用域校验数据权限，请求要带调用用户（X-Uid）")
        return caller


class AccessControl:
    def __init__(self, registry: InstanceRegistry, perms: DataPermissions) -> None:
        self._registry = registry
        self._perms = perms
        self._policy = PermissionPolicy(perms)

    async def open(
        self, scope_code: str, raw_key: str, caller: Caller | None, need: Level
    ) -> Grant:
        """按作用域编码 + 关联主键定位实例并校验级别。写操作随后调 lock。

        ★ 不在这里加锁：加锁会顺带建实例行，请求体校验没过的请求不该留下空实例。
        """
        scope = await self._registry.scope(scope_code)
        key = ScopeKey.parse(scope.key_fields, raw_key)
        inst = await self._registry.find(scope, key)
        await self._policy.check(scope, inst, caller, need)
        return Grant(scope, key, inst, caller, need)

    async def lock(self, grant: Grant) -> MemoryInstance:
        """写操作：锁住实例行（不存在时建）。之后的读写都在这把锁里。"""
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
        """按部分关联主键列实例；given 里不是关联主键字段的忽略。开关打开时只列调用用户能读的。"""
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
        """代为在用户中心登记首个 Owner，幂等。开关关闭的作用域只建实例行，不碰用户中心。"""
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
        """彻底删除实例之前：清掉它在用户中心的全部授权。"""
        inst, scope = grant.instance, grant.scope
        if inst is not None and scope.check_permission and inst.uc_registered:
            assert scope.data_code
            await self._perms.cleanup(scope.data_code, str(inst.uuid))
