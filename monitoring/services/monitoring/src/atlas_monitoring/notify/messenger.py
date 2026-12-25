from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from atlas_base import uuid7
from atlas_servicekit import ErrorBody, internal_client
from atlas_ucclient import UserCenterClient, UserCenterFault, identity_headers
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..configs import Message
from ..db.session import Sessions
from ..errors import Conflict, MonitoringError, NotFound, Unavailable
from ..settings import MonitoringSettings
from .model import Channel, Messenger

__all__ = ["MessengerService", "MessengerView", "Person", "PersonResult"]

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
class MessengerView:
    channel: dict[str, Any]
    bot: dict[str, Any] | None


class _Rejected(MonitoringError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__("MESSAGE_REJECTED", message)
        self.status_code = status


class MessengerService:
    def __init__(
        self,
        sessions: Sessions,
        settings: MonitoringSettings,
        *,
        message_transport: httpx.AsyncBaseTransport | None = None,
        uc_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._sessions = sessions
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

    @property
    def open(self) -> bool:
        return bool(self._settings.message_url)

    def _require(self) -> None:
        if not self.open:
            raise Conflict("MESSAGE_CLOSED", "没有接入消息服务（系统参数 message.base_url）")

    async def views(self) -> list[MessengerView]:
        if not self.open:
            return []
        async with self._sessions() as s:
            mine = {m.channel: m.bot_uuid for m in await s.scalars(select(Messenger))}
        channels = await self._call("GET", "/channels")
        ids = [str(b) for b in mine.values()]
        bots = await self._call("POST", "/bots/batch", {"ids": ids}) if ids else []
        live = {b["id"]: b for b in bots}
        return [MessengerView(c, live.get(str(mine.get(c["code"])))) for c in channels]

    async def put(self, channel: str, credential: Mapping[str, str]) -> None:
        self._require()
        body = {"credential": dict(credential)}
        async with self._sessions() as s:
            row = await s.scalar(select(Messenger).where(Messenger.channel == channel))
        if row is not None:
            bots = await self._call("POST", "/bots/batch", {"ids": [str(row.bot_uuid)]})
            if bots:
                await self._call("PUT", f"/bots/{row.bot_uuid}/credential", body)
                return
        bot = row.bot_uuid if row is not None else uuid7()
        if row is None:
            try:
                async with self._sessions() as s, s.begin():
                    s.add(Messenger(channel=channel, bot_uuid=bot))
            except IntegrityError as exc:
                raise Conflict("MESSENGER_EXISTS", "刚有人添加了这个渠道的机器人") from exc
        new = {"id": str(bot), "channel": channel, "name": "监控告警", **body}
        await self._call("POST", "/bots", new)

    async def delete(self, channel: str) -> None:
        async with self._sessions() as s:
            row = await s.scalar(select(Messenger).where(Messenger.channel == channel))
            used = [*await s.scalars(select(Channel.name).where(Channel.platform == channel))]
        if row is None:
            raise NotFound("MESSENGER_NOT_FOUND", "这个渠道还没有机器人")
        if used:
            names = "、".join(used[:5])
            raise Conflict("MESSENGER_IN_USE", f"还有通知渠道用着它：{names}", channels=used)
        try:
            await self._call("DELETE", f"/bots/{row.bot_uuid}")
        except _Rejected as exc:
            if exc.status_code != 404:
                raise
        async with self._sessions() as s, s.begin():
            await s.delete(row)

    async def ready(self, channel: str) -> UUID:
        self._require()
        async with self._sessions() as s:
            bot = await s.scalar(select(Messenger.bot_uuid).where(Messenger.channel == channel))
        if bot is None:
            raise Conflict("MESSENGER_NOT_FOUND", "这个渠道还没有机器人，请先添加")
        return bot

    async def notify(self, channel: str, key: str, uids: Sequence[str], message: Message) -> None:
        notice = {
            "id": key,
            "bot_id": str(await self.ready(channel)),
            "to": list(uids),
            "title": message.title[:100],
            "text": _markdown(message)[:TEXT_MAX],
        }
        await self._call("POST", "/notices", {"notices": [notice]})

    async def results(self, key: str) -> list[PersonResult]:
        found = await self._call("POST", "/notices/batch", {"ids": [key]})
        return [
            PersonResult(p["uid"], p["status"], p["reason"]) for n in found for p in n["people"]
        ]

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
                    "用户中心里没有给平台自己的企业开通「监控告警」，见监控告警的 README",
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
            raise Unavailable("MESSAGE_UNAVAILABLE", "消息服务暂时连不上") from exc
        if r.status_code >= 400:
            said = ErrorBody.read(r).message
            if r.status_code >= 500:
                raise Unavailable("MESSAGE_UNAVAILABLE", said or "消息服务暂时不可用")
            raise _Rejected(r.status_code, said or "消息服务拒绝了请求")
        return r.json() if r.content else None


def _markdown(message: Message) -> str:
    body = message.body.replace("\n", "  \n")
    return f"**{message.title}**\n\n{body}"


def _uc_error(fault: UserCenterFault) -> MonitoringError:
    return Unavailable("UC_UNAVAILABLE", fault.message)
