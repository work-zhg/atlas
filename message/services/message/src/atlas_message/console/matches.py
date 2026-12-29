from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from atlas_ucclient import UserInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl
from ..accounts import Contact
from ..bots import Bot, CredentialVault
from ..channels import ChannelRegistry
from ..errors import Conflict, Unavailable
from ..i18n import t
from ..inbound import Chat
from ..outbound import Match, Miss, PeopleFinder

__all__ = ["MatchBoard", "MatchFilter", "MatchPage", "MatchRow", "MatchState"]

SEARCH_LIMIT = 200

ADVICE = {
    Miss.GONE: t("match.checkStatus"),
    Miss.NO_PHONE: t("match.addPhone"),
    Miss.NOT_FOUND: t("match.checkChannel"),
    Miss.REFUSED: t("match.checkBot"),
}


class MatchFilter(StrEnum):
    ALL = "all"
    MATCHED = "matched"
    UNMATCHED = "unmatched"


class MatchState(StrEnum):
    VERIFIED = "verified"
    MATCHED = "matched"
    UNMATCHED = "unmatched"
    PENDING = "pending"


@dataclass(frozen=True)
class MatchRow:
    uid: str
    name: str
    dept: str | None
    phone: str | None
    state: MatchState
    reason: str | None
    advice: str | None
    checked_at: datetime | None


@dataclass(frozen=True)
class MatchPage:
    items: list[MatchRow]
    total: int


class MatchBoard:
    def __init__(
        self,
        session: AsyncSession,
        access: AccessControl,
        channels: ChannelRegistry,
        vault: CredentialVault,
        finder: PeopleFinder,
    ) -> None:
        self._session = session
        self._access = access
        self._channels = channels
        self._vault = vault
        self._finder = finder

    async def page(self, bot: Bot, *, show: MatchFilter, q: str, page: int, size: int) -> MatchPage:
        q = q.strip()
        if show is MatchFilter.ALL:
            staff, total = await self._access.staff(q, page=page, size=size)
            return MatchPage(await self._rows(bot, staff), total)
        uids = await self._uids(bot, matched=show is MatchFilter.MATCHED)
        if q:
            found, _ = await self._access.staff(q, page=1, size=SEARCH_LIMIT)
            uids &= {u["id"] for u in found}
        picked = sorted(uids)[(page - 1) * size : page * size]
        known = {u["id"]: u for u in await self._access.people(picked)}
        return MatchPage(
            await self._rows(bot, [known.get(uid) or uid for uid in picked]), len(uids)
        )

    async def refresh(self, bot: Bot, uids: Collection[str]) -> list[MatchRow]:
        if not bot.usable:
            raise Conflict("BOT_NOT_READY", bot.problem or t("bot.disabled"))
        credential = await self._vault.open(bot)
        if credential is None:
            raise Unavailable("KMS_UNAVAILABLE", t("bot.kmsUnavailable"))
        wanted = list(dict.fromkeys(uids))
        found = await self._finder.find(
            bot.bot_uuid, self._channels.get(bot.channel), credential, wanted, again=True
        )
        if found.later:
            raise Unavailable("CHANNEL_UNAVAILABLE", next(iter(found.later.values())), public=True)
        known = {u["id"]: u for u in await self._access.people(wanted)}
        return await self._rows(bot, [known.get(uid) or uid for uid in wanted])

    async def _uids(self, bot: Bot, *, matched: bool) -> set[str]:
        verified = set(await self._verified(bot))
        rows = await self._session.scalars(
            select(Match.uid).where(
                Match.bot_uuid == bot.bot_uuid,
                Match.external_id.is_not(None) if matched else Match.external_id.is_(None),
            )
        )
        return set(rows) | verified if matched else set(rows) - verified

    async def _verified(self, bot: Bot, uids: Collection[str] | None = None) -> dict[str, datetime]:
        stmt = (
            select(Contact.uid, Contact.verified_at)
            .join(Chat, Chat.peer_id == Contact.external_id)
            .where(
                Chat.bot_uuid == bot.bot_uuid,
                Chat.kind == "single",
                Contact.channel == bot.channel,
                Contact.uid.is_not(None),
            )
        )
        if uids is not None:
            stmt = stmt.where(Contact.uid.in_(list(uids)))
        return {uid: at for uid, at in await self._session.execute(stmt)}

    async def _rows(self, bot: Bot, people: Sequence[UserInfo | str]) -> list[MatchRow]:
        uids = [p if isinstance(p, str) else p["id"] for p in people]
        if not uids:
            return []
        rows = await self._session.scalars(
            select(Match).where(Match.bot_uuid == bot.bot_uuid, Match.uid.in_(uids))
        )
        matches = {m.uid: m for m in rows}
        verified = await self._verified(bot, uids)
        phones = await self._access.phones(uids)
        depts = await self._access.dept_names()
        return [
            _row(p, matches, verified, phones.get(uid), depts)
            for uid, p in zip(uids, people, strict=True)
        ]


def _row(
    person: UserInfo | str,
    matches: dict[str, Match],
    verified: dict[str, datetime],
    phone: str | None,
    depts: dict[str, str],
) -> MatchRow:
    name: str
    if isinstance(person, str):
        uid, name, dept = person, t("person.deleted"), None
    else:
        uid, name, dept = person["id"], person["name"], depts.get(person["dept_id"] or "")
    match = matches.get(uid)
    state, reason, advice, at = MatchState.PENDING, None, None, None
    if uid in verified:
        state, at = MatchState.VERIFIED, verified[uid]
    elif match is not None:
        at = match.created_at
        state = MatchState.MATCHED
        if match.miss is not None:
            state, reason = MatchState.UNMATCHED, match.problem
            advice = ADVICE[Miss(match.miss)]
    return MatchRow(uid, name, dept, _masked(phone), state, reason, advice, at)


def _masked(phone: str | None) -> str | None:
    if not phone:
        return None
    return f"{phone[:3]}****{phone[-4:]}" if len(phone) >= 11 else "****"
