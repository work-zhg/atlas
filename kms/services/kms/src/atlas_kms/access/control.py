from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Forbidden, Unauthorized
from ..i18n import t
from .grants import GATEWAY, OP_TEXT, CallerCode, GrantService, Operation

__all__ = ["AccessControl", "CallerDenied"]


class CallerDenied(Exception):
    def __init__(self, error: Unauthorized | Forbidden, reason: str) -> None:
        super().__init__(error.message)
        self.error = error
        self.reason = reason


class AccessControl:
    def __init__(self, session: AsyncSession) -> None:
        self.grants = GrantService(session)

    @staticmethod
    def caller(headers: Any) -> CallerCode:
        raw = (headers.get("x-caller-app") or "").strip()
        if not raw:
            raise CallerDenied(Unauthorized("NO_CALLER", t("access.noCaller")), "no_caller")
        if raw == GATEWAY:
            raise CallerDenied(Forbidden("GATEWAY_CANNOT_CRYPT", t("access.gateway")), "gateway")
        if not CallerCode.well_formed(raw):
            raise CallerDenied(Forbidden("INVALID_CALLER", t("access.badCaller")), "invalid_caller")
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
                t("access.notGranted", caller=caller, code=code, op_text=OP_TEXT[op]),
                caller=caller,
                key=code,
                operation=op.value,
            ),
            "not_granted" if key_uuid is not None else "key_not_found",
        )
