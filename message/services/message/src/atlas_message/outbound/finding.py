from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Contact
from ..channels import (
    ChannelAdapter,
    ChannelUnavailable,
    Credential,
    CredentialRejected,
    LookupRefused,
)
from ..errors import MessageError
from ..inbound.model import Chat
from .model import Match, Miss

__all__ = ["Found", "Missing", "PeopleFinder", "Phones"]

FIND_WITHIN_S = 25.0

type Phones = Callable[[Collection[str]], Awaitable[dict[str, str | None]]]


@dataclass(frozen=True)
class Missing:
    kind: Miss
    reason: str


@dataclass
class Found:
    peers: dict[str, str] = field(default_factory=dict)
    missing: dict[str, Missing] = field(default_factory=dict)
    later: dict[str, str] = field(default_factory=dict)


class PeopleFinder:
    def __init__(self, session: AsyncSession, phones: Phones, *, keep: timedelta) -> None:
        self._session = session
        self._phones = phones
        self._keep = keep

    async def find(
        self,
        bot_uuid: UUID,
        adapter: ChannelAdapter,
        credential: Credential,
        uids: Collection[str],
        *,
        again: bool = False,
    ) -> Found:
        fresh, stale = await self._matches(bot_uuid, uids)
        if again:
            fresh, stale = {}, stale | fresh
        found = Found(peers=fresh)
        rest = [u for u in uids if u not in fresh]
        if not rest:
            return found
        verified = await self._verified(bot_uuid, rest)
        await self._session.commit()

        new: dict[str, str] = {}
        try:
            phones = await self._phones(rest)
        except MessageError as exc:
            self._later(found, rest, verified | stale, exc.message)
            return found
        name = adapter.spec.name
        until = time.monotonic() + FIND_WITHIN_S
        down: str | None = None
        # 逐个：渠道的接口一次只能查一个手机号；找到以后存下来，不会每次都查
        for uid in rest:
            if uid not in phones:
                found.missing[uid] = Missing(Miss.GONE, "用户中心里没有这个人，或者已经停用")
            elif uid in verified:
                new[uid] = verified[uid]
            elif not (phone := phones[uid]):
                found.missing[uid] = Missing(Miss.NO_PHONE, "用户中心里没有填手机号")
            elif down is not None or time.monotonic() > until:
                self._later(found, [uid], stale, down or "要找的人多，还没找完")
            else:
                try:
                    peer = await adapter.find(credential, phone)
                except ChannelUnavailable as exc:
                    down = str(exc)
                    self._later(found, [uid], stale, down)
                except (LookupRefused, CredentialRejected) as exc:
                    found.missing[uid] = Missing(Miss.REFUSED, str(exc))
                else:
                    if peer is None:
                        found.missing[uid] = Missing(
                            Miss.NOT_FOUND, f"{name}里没有用这个手机号的员工"
                        )
                    else:
                        new[uid] = peer
        found.peers |= new
        await self._save(bot_uuid, new, missing=found.missing)
        return found

    async def forget(self, bot_uuid: UUID, uids: Collection[str]) -> None:
        if uids:
            await self._session.execute(
                delete(Match).where(Match.bot_uuid == bot_uuid, Match.uid.in_(list(uids)))
            )

    async def _matches(
        self, bot_uuid: UUID, uids: Collection[str]
    ) -> tuple[dict[str, str], dict[str, str]]:
        rows = await self._session.scalars(
            select(Match).where(Match.bot_uuid == bot_uuid, Match.uid.in_(list(uids)))
        )
        since = utcnow() - self._keep
        fresh: dict[str, str] = {}
        stale: dict[str, str] = {}
        for m in rows:
            if m.external_id is None:
                continue
            (fresh if m.created_at > since else stale)[m.uid] = m.external_id
        return fresh, stale

    async def _verified(self, bot_uuid: UUID, uids: Collection[str]) -> dict[str, str]:
        rows = await self._session.execute(
            select(Contact.uid, Contact.external_id)
            .join(Chat, Chat.peer_id == Contact.external_id)
            .where(Chat.bot_uuid == bot_uuid, Chat.kind == "single", Contact.uid.in_(list(uids)))
        )
        return {uid: external_id for uid, external_id in rows if uid is not None}

    @staticmethod
    def _later(found: Found, uids: Collection[str], known: dict[str, str], reason: str) -> None:
        for uid in uids:
            if uid in known:
                found.peers[uid] = known[uid]
            else:
                found.later[uid] = reason

    async def _save(
        self, bot_uuid: UUID, new: dict[str, str], *, missing: dict[str, Missing]
    ) -> None:
        await self.forget(bot_uuid, [*new, *missing])
        try:
            async with self._session.begin_nested():
                self._session.add_all(
                    Match(bot_uuid=bot_uuid, uid=uid, external_id=peer) for uid, peer in new.items()
                )
                self._session.add_all(
                    Match(bot_uuid=bot_uuid, uid=uid, miss=m.kind.value, error=m.reason)
                    for uid, m in missing.items()
                )
        except IntegrityError:
            return
