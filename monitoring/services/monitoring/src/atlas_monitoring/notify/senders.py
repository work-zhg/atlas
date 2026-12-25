from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from atlas_kmsclient import KmsClient, KmsError
from atlas_servicekit import observed_transport

from ..configs import Message
from ..settings import MonitoringSettings
from .model import BotFormat, Channel, ChannelKind

__all__ = ["BOT_HOSTS", "ChannelSender", "SendFailed", "Sender"]

TIMEOUT_S = 10

BOT_HOSTS: dict[BotFormat, frozenset[str]] = {
    BotFormat.FEISHU: frozenset({"open.feishu.cn", "open.larksuite.com"}),
    BotFormat.DINGTALK: frozenset({"oapi.dingtalk.com"}),
    BotFormat.WECOM: frozenset({"qyapi.weixin.qq.com"}),
}


class SendFailed(Exception):
    def __init__(self, reason: str, *, partial: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.partial = partial


class Sender(Protocol):
    async def send(self, channel: Channel, message: Message) -> None: ...

    async def aclose(self) -> None: ...


def bot_format_of(url: str) -> BotFormat | None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username:
        return None
    return next((f for f, hosts in BOT_HOSTS.items() if parts.hostname in hosts), None)


class ChannelSender:
    def __init__(
        self,
        settings: MonitoringSettings,
        kms: KmsClient,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._kms = kms
        self._http = httpx.AsyncClient(
            timeout=TIMEOUT_S, transport=observed_transport("bot", transport)
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def send(self, channel: Channel, message: Message) -> None:
        if channel.kind == ChannelKind.MAIL.value:
            await asyncio.to_thread(self._mail, channel.addresses, message)
        else:
            await self._bot(channel, message)

    async def _url(self, channel: Channel) -> str:
        if channel.fixed:
            url = self._settings.ops_bot_url
            if url is None:
                raise SendFailed("部署时没有配运维群机器人的地址（ops_bot_url）")
            return url.get_secret_value()
        try:
            return (await self._kms.decrypt(channel.url_kms or "")).get_secret_value()
        except KmsError as exc:
            raise SendFailed(f"取不到机器人的地址：{exc.message}") from exc

    async def _bot(self, channel: Channel, message: Message) -> None:
        url = await self._url(channel)
        kind = self._settings.ops_bot_format if channel.fixed else channel.bot_format
        text = f"{message.title}\n{message.body}"
        try:
            response = await self._http.post(url, json=_payload(BotFormat(kind or ""), text))
        except httpx.HTTPError as exc:
            raise SendFailed(f"连不上（{type(exc).__name__}）") from None
        if response.is_error:
            raise SendFailed(f"对方回了 HTTP {response.status_code}")
        try:
            reply = response.json()
        except ValueError:
            raise SendFailed("对方回的不是 JSON，地址可能不对") from None
        code = reply.get("code", reply.get("errcode", 0)) if isinstance(reply, dict) else 1
        if code:
            said = reply.get("msg") or reply.get("errmsg") or "" if isinstance(reply, dict) else ""
            raise SendFailed(f"对方拒绝了：{said}（{code}）")

    def _mail(self, addresses: list[str], message: Message) -> None:
        s = self._settings
        if not s.smtp_host or not s.smtp_sender:
            raise SendFailed("还没有配邮件服务器（系统参数 smtp.host、smtp.sender）")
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
            raise SendFailed(f"{len(exc.recipients)} 个地址都被退回，请核对") from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise SendFailed(f"邮件服务器没有收：{type(exc).__name__}") from exc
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


def _payload(kind: BotFormat, text: str) -> dict[str, Any]:
    if kind is BotFormat.FEISHU:
        return {"msg_type": "text", "content": {"text": text}}
    return {"msgtype": "text", "text": {"content": text}}
