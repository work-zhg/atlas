from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Invalid
from ..i18n import t
from .models import Grant
from .repository import AccessRepository

__all__ = [
    "GATEWAY",
    "CallerCode",
    "GrantService",
    "Operation",
]

GATEWAY = "gateway"


class CallerCode(str):
    _FORMAT = re.compile(r"[a-z][a-z0-9-]{0,63}")

    __slots__ = ()

    @classmethod
    def well_formed(cls, text: str) -> bool:
        return cls._FORMAT.fullmatch(text) is not None

    @classmethod
    def parse(cls, text: str) -> CallerCode:
        code = (text or "").strip()
        if code == GATEWAY:
            raise Invalid("RESERVED_CALLER", t("access.reservedCaller"))
        if not cls.well_formed(code):
            raise Invalid("INVALID_CALLER", t("access.callerFormat", code=repr(code)))
        return cls(code)


class Operation(StrEnum):
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
    REWRAP = "rewrap"
    DATA_KEY = "data_key"


OP_TEXT = {
    Operation.ENCRYPT: t("operation.encrypt"),
    Operation.DECRYPT: t("operation.decrypt"),
    Operation.REWRAP: t("operation.rewrap"),
    Operation.DATA_KEY: t("operation.dataKey"),
}
_ORDER = list(Operation)


def sort_ops(ops: set[Operation] | list[Operation]) -> list[Operation]:
    return sorted(set(ops), key=_ORDER.index)


class GrantService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = AccessRepository(session)

    async def granted_on(
        self, key_uuids: Collection[UUID], callers: Collection[str]
    ) -> dict[tuple[str, Operation], set[UUID]]:
        out: dict[tuple[str, Operation], set[UUID]] = {}
        for key_uuid, caller, op in await self.repo.granted_on(key_uuids, callers):
            out.setdefault((caller, Operation(op)), set()).add(key_uuid)
        return out

    async def by_key(self, key_uuid: UUID) -> dict[str, list[Operation]]:
        return (await self.by_keys([key_uuid])).get(key_uuid, {})

    async def by_keys(self, key_uuids: list[UUID]) -> dict[UUID, dict[str, list[Operation]]]:
        acc: dict[UUID, dict[str, set[Operation]]] = {}
        for key_uuid, caller, op in await self.repo.list(key_uuids):
            acc.setdefault(key_uuid, {}).setdefault(caller, set()).add(Operation(op))
        return {k: {c: sort_ops(ops) for c, ops in sorted(m.items())} for k, m in acc.items()}

    async def callers(self) -> list[str]:
        return await self.repo.callers()

    async def grant(
        self, key_uuid: UUID, wanted: Mapping[str, Collection[Operation]], actor: UUID | None
    ) -> dict[str, list[Operation]]:
        have = await self.by_key(key_uuid)
        added = _missing({CallerCode.parse(c): ops for c, ops in wanted.items()}, have)
        await self._add(key_uuid, added, actor)
        return added

    async def replace(
        self, key_uuid: UUID, wanted: dict[str, list[Operation]], actor: UUID | None
    ) -> tuple[dict[str, list[Operation]], dict[str, list[Operation]]]:
        wanted = {CallerCode.parse(c): sort_ops(ops) for c, ops in wanted.items() if ops}
        have = await self.by_key(key_uuid)
        added, removed = _missing(wanted, have), _missing(have, wanted)
        if removed:
            pairs = [(caller, op.value) for caller, ops in removed.items() for op in ops]
            await self.repo.delete(key_uuid, pairs)
        await self._add(key_uuid, added, actor)
        return added, removed

    async def _add(
        self, key_uuid: UUID, added: Mapping[str, Collection[Operation]], actor: UUID | None
    ) -> None:
        await self.repo.add(
            Grant(
                grant_uuid=uuid4(),
                key_uuid=key_uuid,
                caller_code=caller,
                operation=op.value,
                created_by_uuid=actor,
            )
            for caller, ops in added.items()
            for op in ops
        )


def _missing(
    want: Mapping[str, Collection[Operation]], have: Mapping[str, Collection[Operation]]
) -> dict[str, list[Operation]]:
    out = {c: sort_ops(set(want[c]) - set(have.get(c, ()))) for c in sorted(want)}
    return {c: ops for c, ops in out.items() if ops}
