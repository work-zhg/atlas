"""AccessControl、SubjectGuard：每个请求先问它们（c4-model/coderepo/code-access.html）。

    认调用方    人经 API 网关来（X-Caller-App = gateway）走管理接口；Agent 平台（atlas）走内部接口；
               内部接口只收 atlas，人经网关来的请求调不到
    实例级别    「代码仓库实例」数据权限：单个实例和全部实例取高的；不够就 403
               只读   看成员、账号和项目
               读写   管账号、公钥和所有项目的成员；接入新实例要「全部实例」读写
               Owner  还能换令牌、改设置、断开
    替主体操作  本人；数字员工的所有者（向成员目录核对 owner_uid）；对这个实例读写 —— 三者满足其一

★ 项目维护者能不能管某个项目的成员不在这里判（要用账号和项目角色）：这里只给出实例级别，
  由入口传给项目权限领域。
★ 本领域不建表：成员和权限都以用户中心为准。撤权最多晚 30 秒生效。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from enum import StrEnum
from uuid import UUID

from atlas_tenancy import parse_tenant
from atlas_ucclient import Level

from ..errors import Forbidden, Unauthorized
from .actor import Actor, AuthSnapshot, Via
from .directory import MemberDirectory
from .usercenter import UserCenterGateway

__all__ = ["AccessControl", "Basis", "SubjectGuard"]

logger = logging.getLogger(__name__)


class AccessControl:
    def __init__(self, uc: UserCenterGateway, *, ttl: float, internal_caller: str) -> None:
        self._uc = uc
        self._ttl = ttl
        self.internal_caller = internal_caller
        self._cache: dict[tuple[str, UUID], tuple[float, AuthSnapshot]] = {}

    def forget(self, uid: str, tenant: UUID) -> None:
        """接入了实例以后：接入的人成了它的 Owner，下次请求重新取快照。"""
        self._cache.pop((uid, tenant), None)

    def require_internal_caller(self, headers: Mapping[str, str]) -> None:
        caller = (headers.get("x-caller-app") or "").strip()
        if caller != self.internal_caller:
            raise Forbidden(
                "INTERNAL_ONLY",
                f"内部接口只收 {self.internal_caller} 的调用",
                caller=caller or None,
            )

    async def actor(self, headers: Mapping[str, str], *, via: Via, require_app: bool) -> Actor:
        """请求头里的操作人。require_app：管理接口要求能用「代码仓库」应用；内部接口不要求
        （Agent 平台替任何人查自己的账号、登记公钥，那人不一定开通了代码仓库）。"""
        uid = (headers.get("x-uid") or "").strip()
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            # 没有身份头 = 没经网关登录：前端跳统一登录页
            raise Unauthorized("NOT_LOGGED_IN", "请先登录")
        snap = await self._snapshot(uid, tenant)
        if require_app and not snap.can_access:
            raise Forbidden(
                "APP_FORBIDDEN", "你还没有使用「代码仓库」的权限：请管理员在用户中心给你授权"
            )
        return Actor(uid=uid, tenant_uuid=tenant, via=via, snapshot=snap)

    async def _snapshot(self, uid: str, tenant: UUID) -> AuthSnapshot:
        hit = self._cache.get((uid, tenant))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        snap = await self._uc.snapshot(uid, tenant)
        if len(self._cache) > 10_000:
            self._cache.clear()
        self._cache[(uid, tenant)] = (time.monotonic() + self._ttl, snap)
        return snap

    @staticmethod
    def require(actor: Actor, instance_uuid: UUID, need: Level, *, what: str = "") -> None:
        if actor.level(instance_uuid) < need:
            raise Forbidden(
                "INSTANCE_LEVEL_FORBIDDEN",
                f"{what or '这个操作'}要这个实例的「{need.text}」权限",
                need=need.name,
                scope="instance",
            )

    @staticmethod
    def require_all(actor: Actor, need: Level, *, what: str = "") -> None:
        if actor.all_level < need:
            raise Forbidden(
                "INSTANCE_LEVEL_FORBIDDEN",
                f"{what or '这个操作'}要「全部实例」的「{need.text}」权限",
                need=need.name,
                scope="all",
            )


class Basis(StrEnum):
    """能替主体操作的依据，入口写进日志。"""

    SELF = "self"
    OWNER = "owner"
    INSTANCE_WRITE = "instance_write"


class SubjectGuard:
    def __init__(self, directory: MemberDirectory) -> None:
        self._directory = directory

    async def may_act_for(
        self, actor: Actor, subject_uid: str, instance_uuid: UUID | None = None
    ) -> Basis:
        """本人、数字员工的所有者、对这个实例读写，三者满足其一；都不满足 403。

        instance_uuid 为空：只看本人和所有者（列某人的账号时，逐个实例再看读写）。
        """
        basis = await self.basis(actor, subject_uid, instance_uuid)
        if basis is None:
            raise Forbidden(
                "SUBJECT_FORBIDDEN",
                "你不能替这个成员操作：只能是本人、数字员工的所有者，或者对这个实例有读写权限",
                subject=subject_uid,
            )
        logger.info("%s 替 %s 操作（依据 %s）", actor.uid, subject_uid, basis.value)
        return basis

    async def basis(
        self, actor: Actor, subject_uid: str, instance_uuid: UUID | None = None
    ) -> Basis | None:
        if actor.uid == subject_uid:
            return Basis.SELF
        # 所有者向用户中心核对，不靠 Agent 平台担保：它写错了 X-Uid 也替不了别人的数字员工
        subject = await self._directory.member(subject_uid)
        if subject is not None and subject.is_digital and subject.owner_uid == actor.uid:
            return Basis.OWNER
        if instance_uuid is not None and actor.level(instance_uuid) >= Level.WRITE:
            return Basis.INSTANCE_WRITE
        return None
