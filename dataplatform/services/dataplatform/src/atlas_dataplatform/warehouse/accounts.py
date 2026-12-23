"""平台自己的三个账号。密码 bootstrap 时生成，KMS 加密存在 dp_warehouse_account；用的时候才解密。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_kmsclient import KmsClient, KmsError
from atlas_servicekit import UUIDType
from sqlalchemy import Text, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..db.session import Sessions
from .model import WarehouseError, WarehouseErrorKind, WarehouseRole

__all__ = ["AccountStore", "Accounts", "FixedAccounts", "WarehouseAccount"]


class WarehouseAccountRow(Timestamps, Base):
    __tablename__ = "dp_warehouse_account"

    id: Mapped[int] = pk()
    account_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: sync / transform / admin
    role: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    password_kms: Mapped[str] = mapped_column(Text, nullable=False)


@dataclass(frozen=True)
class WarehouseAccount:
    account: str
    password: str

    def __repr__(self) -> str:
        return f"WarehouseAccount({self.account})"


class Accounts(Protocol):
    async def get(self, role: WarehouseRole) -> WarehouseAccount: ...


class FixedAccounts:
    """给定的账号（测试、bootstrap 用）。"""

    def __init__(self, accounts: Mapping[WarehouseRole, WarehouseAccount]) -> None:
        self._accounts = accounts

    async def get(self, role: WarehouseRole) -> WarehouseAccount:
        return self._accounts[role]


class AccountStore:
    def __init__(self, sessions: Sessions, kms: KmsClient, *, kms_key: str) -> None:
        self._sessions = sessions
        self._kms = kms
        self._kms_key = kms_key

    async def get(self, role: WarehouseRole) -> WarehouseAccount:
        async with self._sessions() as s:
            row = await s.scalar(
                select(WarehouseAccountRow).where(WarehouseAccountRow.role == role.value)
            )
        if row is None:
            raise WarehouseError(
                WarehouseErrorKind.AUTH,
                "分析库还没有初始化：先跑 python -m atlas_dataplatform bootstrap",
            )
        try:
            password = (await self._kms.decrypt(row.password_kms)).get_secret_value()
        except KmsError as exc:
            raise WarehouseError(
                WarehouseErrorKind.UNREACHABLE, "分析库账号的密码暂时解不开（密钥管理不可用）"
            ) from exc
        return WarehouseAccount(row.account, password)

    async def saved(self) -> bool:
        """三个账号都存过了：初始化已经做过。"""
        async with self._sessions() as s:
            roles = set(await s.scalars(select(WarehouseAccountRow.role)))
        return roles >= {r.value for r in WarehouseRole}

    async def save(self, accounts: Mapping[WarehouseRole, WarehouseAccount]) -> None:
        roles = list(accounts)
        sealed = await self._kms.encrypt_many(self._kms_key, [accounts[r].password for r in roles])
        now = utcnow()
        rows = [
            {
                "account_uuid": uuid7(),
                "role": role.value,
                "account": accounts[role].account,
                "password_kms": cipher,
                "created_at": now,
                "updated_at": now,
            }
            for role, cipher in zip(roles, sealed, strict=True)
        ]
        stmt = insert(WarehouseAccountRow).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[WarehouseAccountRow.role],
            set_={
                "account": stmt.excluded.account,
                "password_kms": stmt.excluded.password_kms,
                "updated_at": stmt.excluded.updated_at,
            },
        )
        async with self._sessions() as s:
            await s.execute(stmt)
            await s.commit()
