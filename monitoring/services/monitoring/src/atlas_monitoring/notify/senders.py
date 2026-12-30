from __future__ import annotations

import asyncio
import logging
import smtplib
from collections.abc import Mapping
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Protocol
from uuid import UUID

import httpx
from atlas_base import joined
from atlas_kmsclient import KmsClient, KmsError
from atlas_servicekit import observed_transport

from ..configs import Message
from ..errors import MonitoringError, Unavailable
from ..i18n import t
from ..settings import MonitoringSettings
from .messenger import MessengerService, NoticeResult
from .model import BotFormat, Channel, ChannelKind

__all__ = ["BotSender", "ChannelSender", "Recipients", "SendFailed", "Sender"]

logger = logging.getLogger(__name__)

TIMEOUT_S = 10
ASK_TIMES = 5
ASK_EVERY_S = 1.0
_UNFINISHED = {"queued", "sending"}


class SendFailed(Exception):
    def __init__(
        self,
        reason: str,
        *,
        partial: bool = False,
        pending: bool = False,
        final: bool = False,
        refused: bool = False,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.partial = partial
        self.pending = pending
        self.final = final
        self.refused = refused


class Sender(Protocol):
    async def send(self, channel: Channel, message: Message, key: str) -> None: ...

    async def aclose(self) -> None: ...


@dataclass(frozen=True)
class Recipients:
    bot: UUID
    names: Mapping[str, str]
    locale: str


class BotSender:
    def __init__(self, ask_every_s: float = ASK_EVERY_S) -> None:
        self._ask_every_s = ask_every_s

    async def send(
        self, messengers: MessengerService, to: Recipients, message: Message, key: str
    ) -> None:
        try:
            groups = await messengers.by_language([*to.names], to.locale)
            notices = {
                f"{key}:{locale}": (uids, message.to(locale), locale)
                for locale, uids in groups.items()
            }
            await messengers.notify(to.bot, notices)
            result = await messengers.result([*notices])
            # 逐个：隔一会儿问一次同一条通知发完没有，最多问几次
            for _ in range(ASK_TIMES):
                if result is None or not _unfinished(result):
                    break
                await asyncio.sleep(self._ask_every_s)
                result = await messengers.result([*notices])
        except Unavailable as exc:
            raise SendFailed(exc.message) from exc
        except MonitoringError as exc:
            raise SendFailed(exc.message, final=True) from exc
        _conclude(result, to.names)


class ChannelSender:
    def __init__(
        self,
        settings: MonitoringSettings,
        kms: KmsClient,
        messengers: MessengerService,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        ask_every_s: float = ASK_EVERY_S,
    ) -> None:
        self._settings = settings
        self._kms = kms
        self._messengers = messengers
        self._bots = BotSender(ask_every_s)
        self._http = httpx.AsyncClient(
            timeout=TIMEOUT_S, transport=observed_transport("bot", transport)
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def send(self, channel: Channel, message: Message, key: str) -> None:
        if channel.kind == ChannelKind.MAIL.value:
            await asyncio.to_thread(
                self._mail, channel.addresses, message.to(self._locale(channel))
            )
        elif channel.bot_uuid is not None:
            names = {p["uid"]: p["name"] for p in channel.people}
            to = Recipients(channel.bot_uuid, names, channel.locale)
            await self._bots.send(self._messengers, to, message, key)
        elif channel.kind == ChannelKind.PERSON.value:
            raise SendFailed(t("delivery.noBot"), final=True)
        else:
            await self._webhook(channel, message.to(self._locale(channel)))

    def _locale(self, channel: Channel) -> str:
        return self._settings.ops_locale if channel.fixed else channel.locale

    async def _url(self, channel: Channel) -> str:
        if channel.fixed:
            url = self._settings.ops_bot_url
            if url is None:
                raise SendFailed(t("delivery.noOpsBot"))
            return url.get_secret_value()
        try:
            return (await self._kms.decrypt(channel.url_kms or "")).get_secret_value()
        except KmsError as exc:
            raise SendFailed(t("delivery.noBotUrl", message=exc.message)) from exc

    async def _webhook(self, channel: Channel, message: Message) -> None:
        url = await self._url(channel)
        kind = self._settings.ops_bot_format if channel.fixed else channel.bot_format
        text = f"{message.title}\n{message.body}"
        try:
            response = await self._http.post(url, json=_payload(BotFormat(kind or ""), text))
        except httpx.HTTPError as exc:
            logger.warning("群机器人连接失败：%s", type(exc).__name__)
            raise SendFailed(t("delivery.botUnreachable")) from None
        if response.is_error:
            raise SendFailed(t("delivery.httpStatus", status=response.status_code))
        try:
            reply = response.json()
        except ValueError:
            raise SendFailed(t("delivery.notJson")) from None
        code = reply.get("code", reply.get("errcode", 0)) if isinstance(reply, dict) else 1
        if code:
            said = reply.get("msg") or reply.get("errmsg") or "" if isinstance(reply, dict) else ""
            raise SendFailed(t("delivery.refused", said=said, code=code))

    def _mail(self, addresses: list[str], message: Message) -> None:
        s = self._settings
        if not s.smtp_host or not s.smtp_sender:
            raise SendFailed(t("delivery.noMailServer"))
        mail = EmailMessage()
        mail["Subject"], mail["From"] = message.title, s.smtp_sender
        mail["To"] = ", ".join(addresses)
        mail.set_content(message.body)
        try:
            with self._connect() as smtp:
                if s.smtp_user and s.smtp_password:
                    smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
                refused = smtp.send_message(mail)
        except smtplib.SMTPRecipientsRefused as exc:
            raise SendFailed(t("delivery.allReturned", count=len(exc.recipients))) from exc
        except (smtplib.SMTPException, OSError) as exc:
            logger.warning("邮件服务器连接失败或拒绝：%s", type(exc).__name__)
            raise SendFailed(t("delivery.mailFailed")) from exc
        if refused:
            raise SendFailed(
                t(
                    "delivery.someReturned",
                    total=len(addresses),
                    failed=len(refused),
                    refused=sorted(refused),
                ),
                partial=True,
            )

    def _connect(self) -> smtplib.SMTP:
        s = self._settings
        if s.smtp_tls == "ssl":
            return smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=TIMEOUT_S)
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT_S)
        if s.smtp_tls == "starttls":
            smtp.starttls()
        return smtp


def _unfinished(result: NoticeResult) -> bool:
    if not result.people:
        return result.status in _UNFINISHED
    return any(r.status in _UNFINISHED for r in result.people)


def _conclude(result: NoticeResult | None, names: Mapping[str, str]) -> None:
    if result is None:
        raise SendFailed(t("delivery.waiting"), pending=True)
    if not names:
        _conclude_group(result)
        return
    results = result.people
    waiting = [r for r in results if r.status in _UNFINISHED]
    if waiting or not results:
        why = next((r.reason for r in waiting if r.reason), None)
        still = t("delivery.waitingPeople", count=len(waiting))
        raise SendFailed(_because(still, why), pending=True)
    missed = [r for r in results if r.status != "sent"]
    if not missed:
        return
    said = joined(
        _because(names.get(r.uid, r.uid), r.reason or t("delivery.failed")) for r in missed[:5]
    )
    if len(missed) > 5:
        said = t("delivery.andMore", first=said, count=len(missed))
    raise SendFailed(said, partial=len(missed) < len(results), final=True)


def _because(what: str, why: str | None) -> str:
    return t("delivery.because", what=what, why=why) if why else what


def _conclude_group(result: NoticeResult) -> None:
    if result.status in _UNFINISHED:
        raise SendFailed(_because(t("delivery.waiting"), result.reason), pending=True)
    if result.status == "failed":
        raise SendFailed(result.reason or t("delivery.failed"), refused=True)
    if result.status != "sent":
        raise SendFailed(result.reason or t("delivery.failed"), final=True)


def _payload(kind: BotFormat, text: str) -> dict[str, Any]:
    if kind is BotFormat.FEISHU:
        return {"msg_type": "text", "content": {"text": text}}
    return {"msgtype": "text", "text": {"content": text}}
