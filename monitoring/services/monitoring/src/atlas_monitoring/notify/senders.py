from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from typing import Any, Protocol
from uuid import UUID

import httpx
from atlas_kmsclient import KmsClient, KmsError
from atlas_servicekit import observed_transport

from ..configs import Message
from ..errors import MonitoringError, Unavailable
from ..settings import MonitoringSettings
from .messenger import MessengerService, NoticeResult
from .model import BotFormat, Channel, ChannelKind

__all__ = ["ChannelSender", "SendFailed", "Sender"]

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
        self._ask_every_s = ask_every_s
        self._http = httpx.AsyncClient(
            timeout=TIMEOUT_S, transport=observed_transport("bot", transport)
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def send(self, channel: Channel, message: Message, key: str) -> None:
        if channel.kind == ChannelKind.MAIL.value:
            await asyncio.to_thread(self._mail, channel.addresses, message)
        elif channel.bot_uuid is not None:
            await self._message(channel.bot_uuid, channel, message, key)
        elif channel.kind == ChannelKind.PERSON.value:
            raise SendFailed("未选择机器人，请编辑渠道后重试", final=True)
        else:
            await self._webhook(channel, message)

    async def _message(self, bot: UUID, channel: Channel, message: Message, key: str) -> None:
        names = {p["uid"]: p["name"] for p in channel.people}
        try:
            await self._messengers.notify(bot, key, [*names], message)
            result = await self._messengers.result(key)
            # 逐个：隔一会儿问一次同一条通知发完没有，最多问几次
            for _ in range(ASK_TIMES):
                if result is None or not _unfinished(result):
                    break
                await asyncio.sleep(self._ask_every_s)
                result = await self._messengers.result(key)
        except Unavailable as exc:
            raise SendFailed(exc.message) from exc
        except MonitoringError as exc:
            raise SendFailed(exc.message, final=True) from exc
        _conclude(result, names)

    async def _url(self, channel: Channel) -> str:
        if channel.fixed:
            url = self._settings.ops_bot_url
            if url is None:
                raise SendFailed("未配置运维群机器人地址（ops_bot_url）")
            return url.get_secret_value()
        try:
            return (await self._kms.decrypt(channel.url_kms or "")).get_secret_value()
        except KmsError as exc:
            raise SendFailed(f"获取机器人地址失败：{exc.message}") from exc

    async def _webhook(self, channel: Channel, message: Message) -> None:
        url = await self._url(channel)
        kind = self._settings.ops_bot_format if channel.fixed else channel.bot_format
        text = f"{message.title}\n{message.body}"
        try:
            response = await self._http.post(url, json=_payload(BotFormat(kind or ""), text))
        except httpx.HTTPError as exc:
            logger.warning("群机器人连接失败：%s", type(exc).__name__)
            raise SendFailed("群机器人连接失败") from None
        if response.is_error:
            raise SendFailed(f"对方返回 HTTP {response.status_code}")
        try:
            reply = response.json()
        except ValueError:
            raise SendFailed("对方返回的内容不是 JSON，请检查地址") from None
        code = reply.get("code", reply.get("errcode", 0)) if isinstance(reply, dict) else 1
        if code:
            said = reply.get("msg") or reply.get("errmsg") or "" if isinstance(reply, dict) else ""
            raise SendFailed(f"对方拒绝：{said}（{code}）")

    def _mail(self, addresses: list[str], message: Message) -> None:
        s = self._settings
        if not s.smtp_host or not s.smtp_sender:
            raise SendFailed("未配置邮件服务器（系统参数 smtp.host、smtp.sender）")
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
            raise SendFailed(f"{len(exc.recipients)} 个地址全部被退回，请检查") from exc
        except (smtplib.SMTPException, OSError) as exc:
            logger.warning("邮件服务器连接失败或拒绝：%s", type(exc).__name__)
            raise SendFailed("邮件服务器连接失败或拒绝发送，请检查邮件配置") from exc
        if refused:
            raise SendFailed(
                f"{len(addresses)} 个地址里有 {len(refused)} 个被退回："
                f"{'、'.join(sorted(refused))}",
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


def _conclude(result: NoticeResult | None, names: dict[str, str]) -> None:
    if result is None:
        raise SendFailed("发送中，暂无结果", pending=True)
    if not names:
        _conclude_group(result)
        return
    results = result.people
    waiting = [r for r in results if r.status in _UNFINISHED]
    if waiting or not results:
        why = next((r.reason for r in waiting if r.reason), None)
        tail = f"：{why}" if why else ""
        raise SendFailed(f"发送中，{len(waiting)} 人暂无结果{tail}", pending=True)
    missed = [r for r in results if r.status != "sent"]
    if not missed:
        return
    said = "；".join(f"{names.get(r.uid, r.uid)}：{r.reason or '发送失败'}" for r in missed[:5])
    more = f"等 {len(missed)} 人" if len(missed) > 5 else ""
    raise SendFailed(f"{said}{more}", partial=len(missed) < len(results), final=True)


def _conclude_group(result: NoticeResult) -> None:
    if result.status in _UNFINISHED:
        tail = f"：{result.reason}" if result.reason else ""
        raise SendFailed(f"发送中，暂无结果{tail}", pending=True)
    if result.status == "failed":
        raise SendFailed(result.reason or "发送失败", refused=True)
    if result.status != "sent":
        raise SendFailed(result.reason or "发送失败", final=True)


def _payload(kind: BotFormat, text: str) -> dict[str, Any]:
    if kind is BotFormat.FEISHU:
        return {"msg_type": "text", "content": {"text": text}}
    return {"msgtype": "text", "text": {"content": text}}
