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
from atlas_base import said, uuid7
from atlas_servicekit import observed_transport

from ..i18n import t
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
            name=t("dingtalk.name"),
            fields=(
                CredentialField("client_id", "Client ID"),
                CredentialField("client_secret", "Client Secret", secret=True),
            ),
            steps=(
                t("dingtalk.stepCreate"),
                t("dingtalk.stepStream"),
                t("dingtalk.stepPermissions"),
                t("dingtalk.stepPublish"),
            ),
            text_limit=text_limit,
            notify_batch=_NOTIFY_BATCH,
            options=(
                OptionField(
                    _TEMPLATE,
                    t("dingtalk.templateId"),
                    t(
                        "dingtalk.templateHint",
                        content=_CONTENT,
                    ),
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
            raise ChannelUnavailable(t("dingtalk.noToken"))
        life = float(body.get("expireIn") or 0) - _TOKEN_MARGIN_S
        self._tokens[client_id] = _Token(value, time.monotonic() + max(life, 0))
        return value

    async def _ask(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            r = await self._http.post(path, json=body)
        except httpx.HTTPError as exc:
            raise ChannelUnavailable(t("dingtalk.unreachable")) from exc
        if r.status_code == 429 or r.status_code >= 500:
            raise ChannelUnavailable(t("dingtalk.status", status=r.status_code))
        if r.status_code >= 400:
            raise CredentialRejected(t("dingtalk.badCredential", said=_error(r)[1]))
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
            raise ChannelUnavailable(t("dingtalk.noEndpoint"))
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
            raise ChannelUnavailable(t("dingtalk.connectionLost", name=type(exc).__name__)) from exc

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
            return SendResult(SendOutcome.REJECTED, reason=t("dingtalk.noPeerId"))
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
            return SendResult(SendOutcome.RETRY, reason=t("dingtalk.throttled"))
        missed: dict[str, str] = dict.fromkeys(slowed, t("dingtalk.throttled")) | dict.fromkeys(
            unknown, t("dingtalk.noPerson")
        )
        if len(unknown) == len(peers):
            return SendResult(SendOutcome.REJECTED, reason=t("dingtalk.noPerson"), missed=missed)
        return _sent(r, missed)

    async def find(self, credential: Credential, phone: str) -> str | None:
        token = await self._token(credential)
        try:
            r = await self._http.post(
                _FIND_BY_PHONE, params={"access_token": token}, json={"mobile": phone}
            )
        except httpx.HTTPError as exc:
            raise ChannelUnavailable(
                t("dingtalk.unreachableWhy", name=type(exc).__name__)
            ) from None
        if r.status_code == 429 or r.status_code >= 500:
            raise ChannelUnavailable(t("dingtalk.status", status=r.status_code))
        body = _json(r)
        code = body.get("errcode")
        if code == 0:
            return str((body.get("result") or {}).get("userid") or "") or None
        if code in _NO_SUCH_PERSON:
            return None
        if code in _TOKEN_EXPIRED:
            self._tokens.pop(credential["client_id"], None)
            raise ChannelUnavailable(t("dingtalk.tokenExpired"))
        if code in _BUSY:
            raise ChannelUnavailable(t("dingtalk.busy"))
        said = str(body.get("sub_msg") or body.get("errmsg") or f"HTTP {r.status_code}")[:200]
        raise LookupRefused(
            t(
                "dingtalk.lookupRefused",
                said=said,
                code=code,
            )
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
            return SendResult(SendOutcome.REJECTED, reason=said(exc), credential_bad=True)
        except ChannelUnavailable as exc:
            return SendResult(SendOutcome.RETRY, reason=said(exc))
        try:
            r = await self._http.request(
                method, path, json=body, headers={"x-acs-dingtalk-access-token": token}
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            return SendResult(SendOutcome.RETRY, reason=t("dingtalk.unreachable"))
        except httpx.HTTPError as exc:
            return SendResult(
                SendOutcome.UNKNOWN, reason=t("dingtalk.noAnswer", name=type(exc).__name__)
            )
        if r.status_code == 401:
            self._tokens.pop(credential["client_id"], None)
            return SendResult(SendOutcome.RETRY, reason=t("dingtalk.tokenExpired"))
        if r.status_code >= 500:
            return SendResult(
                SendOutcome.UNKNOWN, reason=t("dingtalk.status", status=r.status_code)
            )
        if r.status_code >= 400:
            code, message = _error(r)
            throttled = r.status_code == 429 or any(w in code.lower() for w in _THROTTLED)
            return SendResult(
                SendOutcome.RETRY if throttled else SendOutcome.REJECTED,
                reason=t("dingtalk.said", message=message),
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
            return SendResult(SendOutcome.REJECTED, reason=t("dingtalk.noPeerId"))
        else:
            body["openSpaceId"] = f"dtv1.card//IM_ROBOT.{target.peer}"
            body["imRobotOpenDeliverModel"] = {"spaceType": "IM_ROBOT"}
        r = await self._call(credential, "POST", "/v1.0/card/instances/createAndDeliver", body)
        if isinstance(r, SendResult):
            return r
        refused = _refusal(r)
        if refused is not None:
            return SendResult(
                SendOutcome.REJECTED, reason=t("dingtalk.cardRefused", refused=refused)
            )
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
    said = {"title": content.title, "text": content.headline("### ")}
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
            return str(space.get("errorMsg") or t("dingtalk.noReason"))[:200]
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


_SKIPPED = {"picture", "video", "file"}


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
                skipped.append("picture")
        return "".join(words), skipped
    if kind == "audio":
        words_heard = str(content.get("recognition") or "")
        return words_heard, [] if words_heard else ["audio"]
    return "", [str(kind) if kind in _SKIPPED else "other"]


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
