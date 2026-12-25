from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
from atlas_ucclient import Fault, Level, UserCenterClient, UserCenterFault, identity_headers

from ..errors import Forbidden, KmsError, Unauthorized, Unavailable

__all__ = ["AdminPrincipal", "AuthzCache", "Level", "UserCenterGateway"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AdminPrincipal:
    uid: UUID
    tenant_uuid: UUID
    name: str
    account: str
    key_all: Level = Level.NONE
    key_levels: dict[UUID, Level] = field(default_factory=dict)
    operations: frozenset[str] = frozenset()
    audit_op: str = "kms:audit"

    def level(self, key_uuid: UUID | None = None) -> Level:
        if key_uuid is None:
            return self.key_all
        return max(self.key_all, self.key_levels.get(key_uuid, Level.NONE))

    @property
    def can_audit(self) -> bool:
        return self.audit_op in self.operations

    @property
    def is_admin(self) -> bool:
        return (
            self.key_all >= Level.READ
            or any(lv >= Level.READ for lv in self.key_levels.values())
            or self.can_audit
        )

    def require(self, need: Level, key_uuid: UUID | None = None, *, what: str = "") -> None:
        if self.level(key_uuid) < need:
            scope = "「全部密钥」" if key_uuid is None else "这把密钥"
            raise Forbidden(
                "KEY_LEVEL_FORBIDDEN",
                f"{what or '这个操作'}要{scope}的「{need.text}」权限",
                need=need.name,
                scope="all" if key_uuid is None else "key",
            )

    def require_audit(self) -> None:
        if not self.can_audit:
            raise Forbidden(
                "PERMISSION_DENIED", f"看审计要操作码 {self.audit_op}", missing=[self.audit_op]
            )


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", fault.message)
        case Fault.APP_NOT_ENABLED | Fault.NOT_FOUND:
            return _not_admin()
    return KmsError("UC_REJECTED", f"用户中心拒绝了请求：{fault.message}")


def _not_admin() -> Forbidden:
    return Forbidden(
        "NOT_KMS_ADMIN", "你还没有开通密钥管理（只有系统租户里有「密钥」权限的人能用）"
    )


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        app_code: str,
        data_code: str,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.app_code = app_code
        self.data_code = data_code
        self._client = UserCenterClient(
            base_url, app_name="密钥管理", to_error=_error, timeout=timeout, transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def snapshot(self, uid: UUID, tid: UUID, audit_op: str) -> AdminPrincipal:
        client = self._client.acting(identity_headers(self.app_code, tid, uid))
        got = await client.authz(uid)
        if not got.can_access or got.tenant != tid:
            raise _not_admin()
        found = await client.accessible_by(self.data_code, uid)
        levels: dict[UUID, Level] = {}
        for data_id, level in found.items.items():
            try:
                levels[UUID(data_id)] = Level.of(level)
            except ValueError:
                logger.warning("「密钥」里有不是密钥编号的数据：%s", data_id)
        return AdminPrincipal(
            uid=uid,
            tenant_uuid=tid,
            name=got.name,
            account=got.account,
            key_all=Level.of(found.type_level),
            key_levels=levels,
            operations=got.operations,
            audit_op=audit_op,
        )

    async def register_key(self, uid: UUID, tid: UUID, key_uuid: UUID, code: str) -> None:
        client = self._client.acting(identity_headers(self.app_code, tid, uid))
        try:
            await client.register(self.data_code, str(key_uuid), code, uid)
        except Unavailable:
            raise
        except KmsError as exc:
            raise KmsError(
                "UC_REGISTER_FAILED", f"在用户中心登记这把密钥失败：{exc.message}"
            ) from exc


class AuthzCache:
    def __init__(self, uc: UserCenterGateway, *, ttl: float, audit_op: str) -> None:
        self.uc = uc
        self.ttl = ttl
        self.audit_op = audit_op
        self._cache: dict[tuple[UUID, UUID], tuple[float, AdminPrincipal]] = {}

    def forget(self, uid: UUID, tid: UUID) -> None:
        self._cache.pop((uid, tid), None)

    async def get(self, headers: Any) -> AdminPrincipal:
        try:
            uid = UUID(headers.get("x-uid") or "")
            tid = UUID(headers.get("x-tenant-id") or "")
        except ValueError as exc:
            raise Unauthorized("NOT_LOGGED_IN", "请先登录") from exc
        hit = self._cache.get((uid, tid))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        p = await self.uc.snapshot(uid, tid, self.audit_op)
        if not p.is_admin:
            raise Forbidden(
                "NOT_KMS_ADMIN", "你还没有「密钥」权限：请系统租户的管理员在用户中心给你授权"
            )
        if len(self._cache) > 5000:
            self._cache.clear()
        self._cache[(uid, tid)] = (time.monotonic() + self.ttl, p)
        return p
