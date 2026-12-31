from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx
from atlas_base import localize
from atlas_servicekit import ErrorBody, internal_client
from atlas_tenancy import TenantScope
from atlas_ucclient import UserCenterClient, identity_headers

from ..errors import Conflict, MonitoringError, Unavailable
from ..i18n import t
from ..settings import MonitoringSettings
from .message import Words, split_link
from .model import ChannelKind

__all__ = ["BotView", "MessengerService", "Notice", "NoticeResult", "Person", "PersonResult"]

logger = logging.getLogger(__name__)

TIMEOUT_S = 15
FOUND_MAX = 20
TEXT_MAX = 20_000


@dataclass(frozen=True)
class Person:
    uid: str
    name: str
    account: str = ""


@dataclass(frozen=True)
class PersonResult:
    uid: str
    status: str
    reason: str | None


@dataclass(frozen=True)
class NoticeResult:
    status: str
    reason: str | None
    people: list[PersonResult]


@dataclass(frozen=True)
class BotView:
    uuid: UUID
    status: str
    name: str | None = None
    channel_name: str | None = None
    reason: str | None = None


type Notice = tuple[Sequence[str], Words, str]

_KINDS = {ChannelKind.BOT: "group", ChannelKind.PERSON: "app"}


class _Rejected(MonitoringError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__("MESSAGE_REJECTED", message)
        self.status_code = status


class MessengerService:
    def __init__(
        self,
        settings: MonitoringSettings,
        uc: UserCenterClient,
        *,
        message_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._http = internal_client("message", timeout=TIMEOUT_S, transport=message_transport)
        self._uc = uc

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def open(self) -> bool:
        return bool(self._settings.message_url)

    def _require(self) -> None:
        if not self.open:
            raise Conflict("MESSAGE_CLOSED", t("messaging.notConnected"))

    async def selectable(self, kind: ChannelKind, q: str) -> tuple[list[BotView], int]:
        query = urlencode({"kind": _KINDS[kind], "q": q, "size": FOUND_MAX})
        found = await self._call("GET", f"/bots/selectable?{query}")
        return [_view(b) for b in found["items"]], int(found["total"])

    async def views(self, bots: Collection[UUID]) -> dict[UUID, BotView]:
        if not bots or not self.open:
            return {}
        try:
            found = await self._bots(bots)
        except Unavailable:
            return {}
        return {b: found.get(b) or BotView(b, "deleted") for b in bots}

    async def ready(self, bot: UUID, kind: ChannelKind) -> None:
        self._require()
        found = await self._call("POST", "/bots/batch", {"ids": [str(bot)]})
        if not found or found[0]["kind"] != _KINDS[kind] or found[0]["status"] != "ready":
            raise Conflict("BOT_UNAVAILABLE", t("messaging.botUnavailable"))

    async def _bots(self, bots: Collection[UUID]) -> dict[UUID, BotView]:
        rows = await self._call("POST", "/bots/batch", {"ids": [str(b) for b in bots]})
        return {v.uuid: v for v in map(_view, rows)}

    async def by_language(
        self, uids: Sequence[str], otherwise: str
    ) -> tuple[dict[str, list[str]], list[str]]:
        if not uids:
            return {otherwise: []}, []
        found = await self._directory().users(uids)
        groups: dict[str, list[str]] = {}
        for uid in (u for u in uids if u in found):
            groups.setdefault(found[uid]["locale"], []).append(uid)
        return groups, [u for u in uids if u not in found]

    async def notify(self, bot: UUID, notices: Mapping[str, Notice]) -> None:
        rows = [_notice(bot, key, *notice) for key, notice in notices.items()]
        await self._call("POST", "/notices", {"notices": rows})

    async def result(self, keys: Sequence[str]) -> NoticeResult | None:
        found = await self._call("POST", "/notices/batch", {"ids": [*keys]})
        if len(found) < len(keys):
            return None
        people = [
            PersonResult(p["uid"], p["status"], p["reason"]) for n in found for p in n["people"]
        ]
        return NoticeResult(found[0]["status"], found[0]["reason"], people)

    async def search(self, q: str) -> list[Person]:
        uc = self._directory()
        rows = await uc.search_users(q, size=FOUND_MAX)
        return [Person(u["id"], u["name"], u["account"]) for u in rows]

    async def people(self, uids: Collection[str]) -> dict[str, Person]:
        uc = self._directory()
        return {
            uid: Person(uid, u["name"], u["account"])
            for uid, u in (await uc.users(uids)).items()
            if u["status"] == "active"
        }

    def _directory(self) -> UserCenterClient:
        return self._uc.acting(identity_headers(self._settings.uc_app_code, self._company()))

    def _company(self) -> UUID:
        return TenantScope.require()

    async def _call(self, method: str, path: str, body: Any = None) -> Any:
        self._require()
        url = f"{self._settings.message_url.rstrip('/')}/v1{path}"
        headers = identity_headers(self._settings.uc_app_code, self._company())
        try:
            r = await self._http.request(method, url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("消息服务不可达：%s %s：%s", method, path, type(exc).__name__)
            raise Unavailable("MESSAGE_UNAVAILABLE", t("messaging.unreachable")) from exc
        if r.status_code >= 400:
            said = ErrorBody.read(r).message
            if r.status_code >= 500:
                raise Unavailable("MESSAGE_UNAVAILABLE", said or t("messaging.unavailable"))
            raise _Rejected(r.status_code, said or t("messaging.refused"))
        return r.json() if r.content else None


def _notice(
    bot: UUID, key: str, uids: Sequence[str], message: Words, locale: str
) -> dict[str, Any]:
    body, link = split_link(message.body)
    return {
        "id": key,
        "bot_id": str(bot),
        "to": list(uids),
        "title": message.title[:100],
        "text": body.replace("\n", "  \n")[:TEXT_MAX],
        "button": {"text": localize(t("message.view"), locale), "url": link} if link else None,
    }


def _view(bot: dict[str, Any]) -> BotView:
    return BotView(UUID(bot["id"]), bot["status"], bot["name"], bot["channel_name"], bot["reason"])
