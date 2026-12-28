from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Forbidden, Unauthorized
from .admin import AdminPrincipal, AuthzCache
from .grants import GATEWAY, OP_TEXT, CallerCode, GrantService, Operation

__all__ = ["AccessControl", "CallerDenied"]


class CallerDenied(Exception):
    def __init__(self, error: Unauthorized | Forbidden, reason: str) -> None:
        super().__init__(error.message)
        self.error = error
        self.reason = reason


class AccessControl:
    def __init__(self, session: AsyncSession, authz: AuthzCache | None = None) -> None:
        self.grants = GrantService(session)
        self._authz = authz

    @staticmethod
    def caller(headers: Any) -> CallerCode:
        raw = (headers.get("x-caller-app") or "").strip()
        if not raw:
            raise CallerDenied(Unauthorized("NO_CALLER", "缺少请求头 X-Caller-App"), "no_caller")
        if raw == GATEWAY:
            raise CallerDenied(
                Forbidden("GATEWAY_CANNOT_CRYPT", "不支持经 API 网关加解密"), "gateway"
            )
        if not CallerCode.well_formed(raw):
            raise CallerDenied(Forbidden("INVALID_CALLER", "应用编码格式错误"), "invalid_caller")
        return CallerCode(raw)

    async def granted(
        self, callers: Collection[str], key_uuids: Collection[UUID]
    ) -> dict[tuple[str, Operation], set[UUID]]:
        return await self.grants.granted_on(key_uuids, callers)

    @staticmethod
    def authorize(
        caller: str, key_uuid: UUID | None, code: str, op: Operation, granted: Collection[UUID]
    ) -> None:
        if key_uuid is not None and key_uuid in granted:
            return
        raise CallerDenied(
            Forbidden(
                "NOT_GRANTED",
                f"应用 {caller} 没有密钥 {code} 的「{OP_TEXT[op]}」权限，请联系密钥管理员授权",
                caller=caller,
                key=code,
                operation=op.value,
            ),
            "not_granted" if key_uuid is not None else "key_not_found",
        )

    async def admin(self, headers: Any) -> AdminPrincipal:
        assert self._authz is not None
        return await self._authz.get(headers)
