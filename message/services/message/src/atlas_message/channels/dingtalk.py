from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

import httpx
import websockets
from atlas_base import uuid7
from atlas_servicekit import observed_transport

from .base import (
    ChannelUnavailable,
    ChatKind,
    Content,
    Credential,
    CredentialRejected,
    InboundContent,
    LookupRefused,
    Options,
    RawMessage,
    SendOutcome,
    SendResult,
    Target,
)
from .spec import ChannelSpec, CredentialField, OptionField

__all__ = ["DingTalkAdapter"]

logger = logging.getLogger(__name__)

_API = "https://api.dingtalk.com"
_FIND_BY_PHONE = "https://oapi.dingtalk.com/topapi/v2/user/getbymobile"
_NO_SUCH_PERSON = {60121, 40104, 400002}
_TOKEN_EXPIRED = {40014, 42001}
_BUSY = {-1}
_NOTIFY_BATCH = 20
_BOT_TOPIC = "/v1.0/im/bot/messages/get"
_TOKEN_MARGIN_S = 300
_PING_EVERY_S = 30
_STATUS_OK = 200
_STATUS_FAILED = 500
_THROTTLED = ("throttling", "qps")
_TEMPLATE = "card_template"
_CONTENT = "content"
_PROCESSING, _FAILED = "1", "5"


@dataclass
class _Token:
    value: str
    expires: float


class DingTalkAdapter:
    def __init__(
        self,
        *,
        text_limit: Callable[[], int],
        live_interval_s: Callable[[], float] = lambda: 2.0,
        timeout_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        connect: Callable[..., Any] = websockets.connect,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=_API, timeout=timeout_s, transport=observed_transport("dingtalk", transport)
        )
        self._connect = connect
        self._live_interval = live_interval_s
        self._tokens: dict[str, _Token] = {}
        self._spec = ChannelSpec(
            code="dingtalk",
            name="钉钉",
            fields=(
                CredentialField("client_id", "Client ID"),
                CredentialField("client_secret", "Client Secret", secret=True),
            ),
            steps=(
                "在钉钉开放平台创建一个企业内部应用，添加「机器人」能力",
                "机器人的消息接收模式选「Stream 模式」",
                "在「权限管理」里开通「企业内机器人发送消息权限」；"
                "要给员工发通知的，再开通「根据手机号姓名获取成员信息的接口访问权限」",
                "发布应用，再把「凭证与基础信息」里的 Client ID、Client Secret 填到这里",
            ),
            text_limit=text_limit,
            notify_batch=_NOTIFY_BATCH,
            options=(
                OptionField(
                    _TEMPLATE,
                    "AI 卡片模板 ID",
                    "填写后，回答以 AI 卡片流式输出。模板在钉钉卡片平台创建并发布，"
                    f"流式组件绑定的变量名为 {_CONTENT}；应用需开通「互动卡片实例写权限」"
                    "和「AI 卡片流式更新权限」。每次更新计一次接口调用",
                ),
            ),
        )

    @property
    def spec(self) -> ChannelSpec:
        return self._spec

    async def aclose(self) -> None:
        await self._http.aclose()

    def external_id(self, credential: Credential) -> str:
        return credential["client_id"]

    async def verify(self, credential: Credential) -> None:
        self._tokens.pop(credential["client_id"], None)
        await self._token(credential)

    async def _token(self, credential: Credential) -> str:
        client_id = credential["client_id"]
        held = self._tokens.get(client_id)
        if held is not None and held.expires > time.monotonic():
            return held.value
        body = await self._ask(
            "/v1.0/oauth2/accessToken",
            {"appKey": client_id, "appSecret": credential["client_secret"]},
        )
        value = str(body.get("accessToken") or "")
        if not value:
            raise ChannelUnavailable("钉钉没有给出访问令牌")
        life = float(body.get("expireIn") or 0) - _TOKEN_MARGIN_S
        self._tokens[client_id] = _Token(value, time.monotonic() + max(life, 0))
        return value

    async def _ask(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            r = await self._http.post(path, json=body)
        except httpx.HTTPError as exc:
            raise ChannelUnavailable("连不上钉钉") from exc
        if r.status_code == 429 or r.status_code >= 500:
            raise ChannelUnavailable(f"钉钉返回 {r.status_code}")
        if r.status_code >= 400:
            raise CredentialRejected(f"凭据无效，请核对后重试。钉钉返回：{_error(r)[1]}")
        found = _json(r)
        return found

    async def listen(
        self,
        credential: Credential,
        on_message: Callable[[RawMessage], Awaitable[None]],
        on_alive: Callable[[], Awaitable[None]],
    ) -> None:
        ticket = await self._ask(
            "/v1.0/gateway/connections/open",
            {
                "clientId": credential["client_id"],
                "clientSecret": credential["client_secret"],
                "subscriptions": [{"type": "CALLBACK", "topic": _BOT_TOPIC}],
                "ua": "message-service",
            },
        )
        if not ticket.get("endpoint") or not ticket.get("ticket"):
            raise ChannelUnavailable("钉钉没有给出连接地址")
        uri = f"{ticket['endpoint']}?ticket={quote_plus(str(ticket['ticket']))}"
        try:
            async with self._connect(uri, ping_interval=_PING_EVERY_S) as ws:
                await on_alive()
                alive = asyncio.create_task(_every(_PING_EVERY_S, on_alive))
                try:
                    async for frame in ws:
                        if not await self._frame(ws, frame, on_message):
                            return
                finally:
                    alive.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await alive
        except (websockets.WebSocketException, OSError) as exc:
            raise ChannelUnavailable(f"和钉钉的连接断了：{type(exc).__name__}") from exc

    async def _frame(
        self, ws: Any, frame: str | bytes, on_message: Callable[[RawMessage], Awaitable[None]]
    ) -> bool:
        try:
            message = json.loads(frame)
            headers = dict(message.get("headers") or {})
            data = json.loads(message.get("data") or "{}")
        except (ValueError, AttributeError, TypeError):
            logger.warning("钉钉发来一帧看不懂的，跳过")
            return True
        topic = headers.get("topic")
        if message.get("type") == "SYSTEM":
            if topic == "disconnect":
                return False
            await ws.send(_ack(headers, _STATUS_OK, data))
            return True
        if message.get("type") != "CALLBACK" or topic != _BOT_TOPIC:
            await ws.send(_ack(headers, _STATUS_OK, {}))
            return True
        try:
            raw = _raw(data)
        except (KeyError, ValueError, TypeError):
            logger.warning("钉钉的一条消息缺少编号，跳过")
            await ws.send(_ack(headers, _STATUS_OK, {}))
            return True
        try:
            await on_message(raw)
        except Exception:
            logger.exception("收到的消息没存下来，不回执")
            await ws.send(_ack(headers, _STATUS_FAILED, {}))
            return True
        await ws.send(_ack(headers, _STATUS_OK, {"response": None}))
        return True

    def normalize(self, raw: RawMessage) -> InboundContent:
        b = raw.body
        kind: ChatKind = "group" if str(b.get("conversationType")) == "2" else "single"
        text, skipped = _text(b)
        return InboundContent(
            chat_kind=kind,
            sender=str(b.get("senderStaffId") or "") or None,
            sender_name=str(b.get("senderNick") or "")[:200],
            sender_org=str(b.get("senderCorpId") or b.get("chatbotCorpId") or ""),
            text=text.strip(),
            chat_title=str(b.get("conversationTitle") or "")[:200] or None,
            skipped=tuple(dict.fromkeys(skipped)),
        )

    async def send(self, credential: Credential, target: Target, content: Content) -> SendResult:
        if target.kind == "group":
            r = await self._post(
                credential,
                "/v1.0/robot/groupMessages/send",
                {"openConversationId": target.conversation},
                content,
            )
            return r if isinstance(r, SendResult) else _sent(r)
        if target.peer is None:
            return SendResult(SendOutcome.REJECTED, reason="不知道对方在钉钉里的编号")
        return await self.notify(credential, [target.peer], content)

    async def notify(
        self, credential: Credential, peers: Sequence[str], content: Content
    ) -> SendResult:
        r = await self._post(
            credential, "/v1.0/robot/oToMessages/batchSend", {"userIds": list(peers)}, content
        )
        if isinstance(r, SendResult):
            return r
        body = _json(r)
        slowed = set(body.get("flowControlledStaffIdList") or ()) & set(peers)
        unknown = set(body.get("invalidStaffIdList") or ()) & set(peers)
        if len(slowed) == len(peers):
            return SendResult(SendOutcome.RETRY, reason="钉钉限制了对这个人的发送频率")
        missed = dict.fromkeys(slowed, "钉钉限制了对这个人的发送频率") | dict.fromkeys(
            unknown, "钉钉里找不到这个人"
        )
        if len(unknown) == len(peers):
            return SendResult(SendOutcome.REJECTED, reason="钉钉里找不到这个人", missed=missed)
        return _sent(r, missed)

    async def find(self, credential: Credential, phone: str) -> str | None:
        token = await self._token(credential)
        try:
            r = await self._http.post(
                _FIND_BY_PHONE, params={"access_token": token}, json={"mobile": phone}
            )
        except httpx.HTTPError as exc:
            raise ChannelUnavailable(f"连不上钉钉（{type(exc).__name__}）") from None
        if r.status_code == 429 or r.status_code >= 500:
            raise ChannelUnavailable(f"钉钉返回 {r.status_code}")
        body = _json(r)
        code = body.get("errcode")
        if code == 0:
            return str((body.get("result") or {}).get("userid") or "") or None
        if code in _NO_SUCH_PERSON:
            return None
        if code in _TOKEN_EXPIRED:
            self._tokens.pop(credential["client_id"], None)
            raise ChannelUnavailable("钉钉的访问令牌过期了")
        if code in _BUSY:
            raise ChannelUnavailable("钉钉忙")
        said = str(body.get("sub_msg") or body.get("errmsg") or f"HTTP {r.status_code}")[:200]
        raise LookupRefused(
            f"钉钉不让按手机号查人，请检查应用有没有开通这项权限。钉钉返回：{said}（{code}）"
        )

    async def _post(
        self, credential: Credential, path: str, to: dict[str, Any], content: Content
    ) -> httpx.Response | SendResult:
        key, param = _message(content)
        return await self._call(
            credential,
            "POST",
            path,
            {
                "robotCode": credential["client_id"],
                "msgKey": key,
                "msgParam": json.dumps(param, ensure_ascii=False),
                **to,
            },
        )

    async def _call(
        self, credential: Credential, method: str, path: str, body: dict[str, Any]
    ) -> httpx.Response | SendResult:
        try:
            token = await self._token(credential)
        except CredentialRejected as exc:
            return SendResult(SendOutcome.REJECTED, reason=str(exc), credential_bad=True)
        except ChannelUnavailable as exc:
            return SendResult(SendOutcome.RETRY, reason=str(exc))
        try:
            r = await self._http.request(
                method, path, json=body, headers={"x-acs-dingtalk-access-token": token}
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            return SendResult(SendOutcome.RETRY, reason="连不上钉钉")
        except httpx.HTTPError as exc:
            return SendResult(SendOutcome.UNKNOWN, reason=f"钉钉无响应（{type(exc).__name__}）")
        if r.status_code == 401:
            self._tokens.pop(credential["client_id"], None)
            return SendResult(SendOutcome.RETRY, reason="钉钉的访问令牌过期了")
        if r.status_code >= 500:
            return SendResult(SendOutcome.UNKNOWN, reason=f"钉钉返回 {r.status_code}")
        if r.status_code >= 400:
            code, message = _error(r)
            throttled = r.status_code == 429 or any(w in code.lower() for w in _THROTTLED)
            return SendResult(
                SendOutcome.RETRY if throttled else SendOutcome.REJECTED,
                reason=f"钉钉：{message}",
            )
        return r

    def live_wait_s(self, options: Options) -> float | None:
        return self._live_interval() if options.get(_TEMPLATE) else None

    async def open_live(
        self, credential: Credential, options: Options, target: Target, key: str
    ) -> SendResult:
        body: dict[str, Any] = {
            "cardTemplateId": options[_TEMPLATE],
            "outTrackId": key,
            "cardData": {"cardParamMap": {_CONTENT: "", "flowStatus": _PROCESSING}},
            "callbackType": "STREAM",
            "imGroupOpenSpaceModel": {"supportForward": True},
            "imRobotOpenSpaceModel": {"supportForward": True},
            "userIdType": 1,
        }
        if target.kind == "group":
            body["openSpaceId"] = f"dtv1.card//IM_GROUP.{target.conversation}"
            body["imGroupOpenDeliverModel"] = {"robotCode": credential["client_id"]}
        elif target.peer is None:
            return SendResult(SendOutcome.REJECTED, reason="不知道对方在钉钉里的编号")
        else:
            body["openSpaceId"] = f"dtv1.card//IM_ROBOT.{target.peer}"
            body["imRobotOpenDeliverModel"] = {"spaceType": "IM_ROBOT"}
        r = await self._call(credential, "POST", "/v1.0/card/instances/createAndDeliver", body)
        if isinstance(r, SendResult):
            return r
        refused = _refusal(r)
        if refused is not None:
            return SendResult(SendOutcome.REJECTED, reason=f"钉钉没有投放卡片：{refused}")
        return SendResult(SendOutcome.SENT, external_id=key)

    async def write_live(self, credential: Credential, key: str, text: str) -> SendResult:
        return await self._stream(credential, key, text, done=False)

    async def close_live(self, credential: Credential, key: str, content: Content) -> SendResult:
        text = content.text
        if content.button is not None:
            text = f"{text}\n\n[{content.button.text}]({content.button.url})"
        return await self._stream(credential, key, text, done=True)

    async def fail_live(self, credential: Credential, key: str) -> None:
        body = {"outTrackId": key, "cardData": {"cardParamMap": {"flowStatus": _FAILED}}}
        r = await self._call(credential, "PUT", "/v1.0/card/instances", body)
        if isinstance(r, SendResult):
            logger.warning("卡片没能标成失败：%s", r.reason)

    async def _stream(
        self, credential: Credential, key: str, text: str, *, done: bool
    ) -> SendResult:
        body = {
            "outTrackId": key,
            "guid": uuid7().hex,
            "key": _CONTENT,
            "content": text,
            "isFull": True,
            "isFinalize": done,
            "isError": False,
        }
        r = await self._call(credential, "PUT", "/v1.0/card/streaming", body)
        return r if isinstance(r, SendResult) else SendResult(SendOutcome.SENT, external_id=key)


def _message(content: Content) -> tuple[str, dict[str, str]]:
    text = f"### {content.title}\n\n{content.text}" if content.headed else content.text
    said = {"title": content.title, "text": text}
    if content.button is None:
        return "sampleMarkdown", said
    return "sampleActionCard", {
        **said,
        "singleTitle": content.button.text,
        "singleURL": content.button.url,
    }


def _refusal(r: httpx.Response) -> str | None:
    result = _json(r).get("result")
    spaces = result.get("deliverResults") if isinstance(result, dict) else None
    for space in spaces or ():
        if space.get("success") is False:
            return str(space.get("errorMsg") or "没有说明原因")[:200]
    return None


def _sent(r: httpx.Response, missed: dict[str, str] | None = None) -> SendResult:
    return SendResult(
        SendOutcome.SENT,
        external_id=str(_json(r).get("processQueryKey") or ""),
        missed=missed or {},
    )


async def _every(seconds: float, call: Callable[[], Awaitable[None]]) -> None:
    while True:
        await asyncio.sleep(seconds)
        await call()


def _ack(headers: dict[str, Any], code: int, data: dict[str, Any]) -> str:
    return json.dumps(
        {
            "code": code,
            "headers": {
                "messageId": headers.get("messageId"),
                "topic": headers.get("topic"),
                "contentType": "application/json",
            },
            "message": "OK" if code == _STATUS_OK else "failed",
            "data": json.dumps(data),
        }
    )


def _raw(data: dict[str, Any]) -> RawMessage:
    created = data.get("createAt")
    at = datetime.fromtimestamp(int(created) / 1000, UTC) if created else datetime.now(UTC)
    return RawMessage(str(data["msgId"]), str(data["conversationId"]), at, data)


def _text(b: dict[str, Any]) -> tuple[str, list[str]]:
    kind = b.get("msgtype")
    content = b.get("content")
    content = content if isinstance(content, dict) else {}
    if kind == "text":
        return str((b.get("text") or {}).get("content") or ""), []
    if kind == "richText":
        words: list[str] = []
        skipped: list[str] = []
        for part in content.get("richText") or ():
            if part.get("text"):
                words.append(str(part["text"]))
            elif part.get("downloadCode") or part.get("type") == "picture":
                skipped.append("图片")
        return "".join(words), skipped
    if kind == "audio":
        words_heard = str(content.get("recognition") or "")
        return words_heard, [] if words_heard else ["语音"]
    names = {"picture": "图片", "video": "视频", "file": "文件"}
    return "", [names.get(str(kind), "这类消息")]


def _json(r: httpx.Response) -> dict[str, Any]:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _error(r: httpx.Response) -> tuple[str, str]:
    body = _json(r)
    code = str(body.get("code") or r.status_code)
    return code, f"{str(body.get('message') or '')[:200]}（{code}）"
