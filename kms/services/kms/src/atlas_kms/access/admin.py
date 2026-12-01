"""管理员（c4-model/kms/code-access.html 的 AdminPrincipal、AdminLevel、AuthzCache、
UserCenterGateway）。

管理请求来自经 API 网关打开 kms-ui 的人：身份取网关写的 X-Uid、X-Tenant-Id，授权快照向用户中心取、
缓存 30 秒。

    能不能进   必须是系统租户里的人：kms 在用户中心是「仅系统租户」的应用，
              别的租户的人 can_access 为假。
              只看数据编码的话，任何租户的管理员都能在自己租户里给自己授「密钥」
    级别       「密钥」数据编码（KmsKey），按单把密钥（数据 id = key_uuid）
              或「全部密钥」授，取高的：
              只读能看；读写能建、轮换、改调用方、停用版本；Owner 能停用整把密钥、计划销毁、换根。
              建密钥要「全部密钥」读写，换根要「全部密钥」Owner
    看审计     操作码 kms:audit（内置角色「密钥审计员」）：看的人不一定能改

★ 管理员权限晚 30 秒生效可以接受；密钥上的调用方是安全边界，KMS 每次查库。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any
from uuid import UUID

import httpx

from ..errors import Forbidden, KmsError, Unauthorized, Unavailable

__all__ = ["AdminLevel", "AdminPrincipal", "AuthzCache", "UserCenterGateway"]

logger = logging.getLogger(__name__)


class AdminLevel(IntEnum):
    NONE = 0
    READ = 1
    WRITE = 2
    OWNER = 3

    @classmethod
    def parse(cls, value: Any) -> AdminLevel:
        return cls.__members__.get(str(value or "NONE").upper(), cls.NONE)


LEVEL_TEXT = {AdminLevel.READ: "只读", AdminLevel.WRITE: "读写", AdminLevel.OWNER: "Owner"}


@dataclass(frozen=True)
class AdminPrincipal:
    uid: UUID
    tenant_uuid: UUID
    name: str
    account: str
    #: 「全部密钥」的级别
    key_all: AdminLevel = AdminLevel.NONE
    #: 单把密钥的级别（只列授给单把密钥的）
    key_levels: dict[UUID, AdminLevel] = field(default_factory=dict)
    operations: frozenset[str] = frozenset()
    audit_op: str = "kms:audit"

    def level(self, key_uuid: UUID | None = None) -> AdminLevel:
        """对单把密钥：它自己的和「全部密钥」取高的；不给密钥：「全部密钥」的。"""
        if key_uuid is None:
            return self.key_all
        return max(self.key_all, self.key_levels.get(key_uuid, AdminLevel.NONE))

    @property
    def can_audit(self) -> bool:
        return self.audit_op in self.operations

    @property
    def is_admin(self) -> bool:
        """能进 kms-ui：对至少一把密钥只读，或者能看审计。"""
        return (
            self.key_all >= AdminLevel.READ
            or any(lv >= AdminLevel.READ for lv in self.key_levels.values())
            or self.can_audit
        )

    def require(self, need: AdminLevel, key_uuid: UUID | None = None, *, what: str = "") -> None:
        if self.level(key_uuid) < need:
            scope = "「全部密钥」" if key_uuid is None else "这把密钥"
            raise Forbidden(
                "KEY_LEVEL_FORBIDDEN",
                f"{what or '这个操作'}要{scope}的「{LEVEL_TEXT[need]}」权限",
                need=need.name,
                scope="all" if key_uuid is None else "key",
            )

    def require_audit(self) -> None:
        if not self.can_audit:
            raise Forbidden(
                "PERMISSION_DENIED", f"看审计要操作码 {self.audit_op}", missing=[self.audit_op]
            )


class UserCenterGateway:
    """用户中心开放接口（内网请求头：调用方是 kms 这个应用）。"""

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
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, trust_env=False
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self, uid: UUID, tid: UUID) -> dict[str, str]:
        return {"X-Caller-App": self.app_code, "X-Tenant-Id": str(tid), "X-Uid": str(uid)}

    async def _call(
        self, method: str, path: str, uid: UUID, tid: UUID, **kw: Any
    ) -> httpx.Response:
        try:
            r = await self._http.request(
                method, f"/open/v1{path}", headers=self._headers(uid, tid), **kw
            )
        except httpx.HTTPError as exc:
            raise Unavailable("UC_UNAVAILABLE", "用户中心暂时连不上") from exc
        if r.status_code >= 500:
            raise Unavailable("UC_UNAVAILABLE", "用户中心暂时不可用")
        return r

    async def snapshot(self, uid: UUID, tid: UUID, audit_op: str) -> AdminPrincipal:
        r = await self._call("GET", f"/users/{uid}/authz", uid, tid)
        if r.status_code >= 400:
            # 没开通 kms、租户不对、人不存在：一律当作「不是密钥管理员」
            raise Forbidden(
                "NOT_KMS_ADMIN", "你还没有开通密钥管理（只有系统租户里有「密钥」权限的人能用）"
            )
        snap = r.json()
        if not snap.get("can_access") or snap.get("user", {}).get("tenant_id") != str(tid):
            raise Forbidden(
                "NOT_KMS_ADMIN", "你还没有开通密钥管理（只有系统租户里有「密钥」权限的人能用）"
            )
        key_all, levels = await self._levels(uid, tid)
        user = snap.get("user") or {}
        return AdminPrincipal(
            uid=uid,
            tenant_uuid=tid,
            name=user.get("name") or "",
            account=user.get("account") or "",
            key_all=key_all,
            key_levels=levels,
            operations=frozenset(snap.get("permissions") or ()),
            audit_op=audit_op,
        )

    async def _levels(self, uid: UUID, tid: UUID) -> tuple[AdminLevel, dict[UUID, AdminLevel]]:
        """一次取齐：编码级授权（「全部密钥」）+ 授给单把密钥的。"""
        levels: dict[UUID, AdminLevel] = {}
        key_all = AdminLevel.NONE
        page = 1
        while True:
            r = await self._call(
                "GET",
                "/data-permissions/accessible",
                uid,
                tid,
                params={
                    "data_code": self.data_code,
                    "user_id": str(uid),
                    "min": "READ",
                    "scope": "data",
                    "page": page,
                    "size": 500,
                },
            )
            if r.status_code >= 400:
                # 数据编码还没登记进用户中心：当作没有任何密钥权限
                logger.warning("取「密钥」数据权限失败（%s）：%s", r.status_code, r.text[:200])
                return AdminLevel.NONE, {}
            data = r.json()
            key_all = AdminLevel.parse(data.get("type_permission"))
            for item in data.get("items") or []:
                try:
                    levels[UUID(item["data_id"])] = AdminLevel.parse(item.get("permission"))
                except (KeyError, ValueError):
                    continue
            if page * 500 >= int(data.get("total") or 0):
                return key_all, levels
            page += 1

    async def register_key(self, uid: UUID, tid: UUID, key_uuid: UUID, code: str) -> None:
        """在用户中心登记这把密钥（数据对象），建的人是它的 Owner —— 之后才能按单把密钥授权。
        用户中心规定数据的第一条授权必须有 Owner。"""
        r = await self._call(
            "POST",
            "/data-permissions/batch",
            uid,
            tid,
            json={
                "data_code": self.data_code,
                "data_id": str(key_uuid),
                "data_name": code,
                "grants": [{"permission": "OWNER", "subject_type": "USER", "subject_id": str(uid)}],
            },
        )
        if r.status_code >= 400:
            raise KmsError(
                "UC_REGISTER_FAILED",
                f"在用户中心登记这把密钥失败（{r.status_code}）：{_message(r)}",
            )


def _message(r: httpx.Response) -> str:
    try:
        return str(r.json().get("message") or r.text[:200])
    except ValueError:
        return r.text[:200]


class AuthzCache:
    """每个请求解析出管理员：网关写的身份头 → 用户中心的授权快照（按（人，租户）缓存）。"""

    def __init__(self, uc: UserCenterGateway, *, ttl: float, audit_op: str) -> None:
        self.uc = uc
        self.ttl = ttl
        self.audit_op = audit_op
        self._cache: dict[tuple[UUID, UUID], tuple[float, AdminPrincipal]] = {}

    def forget(self, uid: UUID, tid: UUID) -> None:
        """建了密钥以后：建的人成了它的 Owner，下次请求重新取快照。"""
        self._cache.pop((uid, tid), None)

    async def get(self, headers: Any) -> AdminPrincipal:
        try:
            uid = UUID(headers.get("x-uid") or "")
            tid = UUID(headers.get("x-tenant-id") or "")
        except ValueError as exc:
            # 没有身份头 = 没经网关登录：前端跳统一登录页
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
