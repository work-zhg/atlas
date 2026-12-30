from __future__ import annotations

import copy
import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Self
from urllib.parse import urlencode
from uuid import UUID

import httpx
from atlas_base import localize
from atlas_servicekit import ErrorBody, internal_client
from atlas_ucclient import UserCenterClient, UserCenterFault, identity_headers

from ..configs import Message, split_link
from ..errors import Conflict, MonitoringError, Unavailable
from ..i18n import t
from ..settings import MonitoringSettings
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


type Notice = tuple[Sequence[str], Message, str]

_KINDS = {ChannelKind.BOT: "group", ChannelKind.PERSON: "app"}


class _Rejected(MonitoringError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__("MESSAGE_REJECTED", message)
        self.status_code = status


class MessengerService:
    def __init__(
        self,
        settings: MonitoringSettings,
        *,
        message_transport: httpx.AsyncBaseTransport | None = None,
        uc_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._http = internal_client("message", timeout=TIMEOUT_S, transport=message_transport)
        self._uc = UserCenterClient(
            lambda: settings.uc_base_url,
            app_name="监控告警",
            identity=lambda: {"X-Caller-App": settings.uc_app_code},
            to_error=_uc_error,
            transport=uc_transport,
        )
        self._tenant: UUID | None = None

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._uc.aclose()

    def acting(self, tenant: UUID) -> Self:
        other = copy.copy(self)
        other._tenant = tenant
        return other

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

    async def by_language(self, uids: Sequence[str], otherwise: str) -> dict[str, list[str]]:
        if not uids:
            return {otherwise: []}
        try:
            found = await (await self._directory()).users(uids)
        except Unavailable:
            return {otherwise: [*uids]}
        groups: dict[str, list[str]] = {}
        for uid in uids:
            locale = found[uid]["locale"] if uid in found else otherwise
            groups.setdefault(locale, []).append(uid)
        return groups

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
        uc = await self._directory()
        rows = await uc.search_users(q, size=FOUND_MAX)
        return [Person(u["id"], u["name"], u["account"]) for u in rows]

    async def people(self, uids: Collection[str]) -> dict[str, Person]:
        uc = await self._directory()
        return {
            uid: Person(uid, u["name"], u["account"])
            for uid, u in (await uc.users(uids)).items()
            if u["status"] == "active"
        }

    async def _directory(self) -> UserCenterClient:
        headers = identity_headers(self._settings.uc_app_code, await self._company())
        return self._uc.acting(headers)

    async def _company(self) -> UUID:
        if self._tenant is None:
            own = next((t for t in await self._uc.tenants() if t["is_system"]), None)
            if own is None:
                raise Conflict(
                    "COMPANY_MISSING",
                    t("messaging.noOrganization"),
                )
            self._tenant = UUID(own["id"])
        return self._tenant

    async def _call(self, method: str, path: str, body: Any = None) -> Any:
        self._require()
        url = f"{self._settings.message_url.rstrip('/')}/v1{path}"
        headers = identity_headers(self._settings.uc_app_code, await self._company())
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
    bot: UUID, key: str, uids: Sequence[str], message: Message, locale: str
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


def _uc_error(fault: UserCenterFault) -> MonitoringError:
    return Unavailable("UC_UNAVAILABLE", fault.message)


def _view(bot: dict[str, Any]) -> BotView:
    return BotView(UUID(bot["id"]), bot["status"], bot["name"], bot["channel_name"], bot["reason"])
