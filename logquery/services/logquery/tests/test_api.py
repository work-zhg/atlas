from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode

import httpx
import mock_pg
import pytest
from atlas_jobs import NoParams
from atlas_logquery.api.app import create_app
from atlas_logquery.db.session import Sessions
from atlas_logquery.records import QueryRecords, RecordCleanup
from atlas_logquery.search import LogStore
from atlas_logquery.settings import LogQuerySettings
from atlas_opsapi import OperatorStamp, sign
from conftest import OPS_KEY
from fastapi import FastAPI

START = datetime(2026, 12, 24, 1, 0, tzinfo=UTC)


class FakeLogs:
    def __init__(self) -> None:
        self.lines: list[dict[str, str]] = []
        self.asked: list[dict[str, str]] = []
        self.status = 200
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        self.asked.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        if self.status != 200:
            return httpx.Response(self.status, text="cannot parse query")
        match request.url.path.rsplit("/", 1)[-1]:
            case "query":
                body = "\n".join(json.dumps(x, ensure_ascii=False) for x in self.lines)
                return httpx.Response(200, text=body)
            case "hits":
                at = ["2026-12-24T01:00:00Z", "2026-12-24T01:01:00Z"]
                hits = [
                    {"fields": {"level": "ERROR"}, "timestamps": at[1:], "values": [3]},
                    {"fields": {"level": "CRITICAL"}, "timestamps": at[1:], "values": [1]},
                    {"fields": {"level": "INFO"}, "timestamps": at, "values": [5, 6]},
                ]
                return httpx.Response(200, json={"hits": hits})
        values = [{"value": "report", "hits": 1}, {"value": "agent", "hits": 9}, {"value": ""}]
        return httpx.Response(200, json={"values": values})


class Ops:
    def __init__(self, app: FastAPI, logs: FakeLogs) -> None:
        self.app, self.logs = app, logs
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )

    async def __call__(self, path: str, *, status: int = 200, **query: Any) -> Any:
        full = f"/ops/v1/logs{path}" + (f"?{urlencode(query)}" if query else "")
        stamp = OperatorStamp(operator_name="小李")
        r = await self.http.get(full, headers=sign(OPS_KEY.encode(), "GET", full, b"", stamp=stamp))
        assert r.status_code == status, r.text
        return r.json()

    async def search(self, *, hours: float = 1, status: int = 200, **query: Any) -> Any:
        return await self("/search", status=status, **span(hours), **query)


def span(hours: float = 1) -> dict[str, str]:
    return {"start": START.isoformat(), "end": (START + timedelta(hours=hours)).isoformat()}


@pytest.fixture
async def ops(sessions: Sessions) -> AsyncIterator[Ops]:
    logs = FakeLogs()
    store = LogStore("http://logs.invalid", timeout_s=15, transport=httpx.MockTransport(logs))
    app = create_app(settings=LogQuerySettings(), sessions=sessions, store=store)
    made = Ops(app, logs)
    yield made
    await made.http.aclose()
    await store.aclose()


async def test_signature_is_required(ops: Ops) -> None:
    for path in ("search", "volume", "services", "records"):
        assert (await ops.http.get(f"/ops/v1/logs/{path}")).status_code == 401
    assert (await ops.http.get("/healthz")).status_code == 200


async def test_lines(ops: Ops) -> None:
    ops.logs.lines = [
        {
            "_time": "2026-12-24T01:00:01Z",
            "_msg": "出错了",
            "_stream": "{}",
            "level": "ERROR",
            "service": "report",
            "request_id": "r-1",
            "exc": "Traceback…",
            "empty": "",
        }
    ]
    found = await ops.search(request_id=" r-1 ")
    assert found["truncated"] is False
    (line,) = found["data"]
    assert (line["level"], line["service"], line["message"]) == ("error", "report", "出错了")
    assert line["fields"] == {"exc": "Traceback…", "request_id": "r-1"}
    assert ops.logs.asked[-1]["query"].endswith("| sort by (_time) limit 501"), "按编号查：从头看"
    await ops.search(text="x")
    assert ops.logs.asked[-1]["query"].endswith("| sort by (_time desc) limit 501")


async def test_too_many_lines(ops: Ops) -> None:
    ops.logs.lines = [{"_time": "t", "_msg": str(i)} for i in range(501)]
    found = await ops.search()
    assert (len(found["data"]), found["truncated"]) == (500, True)
    assert found["data"][0]["level"] == "info"


@pytest.mark.parametrize("hours", [0, -1, 24 * 8])
async def test_time_range_is_checked(ops: Ops, hours: int) -> None:
    refused = await ops.search(hours=hours, status=422)
    assert refused["code"] == "TIME_RANGE"
    naive = {"start": "2026-12-24T01:00:00", "end": "2026-12-24T02:00:00"}
    assert (await ops("/search", status=422, **naive))["code"] == "TIME_RANGE"
    assert ops.logs.asked == []


async def test_volume_by_level(ops: Ops) -> None:
    found = await ops("/volume", **span(), level="error")
    assert found["data"] == [
        {"at": "2026-12-24T01:00:00Z", "error": 0, "warning": 0, "info": 5},
        {"at": "2026-12-24T01:01:00Z", "error": 4, "warning": 0, "info": 6},
    ]
    assert ops.logs.asked[-1]["step"] == "60s"
    assert "level:" not in ops.logs.asked[-1]["query"]


async def test_services(ops: Ops) -> None:
    assert (await ops("/services"))["data"] == ["agent", "report"]


async def test_who_searched_what(ops: Ops) -> None:
    ops.logs.lines = [{"_time": "t", "_msg": "a"}]
    await ops.search(request_id="r-1")
    ops.logs.down = True
    assert (await ops.search(text="查不成也记", status=503))["code"] == "LOGS_UNREACHABLE"
    ops.logs.down, ops.logs.status = False, 400
    assert (await ops.search(level="error", status=422))["code"] == "LOGS_REFUSED"
    page = await ops("/records", limit=2)
    assert page["total"] == 3
    assert [(r["operator"], r["text"], r["level"], r["rows"]) for r in page["data"]] == [
        ("小李", "", "error", None),
        ("小李", "查不成也记", "", None),
    ]
    (first,) = (await ops("/records", offset=2))["data"]
    assert (first["request_id"], first["rows"]) == ("r-1", 1)


@pytest.mark.parametrize(
    ("status", "code"),
    [(429, "LOGS_BUSY"), (503, "LOGS_BUSY"), (500, "LOGS_UNREACHABLE")],
)
async def test_queueing_and_broken_are_told_apart(ops: Ops, status: int, code: str) -> None:
    ops.logs.status = status
    assert (await ops.search(status=503))["code"] == code


async def test_old_records_are_deleted(ops: Ops, sessions: Sessions) -> None:
    await ops.search()
    records = QueryRecords(sessions)
    for days, left in ((179, 1), (181, 0)):
        later = datetime.now(UTC) + timedelta(days=days)
        job = RecordCleanup(records, lambda: 180, lambda now=later: now)
        await job.execute(None, NoParams())  # type: ignore[arg-type]
        assert len(mock_pg.rows("lq_query_record")) == left


async def test_start_and_stop(ops: Ops) -> None:
    async with ops.app.router.lifespan_context(ops.app):
        assert (await ops.http.get("/healthz")).status_code == 200
