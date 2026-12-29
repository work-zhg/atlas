from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from atlas_servicekit import observed_transport

from ..i18n import t
from .base import (
    ChannelUnavailable,
    Content,
    Credential,
    CredentialRejected,
    InboundContent,
    Options,
    RawMessage,
    SendOutcome,
    SendResult,
    Target,
)
from .spec import ChannelSpec, CredentialField

__all__ = ["DINGTALK_GROUP", "FEISHU_GROUP", "WECOM_GROUP", "GroupKind", "GroupWebhookAdapter"]

_URL, _SECRET = "url", "secret"
_ONLY_SENDS = t("group.onlySends")

type Request = tuple[dict[str, str], dict[str, Any]]


@dataclass(frozen=True)
class GroupKind:
    code: str
    name: str
    hosts: frozenset[str]
    steps: tuple[str, ...]
    text_limit: int
    busy: frozenset[int]
    compose: Callable[[Content, str], Request]
    signed: bool = True


class GroupWebhookAdapter:
    def __init__(
        self,
        kind: GroupKind,
        *,
        timeout_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._kind = kind
        self._http = httpx.AsyncClient(
            timeout=timeout_s, transport=observed_transport(kind.code, transport)
        )
        secret = CredentialField(_SECRET, t("group.secret"), secret=True, required=False)
        self._spec = ChannelSpec(
            code=kind.code,
            name=kind.name,
            fields=(
                CredentialField(_URL, t("group.url"), secret=True),
                *((secret,) if kind.signed else ()),
            ),
            steps=kind.steps,
            text_limit=lambda: kind.text_limit,
            notify_batch=1,
            kind="group",
        )

    @property
    def spec(self) -> ChannelSpec:
        return self._spec

    async def aclose(self) -> None:
        await self._http.aclose()

    def external_id(self, credential: Credential) -> str:
        return hashlib.sha256(credential[_URL].encode()).hexdigest()

    async def verify(self, credential: Credential) -> None:
        try:
            parts = urlsplit(credential[_URL])
            known = (
                parts.scheme == "https"
                and parts.port in (None, 443)
                and not parts.username
                and parts.hostname in self._kind.hosts
            )
        except ValueError:
            known = False
        if not known:
            raise CredentialRejected(t("group.badUrl", bot=self._kind.name))

    async def notify(
        self, credential: Credential, peers: Sequence[str], content: Content
    ) -> SendResult:
        params, body = self._kind.compose(content, credential.get(_SECRET, ""))
        url = httpx.URL(credential[_URL]).copy_merge_params(params)
        try:
            r = await self._http.post(url, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return SendResult(SendOutcome.RETRY, reason=t("group.unreachable", bot=self._kind.name))
        except httpx.HTTPError as exc:
            return SendResult(
                SendOutcome.UNKNOWN, reason=t("group.interrupted", name=type(exc).__name__)
            )
        if r.status_code == 429 or r.status_code >= 500:
            return SendResult(SendOutcome.RETRY, reason=t("group.status", status=r.status_code))
        if r.is_error:
            return SendResult(SendOutcome.REJECTED, reason=t("group.status", status=r.status_code))
        return self._said(r)

    def _said(self, r: httpx.Response) -> SendResult:
        try:
            reply = r.json()
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            return SendResult(SendOutcome.REJECTED, reason=t("group.notJson"))
        code = reply.get("code", reply.get("errcode", 0))
        if not code:
            return SendResult(SendOutcome.SENT)
        said = str(reply.get("msg") or reply.get("errmsg") or "")[:200]
        outcome = SendOutcome.RETRY if code in self._kind.busy else SendOutcome.REJECTED
        return SendResult(outcome, reason=t("group.refused", said=said, code=code))

    async def send(self, credential: Credential, target: Target, content: Content) -> SendResult:
        return await self.notify(credential, [], content)

    async def listen(
        self,
        credential: Credential,
        on_message: Callable[[RawMessage], Awaitable[None]],
        on_alive: Callable[[], Awaitable[None]],
    ) -> None:
        raise ChannelUnavailable(_ONLY_SENDS)

    def normalize(self, raw: RawMessage) -> InboundContent:
        raise ValueError("群机器人只能发送消息")

    async def find(self, credential: Credential, phone: str) -> str | None:
        return None

    def live_wait_s(self, options: Options) -> float | None:
        return None

    async def open_live(
        self, credential: Credential, options: Options, target: Target, key: str
    ) -> SendResult:
        return SendResult(SendOutcome.REJECTED, reason=_ONLY_SENDS)

    async def write_live(self, credential: Credential, key: str, text: str) -> SendResult:
        return SendResult(SendOutcome.REJECTED, reason=_ONLY_SENDS)

    async def close_live(self, credential: Credential, key: str, content: Content) -> SendResult:
        return SendResult(SendOutcome.REJECTED, reason=_ONLY_SENDS)

    async def fail_live(self, credential: Credential, key: str) -> None:
        return


def _signature(key: str, message: str) -> str:
    return base64.b64encode(
        hmac.new(key.encode(), message.encode(), hashlib.sha256).digest()
    ).decode()


def _dingtalk(content: Content, secret: str) -> Request:
    params: dict[str, str] = {}
    if secret:
        now = str(round(time.time() * 1000))
        params = {"timestamp": now, "sign": _signature(secret, f"{now}\n{secret}")}
    said = {"title": content.title, "text": content.headline("### ")}
    if content.button is None:
        return params, {"msgtype": "markdown", "markdown": said}
    card = {**said, "singleTitle": content.button.text, "singleURL": content.button.url}
    return params, {"msgtype": "actionCard", "actionCard": card}


def _wecom(content: Content, secret: str) -> Request:
    text = content.headline("### ")
    if content.button is not None:
        text = f"{text}\n\n[{content.button.text}]({content.button.url})"
    return {}, {"msgtype": "markdown", "markdown": {"content": text}}


def _feishu(content: Content, secret: str) -> Request:
    elements: list[dict[str, Any]] = [{"tag": "markdown", "content": content.text}]
    if content.button is not None:
        button = {
            "tag": "button",
            "text": {"tag": "plain_text", "content": content.button.text},
            "type": "primary",
            "url": content.button.url,
        }
        elements.append({"tag": "action", "actions": [button]})
    card: dict[str, Any] = {"elements": elements}
    if content.headed:
        card["header"] = {"title": {"tag": "plain_text", "content": content.title}}
    body: dict[str, Any] = {"msg_type": "interactive", "card": card}
    if secret:
        now = str(int(time.time()))
        body |= {"timestamp": now, "sign": _signature(f"{now}\n{secret}", "")}
    return {}, body


DINGTALK_GROUP = GroupKind(
    code="dingtalk_group",
    name=t("group.dingtalk"),
    hosts=frozenset({"oapi.dingtalk.com"}),
    steps=(
        t("group.dingtalkStepAdd"),
        t("group.dingtalkStepSign"),
        t("group.dingtalkStepUrl"),
    ),
    text_limit=5000,
    busy=frozenset({-1, 130101, 130102}),
    compose=_dingtalk,
)

WECOM_GROUP = GroupKind(
    code="wecom_group",
    name=t("group.wecom"),
    hosts=frozenset({"qyapi.weixin.qq.com"}),
    steps=(t("group.wecomStepAdd"), t("group.wecomStepUrl")),
    text_limit=1000,
    busy=frozenset({-1, 45009}),
    compose=_wecom,
    signed=False,
)

FEISHU_GROUP = GroupKind(
    code="feishu_group",
    name=t("group.feishu"),
    hosts=frozenset({"open.feishu.cn", "open.larksuite.com"}),
    steps=(
        t("group.feishuStepAdd"),
        t("group.feishuStepUrl"),
    ),
    text_limit=5000,
    busy=frozenset({9499, 11232}),
    compose=_feishu,
)
