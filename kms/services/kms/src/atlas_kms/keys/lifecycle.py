from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..material import MaterialVault
from .model import Key, KeyStatus, KeyVersion, RotationPolicy
from .repository import KeyRepository

__all__ = ["KeyLifecycle"]


class KeyLifecycle:
    def __init__(
        self,
        session: AsyncSession,
        vault: MaterialVault,
        policy: RotationPolicy,
        *,
        destroy_days: tuple[int, int] = (7, 30),
    ) -> None:
        self.session = session
        self.repo = KeyRepository(session)
        self.vault = vault
        self.policy = policy
        self.destroy_days = destroy_days

    async def _locked(self, key_uuid: UUID) -> Key:
        key = await self.repo.by_uuid(key_uuid, lock=True)
        if key is None:
            raise NotFound("KEY_NOT_FOUND", t("key.notFound"))
        return key

    @staticmethod
    def _version(key: Key, n: int) -> KeyVersion:
        v = key.version(n)
        if v is None:
            raise NotFound("VERSION_NOT_FOUND", t("version.notFound", key_code=key.code, n=n))
        return v

    async def create(self, code: str, purpose: str, actor: UUID | None, now: datetime) -> Key:
        key = Key.new(code, purpose, actor, now)
        if await self.repo.by_code(key.code) is not None:
            raise Conflict("KEY_EXISTS", t("key.exists", key_code=key.code))
        self.repo.add(key)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            raise Conflict("KEY_EXISTS", t("key.exists", key_code=key.code)) from exc
        await self.vault.new_material(key.key_uuid, 1)
        return key

    async def set_purpose(self, key_uuid: UUID, purpose: str) -> Key:
        key = await self._locked(key_uuid)
        key.purpose = (purpose or "").strip()[:200]
        return key

    async def rotate(self, key_uuid: UUID, now: datetime) -> tuple[Key, int, KeyVersion]:
        key = await self._locked(key_uuid)
        old = key.primary_version
        return key, old, await self._rotate(key, now)

    async def _rotate(self, key: Key, now: datetime) -> KeyVersion:
        new = key.rotate(now)
        await self.session.flush()
        await self.vault.new_material(key.key_uuid, new.version)
        return new

    async def set_key_status(self, key_uuid: UUID, enabled: bool) -> Key:
        key = await self._locked(key_uuid)
        status = KeyStatus.ENABLED if enabled else KeyStatus.DISABLED
        if key.status == status.value:
            raise Conflict(
                "KEY_STATE", t("key.alreadyEnabled") if enabled else t("key.alreadyDisabled")
            )
        key.status = status.value
        return key

    async def disable(
        self, key_uuid: UUID, n: int, actor: UUID | None, now: datetime
    ) -> tuple[Key, KeyVersion]:
        key = await self._locked(key_uuid)
        v = self._version(key, n)
        v.disable(actor, now)
        return key, v

    async def enable(
        self, key_uuid: UUID, n: int, actor: UUID | None, now: datetime
    ) -> tuple[Key, KeyVersion]:
        key = await self._locked(key_uuid)
        v = self._version(key, n)
        v.enable(actor, now)
        return key, v

    async def schedule_destroy(
        self, key_uuid: UUID, n: int, days: int, actor: UUID | None, now: datetime
    ) -> tuple[Key, KeyVersion]:
        lo, hi = self.destroy_days
        if not lo <= days <= hi:
            raise Invalid("DESTROY_DAYS", t("version.destroyDays", lo=lo, hi=hi))
        key = await self._locked(key_uuid)
        v = self._version(key, n)
        v.schedule_destroy(now + timedelta(days=days), actor, now)
        return key, v

    async def cancel_destroy(
        self, key_uuid: UUID, n: int, actor: UUID | None, now: datetime
    ) -> tuple[Key, KeyVersion]:
        key = await self._locked(key_uuid)
        v = self._version(key, n)
        v.cancel_destroy(actor, now)
        return key, v

    async def due_for_rotation(self, now: datetime) -> list[UUID]:
        return await self.repo.due_for_rotation(now - self.policy.period)

    async def rotate_if_due(
        self, key_uuid: UUID, now: datetime
    ) -> tuple[Key, int, KeyVersion] | None:
        key = await self.repo.by_uuid(key_uuid, lock=True)
        if key is None or not key.enabled:
            return None
        if not self.policy.due(key.primary().created_at, now):
            return None
        old = key.primary_version
        return key, old, await self._rotate(key, now)

    async def due_for_destroy(self, now: datetime) -> list[tuple[UUID, int]]:
        return await self.repo.due_for_destroy(now)

    async def destroy_if_due(self, key_uuid: UUID, n: int, now: datetime) -> Key | None:
        key = await self.repo.by_uuid(key_uuid, lock=True)
        if key is None or not await self.repo.mark_destroyed(key_uuid, n, now):
            return None
        await self.vault.destroy(key_uuid, n)
        return key
