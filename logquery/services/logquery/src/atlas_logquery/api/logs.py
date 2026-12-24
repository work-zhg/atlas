"""/ops/v1/logs：查日志、看每段时间有多少、有哪些服务；翻查询记录。

★ 都是 GET：查日志不改任何东西，在运营中心里有「只读」就能查。每查一次记一笔。
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_opsapi import OperatorStamp
from fastapi import APIRouter, Depends, Query, Request

from ..records import QueryRecord, QueryRecords
from ..search import Level, LogFilter, LogSearch

__all__ = ["LogRoutes"]

Word = Annotated[str, Query(max_length=200)]


def log_filter(
    start: datetime,
    end: datetime,
    request_id: Word = "",
    text: Word = "",
    service: Word = "",
    level: Level | None = None,
) -> LogFilter:
    return LogFilter(start, end, request_id.strip(), text.strip(), service.strip(), level)


Filter = Annotated[LogFilter, Depends(log_filter)]


class LogLineOut(TypedDict):
    at: str
    level: Level
    service: str
    message: str
    fields: dict[str, str]


class LogsOut(TypedDict):
    data: list[LogLineOut]
    #: 到了行数上限，后面还有：缩短时间范围或加条件
    truncated: bool


class VolumeSlot(TypedDict):
    at: str
    error: int
    warning: int
    info: int


class VolumeOut(TypedDict):
    data: list[VolumeSlot]


class ServicesOut(TypedDict):
    data: list[str]


class QueryRecordOut(TypedDict):
    record_uuid: UUID
    operator: str
    request_id: str
    text: str
    service: str
    level: str
    range_start: str
    range_end: str
    rows: int | None
    created_at: str


class QueryRecordsOut(TypedDict):
    data: list[QueryRecordOut]
    total: int


async def _operator(request: Request) -> OperatorStamp:
    """验签名，拿到运营中心带来的「谁操作的」。guard 由 app.py 放在 app.state。"""
    stamp: OperatorStamp = await request.app.state.ops_guard.verify(request)
    return stamp


Operator = Annotated[OperatorStamp, Depends(_operator)]


class LogRoutes:
    def __init__(self, search: LogSearch, records: QueryRecords) -> None:
        self._search = search
        self._records = records
        self.router = APIRouter(prefix="/logs", dependencies=[Depends(_operator)])
        self.router.add_api_route("/search", self.search, methods=["GET"])
        self.router.add_api_route("/volume", self.volume, methods=["GET"])
        self.router.add_api_route("/services", self.services, methods=["GET"])
        self.router.add_api_route("/records", self.list_records, methods=["GET"])

    async def search(self, f: Filter, op: Operator) -> LogsOut:
        record = await self._records.add(f, op)
        found = await self._search.search(f)
        await self._records.finish(record, len(found.lines))
        return {
            "data": [
                {
                    "at": line.at,
                    "level": line.level,
                    "service": line.service,
                    "message": line.message,
                    "fields": line.fields,
                }
                for line in found.lines
            ],
            "truncated": found.truncated,
        }

    async def volume(self, f: Filter) -> VolumeOut:
        return {
            "data": [
                {
                    "at": slot.at,
                    "error": slot.counts[Level.ERROR],
                    "warning": slot.counts[Level.WARNING],
                    "info": slot.counts[Level.INFO],
                }
                for slot in await self._search.volume(f)
            ]
        }

    async def services(self) -> ServicesOut:
        return {"data": await self._search.services()}

    async def list_records(
        self,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> QueryRecordsOut:
        rows, total = await self._records.page(offset=offset, limit=limit)
        return {"data": [_record(r) for r in rows], "total": total}


def _record(row: QueryRecord) -> QueryRecordOut:
    return {
        "record_uuid": row.record_uuid,
        "operator": row.operator_name,
        "request_id": row.request_id,
        "text": row.text,
        "service": row.service,
        "level": row.level,
        "range_start": iso(row.range_start),
        "range_end": iso(row.range_end),
        "rows": row.rows,
        "created_at": iso(row.created_at),
    }
