from __future__ import annotations

from enum import StrEnum

from atlas_base import utcnow
from atlas_tenancy import TenantScope
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NotFound
from ..i18n import t
from ..settings import MessageSettings
from .codes import CODE_LENGTH, VerifyCodes
from .model import Contact

__all__ = ["AccountService", "Verified"]


class Verified(StrEnum):
    OK = "ok"
    WRONG = "wrong"
    BLOCKED = "blocked"


class AccountService:
    def __init__(
        self, session: AsyncSession, codes: VerifyCodes, settings: MessageSettings
    ) -> None:
        self._session = session
        self._codes = codes
        self._settings = settings

    async def who(self, channel: str, org_id: str, external_id: str, name: str) -> Contact:
        contact = await self._session.scalar(
            select(Contact).where(
                Contact.channel == channel,
                Contact.org_id == org_id,
                Contact.external_id == external_id,
            )
        )
        if contact is None:
            contact = Contact(
                channel=channel, org_id=org_id, external_id=external_id, display_name=name
            )
            self._session.add(contact)
            await self._session.flush()
        elif name and contact.display_name != name:
            contact.display_name = name
        return contact

    @staticmethod
    def looks_like_code(text: str) -> bool:
        return len(text) == CODE_LENGTH and text.isascii() and text.isdigit()

    async def verify(self, contact: Contact, code: str) -> Verified:
        tenant = TenantScope.require()
        s = self._settings
        if await self._codes.blocked(tenant, contact.account_uuid, max_wrong=s.code_max_wrong):
            return Verified.BLOCKED
        uid = await self._codes.redeem(tenant, contact.channel, code)
        if uid is None:
            await self._codes.wrong(tenant, contact.account_uuid, ttl_s=s.code_ttl_s)
            return Verified.WRONG
        await self._unlink(uid, contact.channel)
        contact.uid, contact.verified_at = uid, utcnow()
        await self._session.flush()
        return Verified.OK

    async def mine(self, uid: str) -> dict[str, Contact]:
        rows = await self._session.scalars(select(Contact).where(Contact.uid == uid))
        return {c.channel: c for c in rows}

    async def begin_verify(self, uid: str, channel: str) -> str:
        return await self._codes.issue(
            TenantScope.require(), channel, uid, ttl_s=self._settings.code_ttl_s
        )

    async def unlink(self, uid: str, channel: str) -> None:
        if not await self._unlink(uid, channel):
            raise NotFound("ACCOUNT_NOT_LINKED", t("account.notLinked"))

    async def _unlink(self, uid: str, channel: str) -> bool:
        done = await self._session.execute(
            update(Contact)
            .where(Contact.uid == uid, Contact.channel == channel)
            .values(uid=None, verified_at=None)
        )
        return bool(done.rowcount)  # type: ignore[attr-defined]
