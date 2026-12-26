from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from atlas_base import utcnow, uuid7

CORP = "dingcorp1"
TOPIC = "/v1.0/im/bot/messages/get"


class FakeSocket:
    def __init__(self) -> None:
        self.frames: asyncio.Queue[str | None] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []

    async def __aenter__(self) -> FakeSocket:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    def __aiter__(self) -> AsyncIterator[str]:
        return self._read()

    async def _read(self) -> AsyncIterator[str]:
        while (frame := await self.frames.get()) is not None:
            yield frame

    async def send(self, data: str) -> None:
        self.sent.append(json.loads(data))

    def push(self, data: dict[str, Any], *, kind: str = "CALLBACK", topic: str = TOPIC) -> str:
        message_id = uuid7().hex
        self.frames.put_nowait(
            json.dumps(
                {
                    "type": kind,
                    "headers": {"messageId": message_id, "topic": topic},
                    "data": json.dumps(data),
                }
            )
        )
        return message_id


class FakeDingTalk:
    def __init__(self) -> None:
        self.apps = {"demo_app": "demo_secret", "demo_other": "demo_secret2"}
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.answers: list[httpx.Response | Exception] = []
        self.sockets: list[FakeSocket] = []
        self.down = False
        self.tokens = 0
        self.staff: dict[str, str] = {}
        self.invalid: set[str] = set()
        self.asked: list[str] = []
        self.lookup: dict[str, Any] | Exception | None = None
        self.cards: dict[str, dict[str, Any]] = {}
        self.card_answers: list[httpx.Response | Exception] = []
        self.undelivered = ""

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def connect(self, uri: str, **_: Any) -> FakeSocket:
        assert "ticket=demo_ticket" in uri
        socket = FakeSocket()
        self.sockets.append(socket)
        return socket

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("连不上")
        body = json.loads(request.content)
        path = request.url.path
        if path == "/v1.0/oauth2/accessToken":
            if self.apps.get(body["appKey"]) != body["appSecret"]:
                return _refused()
            self.tokens += 1
            return httpx.Response(200, json={"accessToken": "demo_token", "expireIn": 7200})
        if path == "/v1.0/gateway/connections/open":
            if self.apps.get(body["clientId"]) != body["clientSecret"]:
                return _refused()
            return httpx.Response(
                200, json={"endpoint": "wss://dingtalk.invalid/connect", "ticket": "demo_ticket"}
            )
        if path == "/topapi/v2/user/getbymobile":
            assert request.url.host == "oapi.dingtalk.com"
            assert request.url.params["access_token"] == "demo_token"
            self.asked.append(body["mobile"])
            if isinstance(self.lookup, Exception):
                raise self.lookup
            if self.lookup is not None:
                return httpx.Response(200, json=self.lookup)
            staff = self.staff.get(body["mobile"])
            if staff is None:
                return httpx.Response(200, json={"errcode": 60121, "errmsg": "找不到该用户"})
            return httpx.Response(200, json={"errcode": 0, "result": {"userid": staff}})
        assert request.headers["x-acs-dingtalk-access-token"] == "demo_token"
        if path.startswith("/v1.0/card/"):
            return self._card(path, body)
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        self.sent.append((path, body))
        return httpx.Response(
            200,
            json={
                "processQueryKey": f"q{len(self.sent)}",
                "invalidStaffIdList": sorted(self.invalid & set(body.get("userIds") or ())),
            },
        )

    def _card(self, path: str, body: dict[str, Any]) -> httpx.Response:
        if self.card_answers:
            answer = self.card_answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        key = body["outTrackId"]
        if path.endswith("/createAndDeliver"):
            said = {"success": not self.undelivered, "errorMsg": self.undelivered}
            if not self.undelivered:
                self.cards[key] = {"made": body, "texts": [], "state": "processing"}
            return httpx.Response(200, json={"success": True, "result": {"deliverResults": [said]}})
        card = self.cards[key]
        if path.endswith("/streaming"):
            assert (body["key"], body["isFull"]) == ("content", True)
            card["texts"].append(body["content"])
            card["state"] = "done" if body["isFinalize"] else "typing"
        else:
            assert body["cardData"]["cardParamMap"] == {"flowStatus": "5"}
            card["state"] = "failed"
        return httpx.Response(200, json={"success": True, "result": True})

    def texts(self) -> list[str]:
        return [json.loads(body["msgParam"])["text"] for _, body in self.sent]


def _refused() -> httpx.Response:
    return httpx.Response(400, json={"code": "invalidClientSecret", "message": "密钥不对"})


def said(
    text: str,
    *,
    staff: str | None = "staff1",
    conversation: str = "cid-single",
    group: bool = False,
    corp: str = CORP,
    msg_id: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "msgId": msg_id or uuid7().hex,
        "conversationId": conversation,
        "conversationType": "2" if group else "1",
        "conversationTitle": "项目群" if group else None,
        "createAt": int(utcnow().timestamp() * 1000),
        "msgtype": "text",
        "text": {"content": text},
        "senderNick": "小明",
        "senderCorpId": corp,
        "chatbotCorpId": CORP,
        **({"senderStaffId": staff} if staff else {}),
        **extra,
    }
