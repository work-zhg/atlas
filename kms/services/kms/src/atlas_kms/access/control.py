"""AccessControl：每个请求先问它（c4-model/kms/code-access.html）。

加解密   caller(headers)：X-Caller-App 没写 401；写着 gateway、格式不对 403
         granted(caller, keys, op) 一次查出能用的几把；
         authorize(caller, key, op, granted)：这把密钥上没有「这个调用方 · 这种操作」403
管理     admin(headers) → AdminPrincipal；require / require_audit 判级别
"""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Forbidden, Unauthorized
from .admin import AdminPrincipal, AuthzCache
from .grants import GATEWAY, OP_TEXT, GrantService, Operation

__all__ = ["AccessControl", "CallerDenied"]

_CALLER = re.compile(r"^[a-z][a-z0-9-]{0,63}$")


class CallerDenied(Exception):
    """认调用方、查授权没过。error：对外的错误；reason：进审计的内部原因。"""

    def __init__(self, error: Unauthorized | Forbidden, reason: str) -> None:
        super().__init__(error.message)
        self.error = error
        self.reason = reason


class AccessControl:
    def __init__(self, session: AsyncSession, authz: AuthzCache | None = None) -> None:
        self.grants = GrantService(session)
        self._authz = authz

    @staticmethod
    def caller(headers: Any) -> str:
        raw = (headers.get("x-caller-app") or "").strip()
        if not raw:
            raise CallerDenied(
                Unauthorized("NO_CALLER", "没写调用方（请求头 X-Caller-App）"), "no_caller"
            )
        if raw == GATEWAY:
            # 人经 API 网关来的请求：永远不能加解密
            # （加解密接口本来就不在网关的路由表里，这是第二道）
            raise CallerDenied(
                Forbidden("GATEWAY_CANNOT_CRYPT", "经 API 网关来的请求不能加解密"), "gateway"
            )
        if not _CALLER.match(raw):
            raise CallerDenied(Forbidden("INVALID_CALLER", "调用方编码格式不对"), "invalid_caller")
        return raw

    async def granted(self, caller: str, key_uuids: Collection[UUID], op: Operation) -> set[UUID]:
        return await self.grants.granted_on(key_uuids, caller, op)

    @staticmethod
    def authorize(
        caller: str, key_uuid: UUID | None, code: str, op: Operation, granted: Collection[UUID]
    ) -> None:
        """key_uuid 为空 = 没有这个编码的密钥。

        和「没写在密钥上」回一样的话，不让人试探有哪些密钥。
        """
        if key_uuid is not None and key_uuid in granted:
            return
        raise CallerDenied(
            Forbidden(
                "NOT_GRANTED",
                f"调用方 {caller} 在密钥 {code} 上没有「{OP_TEXT[op]}」："
                "请密钥管理员在 kms-ui 里加上",
                caller=caller,
                key=code,
                operation=op.value,
            ),
            "not_granted" if key_uuid is not None else "key_not_found",
        )

    async def admin(self, headers: Any) -> AdminPrincipal:
        assert self._authz is not None
        return await self._authz.get(headers)
