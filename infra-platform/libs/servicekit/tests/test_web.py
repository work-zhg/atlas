from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from enum import StrEnum
from typing import Any

import httpx
import pytest
from atlas_base import SYSTEM_BUSY, AppError, RequestContext, current_context, entering
from atlas_servicekit import ErrorBody, ErrorCatalog, install, internal_client
from atlas_servicekit.http import observed_transport
from atlas_servicekit.i18n import t
from atlas_servicekit.validation import said_fields
from fastapi import APIRouter, FastAPI, HTTPException, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.exc import TimeoutError as PoolTimeout

RID = "0123456789abcdef0123456789abcdef"


class Taken(AppError):
    status_code = 409

    def __init__(self, name: str) -> None:
        super().__init__("NAME_TAKEN", "已经有同名的，换个名字", name=name)


class Upstream(AppError):
    status_code = 502

    def __init__(self) -> None:
        super().__init__("UPSTREAM", "用户中心返回 HTTP 500：NullPointer", host="10.0.0.1")


class Queueing(AppError):
    status_code = 503
    public = True
    retry_after_s = 3

    def __init__(self) -> None:
        super().__init__("QUERY_QUEUED", "这个库正忙，几秒后再试")


CATALOG = ErrorCatalog(
    {
        "NAME_TAKEN": (409, "已经有同名的"),
        "QUERY_QUEUED": (503, "库正忙，要排队"),
        "UPSTREAM": ((502, 504), "上游出错"),
    }
)


class Body(BaseModel):
    count: int


def build(**options: Any) -> TestClient:
    app = FastAPI()
    router = APIRouter(prefix="/v1/boards")

    @router.get("/{board}")
    async def board(board: str) -> dict[str, str]:
        here = current_context()
        return {"board": board, "seen": here.request_id if here else ""}

    @router.post("")
    async def create(body: Body) -> Body:
        return body

    app.include_router(router)

    @app.get("/raise/{what}")
    async def fail(what: str) -> None:
        raise {
            "taken": lambda: Taken("周报"),
            "upstream": Upstream,
            "queueing": Queueing,
            "bug": lambda: RuntimeError("密码是 hunter2"),
            "pool": lambda: PoolTimeout("QueuePool limit"),
            "down": lambda: httpx.ConnectError("refused"),
            "http": lambda: HTTPException(404, "没有这个连接"),
            "http-dict": lambda: HTTPException(409, {"reason": "locked"}),
            "http-502": lambda: HTTPException(502, "connect to 10.0.0.1 failed"),
            "http-422": lambda: HTTPException(422, "名字不能带空格"),
        }[what]()

    @app.get("/stream")
    async def stream(broken: bool = False) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            yield b"data: 1\n\n"
            if broken:
                raise RuntimeError("断了")

        return StreamingResponse(body(), media_type="text/event-stream")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {}

    @app.websocket("/ws/{token}")
    async def ws(socket: WebSocket, token: str) -> None:
        await socket.accept()
        here = current_context()
        await socket.send_text(here.request_id if here else "")
        await socket.close()

    install(app, **{"catalog": CATALOG, **options})
    return TestClient(app)


def count(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_the_request_id_is_kept_and_visible_inside() -> None:
    r = build().get("/v1/boards/b1", headers={"X-Request-Id": RID})
    assert r.headers["x-request-id"] == RID and r.json()["seen"] == RID


def test_a_malformed_request_id_is_replaced() -> None:
    r = build().get("/v1/boards/b1", headers={"X-Request-Id": "abc\\n {forged: 1}"})
    got = r.headers["x-request-id"]
    assert len(got) == 32 and r.json()["seen"] == got


def test_named_errors_keep_their_own_words() -> None:
    r = build().get("/raise/taken", headers={"X-Request-Id": RID})
    assert r.status_code == 409
    assert r.json() == {
        "code": "NAME_TAKEN",
        "message": "已经有同名的，换个名字",
        "details": {"name": "周报"},
        "request_id": RID,
    }


@pytest.mark.parametrize("what", ["upstream", "bug", "pool", "down", "http-502"])
def test_what_users_cannot_fix_only_says_busy(what: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        r = build().get(f"/raise/{what}")
    body = r.json()
    assert r.status_code >= 500 and body["message"] == SYSTEM_BUSY and body["details"] == {}
    assert "10.0.0.1" not in r.text and "hunter2" not in r.text
    assert any(rec.levelno >= logging.WARNING for rec in caplog.records), "原文要进日志"


def test_the_status_says_whether_retrying_helps() -> None:
    client = build()
    assert client.get("/raise/bug").status_code == 500
    pool = client.get("/raise/pool")
    assert (pool.status_code, pool.json()["code"]) == (503, "DB_BUSY")
    assert pool.headers["retry-after"] == "2"
    assert client.get("/raise/down").json()["code"] == "DEPENDENCY_UNAVAILABLE"
    queueing = client.get("/raise/queueing")
    assert queueing.json()["message"] == "这个库正忙，几秒后再试"
    assert queueing.headers["retry-after"] == "3"


def test_validation_does_not_echo_the_input() -> None:
    r = build().post("/v1/boards", json={"count": "hunter2"})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    assert r.json()["details"]["errors"][0]["loc"] == ["body", "count"]
    assert "hunter2" not in r.text


def test_plain_http_exceptions_use_the_same_format() -> None:
    client = build()
    body = client.get("/raise/http").json()
    assert (body["code"], body["message"]) == ("NOT_FOUND", "没有这个连接")
    locked = client.get("/raise/http-dict").json()
    assert (locked["code"], locked["details"]) == ("CONFLICT", {"reason": "locked"})
    rejected = client.get("/raise/http-422").json()
    assert (rejected["code"], rejected["message"]) == ("VALIDATION_FAILED", "名字不能带空格")
    unknown = client.get("/nowhere")
    assert unknown.json()["message"] == "没有这个地址"
    for r in (client.get("/raise/taken"), client.get("/raise/upstream"), unknown):
        assert set(r.json()) == {"code", "message", "details", "request_id"}


def test_an_unregistered_code_or_status_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    monkeypatch.setattr(ErrorCatalog, "report", said.append)
    unknown = build(catalog=ErrorCatalog()).get("/raise/taken")
    assert unknown.status_code == 409 and unknown.json()["code"] == "NAME_TAKEN"
    build(catalog=ErrorCatalog({"NAME_TAKEN": (400, "已经有同名的")})).get("/raise/taken")
    assert said == [
        "GET /raise/taken：错误码 NAME_TAKEN 没有登记在 CATALOG 里",
        "GET /raise/taken：错误码 NAME_TAKEN 登记的状态码是 (400,)，回的是 409",
    ]


def test_the_api_description_lists_what_can_go_wrong() -> None:
    document = build().get("/openapi.json").json()
    schemas = document["components"]["schemas"]
    codes = schemas["ErrorCode"]
    assert {"NAME_TAKEN", "UPSTREAM", "VALIDATION_FAILED", "INTERNAL"} <= set(codes["enum"])
    assert "UPSTREAM（502、504）：上游出错" in codes["description"]
    assert set(schemas["ErrorBody"]["required"]) == {"code", "message", "details", "request_id"}
    created = document["paths"]["/v1/boards"]["post"]["responses"]
    failed = created["default"]["content"]["application/json"]["schema"]
    assert failed == {"$ref": "#/components/schemas/ErrorBody"}
    assert "422" not in created and "HTTPValidationError" not in schemas


def test_an_app_speaking_another_protocol_writes_errors_its_own_way() -> None:
    client = build(protocol=lambda body: {"error": {"message": body.message}})
    assert client.get("/raise/bug").json() == {"error": {"message": SYSTEM_BUSY}}
    assert client.get("/nowhere").json() == {"error": {"message": "没有这个地址"}}
    assert "ErrorBody" not in client.get("/openapi.json").text


def test_callers_read_back_what_the_other_service_said() -> None:
    client = build()
    taken = ErrorBody.read(client.get("/raise/taken"))
    assert (taken.code, taken.message) == ("NAME_TAKEN", "已经有同名的，换个名字")
    assert taken.details == {"name": "周报"} and taken.request_id


@pytest.mark.parametrize("answer", ["<html>bad gateway</html>", '["x"]', '{"detail": "x"}'])
def test_answers_from_something_in_between_only_keep_the_status(answer: str) -> None:
    body = ErrorBody.read(httpx.Response(502, text=answer))
    assert (body.code, body.message, dict(body.details)) == ("HTTP_502", answer, {})


def test_metrics_use_the_route_template_not_the_path() -> None:
    client = build()
    ok = {"method": "GET", "route": "/v1/boards/{board}", "status": "200"}
    before = count("http_requests_total", **ok)
    client.get("/v1/boards/a")
    client.get("/v1/boards/b")
    assert count("http_requests_total", **ok) == before + 2
    lost = {"method": "GET", "route": "(没有这个地址)", "status": "404"}
    before = count("http_requests_total", **lost)
    client.get("/wp-admin/1")
    client.get("/wp-admin/2")
    assert count("http_requests_total", **lost) == before + 2
    assert count("http_requests_in_progress") == 0


def test_streams_are_counted_but_not_timed() -> None:
    client = build()
    timed = {"method": "GET", "route": "/stream"}
    seen = count("http_requests_total", **timed, status="200")
    assert client.get("/stream").text == "data: 1\n\n"
    assert count("http_requests_total", **timed, status="200") == seen + 1
    assert count("http_request_duration_seconds_count", **timed) == 0


def test_a_failure_halfway_through_the_response_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(RuntimeError, match="断了"):
        build().get("/stream?broken=true")
    assert any("发到一半" in r.getMessage() and r.exc_info for r in caplog.records)


def test_one_access_line_per_request_without_the_real_path(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = build()
    with caplog.at_level(logging.INFO, logger="atlas.access"):
        client.get("/v1/boards/secret-token?key=hunter2")
        client.get("/healthz")
        with client.websocket_connect("/ws/secret-token", headers={"X-Request-Id": RID}) as ws:
            assert ws.receive_text() == RID
    lines = [r.getMessage() for r in caplog.records if r.name == "atlas.access"]
    assert lines == ["GET /v1/boards/{board} → 200", "WEBSOCKET /ws/{token} 断开"]


async def test_internal_calls_carry_the_request_id_and_external_ones_do_not() -> None:
    from atlas_base import RequestContext, entering

    seen: list[str | None] = []
    causes: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-request-id"))
        causes.append(request.headers.get("x-caused-by"))
        return httpx.Response(503 if "busy" in request.url.path else 200)

    transport = httpx.MockTransport(answer)
    failed = {"target": "uc-test", "outcome": "server_error"}
    before = count("http_client_requests_total", **failed)
    with entering(RequestContext(RID, caused_by="b" * 32)):
        async with internal_client("uc-test", "http://uc/", transport=transport) as client:
            await client.get("/v1/x")
            await client.get("/busy")
        outside = httpx.AsyncClient(transport=observed_transport("vendor-test", transport))
        await outside.get("http://vendor/v1")
        await outside.aclose()
    assert seen == [RID, RID, None]
    assert causes == ["b" * 32, "b" * 32, None]
    assert count("http_client_requests_total", **failed) == before + 1
    assert count("http_client_requests_total", target="vendor-test", outcome="ok") >= 1


async def test_unreachable_is_its_own_outcome() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async with internal_client("down-test", transport=httpx.MockTransport(refuse)) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get("http://down/")
    assert count("http_client_requests_total", target="down-test", outcome="unreachable") >= 1


@pytest.mark.parametrize(
    ("method", "internal", "tries"), [("GET", True, 2), ("POST", True, 1), ("GET", False, 1)]
)
async def test_a_read_on_a_dropped_connection_is_asked_once_more(
    method: str, internal: bool, tries: int
) -> None:
    asked: list[str] = []

    def drop_first(request: httpx.Request) -> httpx.Response:
        asked.append(request.method)
        if len(asked) == 1:
            raise httpx.RemoteProtocolError("Server disconnected", request=request)
        return httpx.Response(200)

    transport = observed_transport(
        "dropped-test", httpx.MockTransport(drop_first), internal=internal
    )
    async with httpx.AsyncClient(transport=transport) as client:
        if tries == 1:
            with pytest.raises(httpx.RemoteProtocolError):
                await client.request(method, "http://x/")
        else:
            assert (await client.request(method, "http://x/")).status_code == 200
    assert asked == [method] * tries


def test_errors_speak_the_language_of_the_request() -> None:
    client = build()
    english = client.get("/raise/upstream", headers={"Accept-Language": "en-US"}).json()
    assert english["message"] == "The system is busy. Please try again later."
    assert client.get("/raise/upstream").json()["message"] == SYSTEM_BUSY
    unsupported = client.get("/nowhere", headers={"Accept-Language": "fr-FR"}).json()
    assert unsupported["message"] == "没有这个地址"


def spoken_api() -> APIRouter:
    router = APIRouter(prefix="/spoken")
    note = t("field.required")

    @router.get("/awaited")
    async def awaited() -> dict[str, Any]:
        return {"note": note, "rows": [{"why": note, "n": 1}, {"why": "用户写的", "n": 2}]}

    @router.get("/called")
    def called() -> list[str]:
        return [note]

    @router.get("/file")
    async def file() -> StreamingResponse:
        return StreamingResponse(iter([b"raw"]), media_type="text/plain")

    return router


def test_answers_speak_the_language_of_the_request() -> None:
    outer = APIRouter()
    outer.include_router(spoken_api())
    english = {"Accept-Language": "en-US"}
    for _ in range(2):
        app = FastAPI()
        app.include_router(outer, prefix="/v1")
        install(app)
        client = TestClient(app)
        assert client.get("/v1/spoken/awaited", headers=english).json() == {
            "note": "Required",
            "rows": [{"why": "Required", "n": 1}, {"why": "用户写的", "n": 2}],
        }
        assert client.get("/v1/spoken/awaited").json()["note"] == "必填"
        assert client.get("/v1/spoken/called", headers=english).json() == ["Required"]
        assert client.get("/v1/spoken/file", headers=english).text == "raw"
        described = client.get("/openapi.json").json()["paths"]["/v1/spoken/called"]["get"]
        assert described["summary"] == "Called"


def test_untranslated_errors_stay_chinese() -> None:
    r = build().get("/raise/taken", headers={"Accept-Language": "en-US"})
    assert r.json()["message"] == "已经有同名的，换个名字"


@pytest.mark.parametrize(
    ("sent", "chinese", "english"),
    [
        ({}, "必填", "Required"),
        ({"count": "x"}, "要填整数", "Must be a whole number"),
    ],
)
def test_validation_messages_are_translated(
    sent: dict[str, Any], chinese: str, english: str
) -> None:
    client = build()
    assert client.post("/v1/boards", json=sent).json()["details"]["errors"][0]["msg"] == chinese
    r = client.post("/v1/boards", json=sent, headers={"Accept-Language": "en-US"}).json()
    assert r["details"]["errors"][0]["msg"] == english
    assert r["message"] == "Some fields are invalid"


class Level(StrEnum):
    READ = "read"
    WRITE = "write"


class Grant(BaseModel):
    level: Level
    name: str = Field(max_length=3)
    days: int = Field(default=1, ge=1)

    @field_validator("name")
    @classmethod
    def plain(cls, value: str) -> str:
        if value == "bad":
            raise ValueError(t("field.tooShort", min_length=value))
        return value


def test_each_kind_of_mistake_says_what_is_expected() -> None:
    with pytest.raises(ValidationError) as caught:
        Grant.model_validate({"level": "own", "name": "abcd", "days": 0})
    said = [e["msg"] for e in said_fields(caught.value.errors())]
    assert said == ["只能是 'read'、'write'", "最多 3 个字符", "不能小于 1"]
    with entering(RequestContext(RID, locale="en-US")):
        said = [e["msg"] for e in said_fields(caught.value.errors())]
    assert said == ["Must be 'read', 'write'", "At most 3 characters", "Must be at least 1"]


def test_our_own_validators_keep_their_words() -> None:
    with pytest.raises(ValidationError) as caught:
        Grant.model_validate({"level": "read", "name": "bad"})
    assert [e["msg"] for e in said_fields(caught.value.errors())] == ["至少 bad 个字符"]


async def test_calls_to_our_own_services_carry_the_language() -> None:
    seen: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("accept-language"))
        return httpx.Response(200)

    with entering(RequestContext(RID, locale="en-US")):
        async with internal_client(
            "uc-test", "http://uc/", transport=httpx.MockTransport(answer)
        ) as client:
            await client.get("/v1/x")
    assert seen == ["en-US"]
