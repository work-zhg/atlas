"""调用方与授权（c4-model/kms/code-access.html 的 CallerCode、Grant、Operation、GrantService）。

调用方 = 应用出站写的请求头 X-Caller-App（atlas、mcp-gateway、llm……），和平台内网传身份的约定一致。
KMS 不认识应用：调用方不单独登记、没有自己的表，建密钥时直接写上哪些调用方能做哪些操作，
之后在密钥上增删。一条授权 = 这把密钥 × 这个调用方 × 一种操作。

★ gateway 是保留编码：人经 API 网关来的请求带的就是它，永远不能加解密，也不能写到密钥上。
★ 密钥上的调用方是安全边界：每次加解密查库（唯一索引一次命中），去掉立刻生效。
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Invalid
from .models import Grant
from .repository import AccessRepository

__all__ = [
    "GATEWAY",
    "CallerCode",
    "GrantService",
    "Operation",
]

#: 人经 API 网关来的请求写的调用方
GATEWAY = "gateway"


class CallerCode(str):
    """调用方编码，就是请求头 X-Caller-App 的值：小写字母、数字、连字符，最长 64。

    KMS 不登记它，也不知道它属于哪个应用。
    """

    _FORMAT = re.compile(r"[a-z][a-z0-9-]{0,63}")

    __slots__ = ()

    @classmethod
    def well_formed(cls, text: str) -> bool:
        return cls._FORMAT.fullmatch(text) is not None

    @classmethod
    def parse(cls, text: str) -> CallerCode:
        """写到密钥上的编码；不能是 gateway。"""
        code = (text or "").strip()
        if code == GATEWAY:
            raise Invalid("RESERVED_CALLER", "gateway 是人经 API 网关来的请求，不能加解密")
        if not cls.well_formed(code):
            raise Invalid("INVALID_CALLER", f"调用方编码只能用小写字母、数字和连字符：{code!r}")
        return cls(code)


class Operation(StrEnum):
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
    REWRAP = "rewrap"
    DATA_KEY = "data_key"


OP_TEXT = {
    Operation.ENCRYPT: "加密",
    Operation.DECRYPT: "解密",
    Operation.REWRAP: "换新",
    Operation.DATA_KEY: "数据密钥",
}
_ORDER = list(Operation)


def sort_ops(ops: set[Operation] | list[Operation]) -> list[Operation]:
    return sorted(set(ops), key=_ORDER.index)


class GrantService:
    """密钥上的调用方：建密钥时一起写、之后增删。每条改动由入口记审计。"""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = AccessRepository(session)

    async def granted_on(
        self, key_uuids: Collection[UUID], caller: str, op: Operation
    ) -> set[UUID]:
        """这些密钥里，这个调用方能做这种操作的那几把，一次查完。"""
        return await self.repo.granted_on(key_uuids, caller, op.value)

    async def by_key(self, key_uuid: UUID) -> dict[str, list[Operation]]:
        return (await self.by_keys([key_uuid])).get(key_uuid, {})

    async def by_keys(self, key_uuids: list[UUID]) -> dict[UUID, dict[str, list[Operation]]]:
        acc: dict[UUID, dict[str, set[Operation]]] = {}
        for key_uuid, caller, op in await self.repo.list(key_uuids):
            acc.setdefault(key_uuid, {}).setdefault(caller, set()).add(Operation(op))
        return {k: {c: sort_ops(ops) for c, ops in sorted(m.items())} for k, m in acc.items()}

    async def callers(self) -> list[str]:
        """各密钥上出现过的调用方（去重）。KMS 没有单独的调用方清单，这就是全部。"""
        return await self.repo.callers()

    async def grant(
        self, key_uuid: UUID, wanted: Mapping[str, Collection[Operation]], actor: UUID | None
    ) -> dict[str, list[Operation]]:
        """给这几个调用方加上缺的操作，一次写完；已经有的不动。返回真正新加的。"""
        have = await self.by_key(key_uuid)
        added = _missing({CallerCode.parse(c): ops for c, ops in wanted.items()}, have)
        await self._add(key_uuid, added, actor)
        return added

    async def replace(
        self, key_uuid: UUID, wanted: dict[str, list[Operation]], actor: UUID | None
    ) -> tuple[dict[str, list[Operation]], dict[str, list[Operation]]]:
        """把这把密钥的调用方改成 wanted 的样子：算出差异，去掉的一次删、缺的一次加。
        返回（加了的，去掉的）。"""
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
    """want 里有、have 里没有的（按调用方排好）。"""
    out = {c: sort_ops(set(want[c]) - set(have.get(c, ()))) for c in sorted(want)}
    return {c: ops for c, ops in out.items() if ops}
