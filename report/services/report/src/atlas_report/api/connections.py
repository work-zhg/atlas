from __future__ import annotations

from typing import Self, TypedDict
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, SecretStr, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..connections import (
    DEFAULT_PORT,
    KIND_TEXT,
    ConnectionDraft,
    DbError,
    DbErrorKind,
    DbKind,
    SslMode,
    label_from_comment,
)
from ..connections.tester import TestReportOut
from ..datasets import Dataset, FieldKind, kind_of, labels_of
from ..errors import Invalid, SourceUnreachable
from ..i18n import t
from .deps import ManagerDep, ReportDep, SessionDep
from .views import ConnectionOut, connection_view

router = APIRouter(prefix="/v1", tags=["数据源"])


class KindOut(TypedDict):
    """一种数据源；enabled=False 是还没支持的，界面上灰着。"""

    kind: str
    name: str
    port: int
    enabled: bool
    note: str


_KINDS: list[KindOut] = [
    {
        "kind": DbKind.POSTGRESQL.value,
        "name": KIND_TEXT[DbKind.POSTGRESQL],
        "port": 5432,
        "enabled": True,
        "note": t("source.postgresAbout"),
    },
    {
        "kind": DbKind.DORIS.value,
        "name": KIND_TEXT[DbKind.DORIS],
        "port": 9030,
        "enabled": True,
        "note": t("source.mysqlAbout"),
    },
    {
        "kind": DbKind.STARROCKS.value,
        "name": KIND_TEXT[DbKind.STARROCKS],
        "port": 9030,
        "enabled": True,
        "note": t("source.mysqlAbout"),
    },
    {
        "kind": DbKind.PROMETHEUS.value,
        "name": KIND_TEXT[DbKind.PROMETHEUS],
        "port": 9090,
        "enabled": True,
        "note": t("source.prometheusAbout"),
    },
    {
        "kind": "mysql",
        "name": "MySQL",
        "port": 3306,
        "enabled": False,
        "note": t("source.comingSoon"),
    },
    {
        "kind": "clickhouse",
        "name": "ClickHouse",
        "port": 8123,
        "enabled": False,
        "note": t("source.comingSoon"),
    },
]


class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: DbKind
    host: str = Field(min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str = Field(default="", max_length=128)
    schema_: str | None = Field(default=None, alias="schema", max_length=128)
    ssl_mode: SslMode = SslMode.DISABLE
    account: str = Field(default="", max_length=128)
    password: SecretStr | None = None
    description: str | None = Field(default=None, max_length=500)
    timeout_s: int | None = Field(default=None, ge=1)
    max_concurrent: int | None = Field(default=None, ge=1)
    version: int | None = None

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def _filled(self) -> Self:
        if self.kind.sql and not (self.database.strip() and self.account.strip()):
            raise ValueError(t("source.accountRequired"))
        return self

    def draft(self) -> ConnectionDraft:
        return ConnectionDraft(
            name=self.name,
            kind=self.kind,
            host=self.host,
            port=self.port or DEFAULT_PORT[self.kind],
            database=self.database,
            schema=self.schema_,
            ssl_mode=self.ssl_mode,
            account=self.account,
            password=self.password,
            description=self.description,
            timeout_s=self.timeout_s,
            max_concurrent=self.max_concurrent,
        )


async def _usage(session: AsyncSession) -> dict[UUID, int]:
    rows = (
        await session.execute(select(Dataset.conn_uuid, func.count()).group_by(Dataset.conn_uuid))
    ).all()
    return {r[0]: int(r[1]) for r in rows}


@router.get("/connection-kinds")
async def kinds(_: ManagerDep) -> list[KindOut]:
    return _KINDS


@router.get("/connections")
async def list_connections(
    _: ManagerDep, rp: ReportDep, session: SessionDep
) -> list[ConnectionOut]:
    usage = await _usage(session)
    return [
        connection_view(c, usage.get(c.conn_uuid, 0)) for c in await rp.connections(session).list()
    ]


@router.post("/connections/test")
async def test_draft(
    body: ConnectionIn, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> TestReportOut:
    report = await rp.connections(session).test_draft(body.draft())
    return report.view()


class ConnectionSavedOut(TypedDict):
    connection: ConnectionOut
    report: TestReportOut


@router.post("/connections", status_code=201)
async def add(
    body: ConnectionIn, c: ManagerDep, rp: ReportDep, session: SessionDep
) -> ConnectionSavedOut:
    conn, report = await rp.connections(session).add(body.draft(), c.operator_uid)
    return {"connection": connection_view(conn, 0), "report": report.view()}


@router.get("/connections/{conn_uuid}")
async def get_connection(
    conn_uuid: UUID, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> ConnectionOut:
    conn = await rp.connections(session).get(conn_uuid)
    return connection_view(conn, (await _usage(session)).get(conn_uuid, 0))


class ConnectionUpdatedOut(TypedDict):
    connection: ConnectionOut
    report: TestReportOut | None


@router.put("/connections/{conn_uuid}")
async def update(
    conn_uuid: UUID, body: ConnectionIn, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> ConnectionUpdatedOut:
    conn, report = await rp.connections(session).update(
        conn_uuid, body.draft(), expected_version=body.version or 0
    )
    return {
        "connection": connection_view(conn, (await _usage(session)).get(conn_uuid, 0)),
        "report": report.view() if report else None,
    }


@router.post("/connections/{conn_uuid}/test")
async def test_saved(
    conn_uuid: UUID,
    _: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
    body: ConnectionIn | None = None,
) -> TestReportOut:
    report = await rp.connections(session).test_saved(conn_uuid, body.draft() if body else None)
    return report.view()


@router.delete("/connections/{conn_uuid}", status_code=204)
async def remove(conn_uuid: UUID, _: ManagerDep, rp: ReportDep, session: SessionDep) -> Response:
    await rp.connections(session).remove(conn_uuid)
    return Response(status_code=204)


class TableRow(TypedDict):
    name: str
    comment: str
    rows: int | None
    datasets: list[str]


@router.get("/connections/{conn_uuid}/tables")
async def tables(
    conn_uuid: UUID, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> list[TableRow]:
    used = (
        await session.execute(
            select(Dataset.table_name, Dataset.name).where(Dataset.conn_uuid == conn_uuid)
        )
    ).all()
    by_table: dict[str, list[str]] = {}
    for table, name in used:
        by_table.setdefault(table, []).append(name)
    return [
        {
            "name": info.name,
            "comment": info.comment,
            "rows": info.rows,
            "datasets": by_table.get(info.name, []),
        }
        for info in await rp.connections(session).tables(conn_uuid)
    ]


class TableColumn(TypedDict):
    name: str
    db_type: str
    comment: str
    label: str
    kind: FieldKind


class TableColumnsOut(TypedDict):
    table: str
    columns: list[TableColumn]


@router.get("/connections/{conn_uuid}/tables/{table}")
async def columns(
    conn_uuid: UUID, table: str, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> TableColumnsOut:
    cols = await rp.connections(session).describe(conn_uuid, table)
    return {
        "table": table,
        "columns": [
            {
                "name": c.name,
                "db_type": c.db_type,
                "comment": c.comment,
                "label": label_from_comment(c.comment, c.name),
                "kind": kind_of(c.db_type),
            }
            for c in cols
        ],
    }


class PromqlIn(BaseModel):
    expr: str = Field(min_length=1, max_length=4000)


class PromqlLabel(TypedDict):
    name: str
    examples: list[str]


class PromqlOut(TypedDict):
    series: int
    labels: list[PromqlLabel]


@router.post("/connections/{conn_uuid}/promql")
async def try_promql(
    conn_uuid: UUID, body: PromqlIn, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> PromqlOut:
    """建数据集、写指标时先看一眼：写得对不对、结果带哪些标签（它们会成为字段）。"""
    connections = rp.connections(session)
    conn = await connections.get(conn_uuid)
    await connections.release_session()
    try:
        found = await connections.sample(conn, body.expr)
    except DbError as exc:
        if exc.kind is DbErrorKind.BAD_QUERY:
            raise Invalid("EXPR_INVALID", t("promql.wrong", problem=exc.message), pos=0) from exc
        raise SourceUnreachable(conn.shown, exc.message) from exc
    return {
        "series": len(found),
        "labels": [
            {"name": n, "examples": sorted({s.labels[n] for s in found if n in s.labels})[:5]}
            for n in labels_of(found)
        ],
    }
