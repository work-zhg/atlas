"""调用方与授权（c4-model/kms/code-access.html 的 CallerCode、Grant、Operation、GrantService）。

调用方 = 应用出站写的请求头 X-Caller-App（atlas、mcp-gateway、llm……），和平台内网传身份的约定一致。
KMS 不认识应用：调用方不单独登记、没有自己的表，建密钥时直接写上哪些调用方能做哪些操作，
之后在密钥上增删。一条授权 = 这把密钥 × 这个调用方 × 一种操作。

★ gateway 是保留编码：人经 API 网关来的请求带的就是它，永远不能加解密，也不能写到密钥上。
★ 密钥上的调用方是安全边界：每次加解密查库（唯一索引一次命中），去掉立刻生效。
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import Index, String, UniqueConstraint, delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, pk
from ..db.types import UTCDateTime, UUIDType, utcnow
from ..errors import Invalid

__all__ = [
    "GATEWAY",
    "Grant",
    "GrantService",
    "Operation",
    "parse_caller_code",
]

#: 人经 API 网关来的请求写的调用方
GATEWAY = "gateway"
_CALLER = re.compile(r"^[a-z][a-z0-9-]*$")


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


def parse_caller_code(text: str) -> str:
    """写到密钥上的调用方编码：小写字母、数字、连字符，最长 64；不能是 gateway。"""
    code = (text or "").strip()
    if code == GATEWAY:
        raise Invalid("RESERVED_CALLER", "gateway 是人经 API 网关来的请求，不能加解密")
    if not _CALLER.match(code) or len(code) > 64:
        raise Invalid("INVALID_CALLER", f"调用方编码只能用小写字母、数字和连字符：{code!r}")
    return code


class Grant(Base):
    """授权：一行一种操作。调用方没有表，直接存编码。"""

    __tablename__ = "kms_grant"
    __table_args__ = (
        # 加解密时按它查，一次唯一索引查询
        UniqueConstraint("key_uuid", "caller_code", "operation", name="uk_grant"),
        # 按调用方编码搜：它能用哪些密钥
        Index("ix_grant_caller", "caller_code"),
    )

    id: Mapped[int] = pk()
    grant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    key_uuid: Mapped[UUID] = mapped_column(UUIDType)
    caller_code: Mapped[str] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(16))
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


def sort_ops(ops: set[Operation] | list[Operation]) -> list[Operation]:
    return sorted(set(ops), key=_ORDER.index)


class GrantService:
    """密钥上的调用方：建密钥时一起写、之后增删。每条改动由入口记审计。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def has_grant(self, key_uuid: UUID, caller: str, op: Operation) -> bool:
        hit = await self.session.scalar(
            select(Grant.id).where(
                Grant.key_uuid == key_uuid,
                Grant.caller_code == caller,
                Grant.operation == op.value,
            )
        )
        return hit is not None

    async def by_key(self, key_uuid: UUID) -> dict[str, list[Operation]]:
        rows = (
            await self.session.execute(
                select(Grant.caller_code, Grant.operation)
                .where(Grant.key_uuid == key_uuid)
                .order_by(Grant.caller_code)
            )
        ).all()
        out: dict[str, set[Operation]] = {}
        for caller, op in rows:
            out.setdefault(caller, set()).add(Operation(op))
        return {c: sort_ops(ops) for c, ops in out.items()}

    async def by_keys(self, key_uuids: list[UUID]) -> dict[UUID, dict[str, list[Operation]]]:
        rows = (
            await self.session.execute(
                select(Grant.key_uuid, Grant.caller_code, Grant.operation).where(
                    Grant.key_uuid.in_(key_uuids)
                )
            )
        ).all()
        acc: dict[UUID, dict[str, set[Operation]]] = {}
        for key_uuid, caller, op in rows:
            acc.setdefault(key_uuid, {}).setdefault(caller, set()).add(Operation(op))
        return {k: {c: sort_ops(ops) for c, ops in sorted(m.items())} for k, m in acc.items()}

    async def callers(self) -> list[str]:
        """各密钥上出现过的调用方（去重）。KMS 没有单独的调用方清单，这就是全部。"""
        return list(
            await self.session.scalars(
                select(Grant.caller_code).distinct().order_by(Grant.caller_code)
            )
        )

    async def grant(
        self, key_uuid: UUID, caller: str, ops: list[Operation], actor: UUID | None
    ) -> list[Operation]:
        """加上缺的那几项，返回真正新加的。"""
        caller = parse_caller_code(caller)
        have = set((await self.by_key(key_uuid)).get(caller, []))
        added = sort_ops([op for op in ops if op not in have])
        for op in added:
            self.session.add(
                Grant(
                    grant_uuid=uuid4(),
                    key_uuid=key_uuid,
                    caller_code=caller,
                    operation=op.value,
                    created_by_uuid=actor,
                )
            )
        await self.session.flush()
        return added

    async def revoke(self, key_uuid: UUID, caller: str, ops: list[Operation]) -> list[Operation]:
        """去掉这几项，返回真正去掉的。"""
        have = set((await self.by_key(key_uuid)).get(caller, []))
        removed = sort_ops([op for op in ops if op in have])
        if removed:
            await self.session.execute(
                delete(Grant).where(
                    Grant.key_uuid == key_uuid,
                    Grant.caller_code == caller,
                    Grant.operation.in_([op.value for op in removed]),
                )
            )
        return removed

    async def replace(
        self, key_uuid: UUID, wanted: dict[str, list[Operation]], actor: UUID | None
    ) -> tuple[dict[str, list[Operation]], dict[str, list[Operation]]]:
        """把这把密钥的调用方改成 wanted 的样子：按差异逐条加、逐条去。返回（加了的，去掉的）。"""
        wanted = {parse_caller_code(c): sort_ops(ops) for c, ops in wanted.items() if ops}
        have = await self.by_key(key_uuid)
        added: dict[str, list[Operation]] = {}
        removed: dict[str, list[Operation]] = {}
        for caller in sorted(set(have) | set(wanted)):
            want = set(wanted.get(caller, []))
            cur = set(have.get(caller, []))
            if gone := sort_ops(cur - want):
                removed[caller] = await self.revoke(key_uuid, caller, gone)
            if new := sort_ops(want - cur):
                added[caller] = await self.grant(key_uuid, caller, new, actor)
        return added, removed
