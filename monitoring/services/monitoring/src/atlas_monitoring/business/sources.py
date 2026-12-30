from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from ..errors import Conflict, Unavailable
from ..i18n import t
from .freshness import Freshness
from .model import Source
from .query import FRESHNESS
from .warehouse import Login, TenantWarehouse, Unreadable

__all__ = ["Registration", "SourceService"]


@dataclass(frozen=True)
class Registration:
    provider: str
    login: Login


class SourceService:
    def __init__(
        self,
        sessions: Sessions,
        kms: KmsClient,
        warehouse: TenantWarehouse,
        *,
        kms_key: str,
    ) -> None:
        self._sessions = sessions
        self._kms = kms
        self._warehouse = warehouse
        self._kms_key = kms_key

    async def register(self, given: Registration) -> UUID:
        login = given.login
        try:
            async with self._warehouse.open(login) as db:
                fresh = Freshness.read(await db.rows(FRESHNESS))
        except Unreadable as exc:
            raise Unavailable("SOURCE_TEST_FAILED", exc.cause) from exc
        try:
            password_kms = await self._kms.encrypt(self._kms_key, login.password)
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", t("business.kmsBusy")) from exc
        async with self._sessions() as s, s.begin():
            row = await s.scalar(select(Source).with_for_update())
            if row is None:
                row = Source(data_dates=fresh.saved())
                s.add(row)
            row.provider = given.provider
            row.host, row.port = login.host, login.port
            row.database, row.account = login.database, login.account
            row.password_kms = password_kms
            row.failures, row.problem, row.next_try_at = 0, None, None
            await s.flush()
            return row.source_uuid

    async def revoke(self) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(delete(Source))

    async def find(self) -> Source | None:
        async with self._sessions() as s:
            return await s.scalar(select(Source))

    async def require(self) -> Source:
        found = await self.find()
        if found is None:
            raise Conflict("BUSINESS_NOT_READY", t("business.notReady"))
        return found

    @staticmethod
    async def lock(session: AsyncSession) -> Source:
        found = await session.scalar(select(Source).with_for_update())
        if found is None:
            raise Conflict("BUSINESS_NOT_READY", t("business.notReady"))
        return found

    @staticmethod
    async def rules_changed(session: AsyncSession) -> None:
        await session.execute(
            update(Source).values(rules_revision=Source.rules_revision + 1, next_try_at=None)
        )

    async def login(self, source: Source) -> Login:
        try:
            password = await self._kms.decrypt(source.password_kms)
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", t("business.kmsBusy")) from exc
        return Login(source.host, source.port, source.database, source.account, password)
