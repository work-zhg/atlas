"""分析库接口（只有报表管理员能用；分析库的密码谁都看不到）。

GET    /v1/connection-kinds                      能添加的类型（其余的写「以后加」）
GET    /v1/connections                           本企业的分析库（带在用的数据集数）；平台提供的
                                                 不带地址和账号，改、删都回 403
POST   /v1/connections/test                      测试一个还没保存的连接（要填密码）
POST   /v1/connections                           添加：服务端先测试，通过才保存（201）
GET    /v1/connections/{conn}                    一个分析库
PUT    /v1/connections/{conn}                    改：地址、库、账号、密码变了要重新测试；带 version
POST   /v1/connections/{conn}/test               测试已保存的连接（可带改过的地址，
密码不填用原来的）
DELETE /v1/connections/{conn}                    删：还有数据集在用就 409
GET    /v1/connections/{conn}/tables             库里的表（带注释）；指标库没有表
GET    /v1/connections/{conn}/tables/{table}     表的字段（带注释），以及已经用它建的数据集
POST   /v1/connections/{conn}/promql             试一句 PromQL：现在有几条序列、带哪些标签
"""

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
from .deps import ManagerDep, ReportDep, SessionDep
from .views import ConnectionOut, connection_view

router = APIRouter(prefix="/v1", tags=["分析库"])


#: 界面上列出的类型：后面几种灰着，写「以后加」
class KindOut(TypedDict):
    """一种分析库；enabled=False 是还没支持的，界面上灰着。"""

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
        "note": "用 PostgreSQL 协议连；可以指定 Schema",
    },
    {
        "kind": DbKind.DORIS.value,
        "name": KIND_TEXT[DbKind.DORIS],
        "port": 9030,
        "enabled": True,
        "note": "用 MySQL 协议连 FE 的查询端口",
    },
    {
        "kind": DbKind.STARROCKS.value,
        "name": KIND_TEXT[DbKind.STARROCKS],
        "port": 9030,
        "enabled": True,
        "note": "用 MySQL 协议连 FE 的查询端口",
    },
    {
        "kind": DbKind.PROMETHEUS.value,
        "name": KIND_TEXT[DbKind.PROMETHEUS],
        "port": 9090,
        "enabled": True,
        "note": "指标库，用 PromQL 查；不用登录的话账号留空",
    },
    {"kind": "mysql", "name": "MySQL", "port": 3306, "enabled": False, "note": "以后加"},
    {"kind": "clickhouse", "name": "ClickHouse", "port": 8123, "enabled": False, "note": "以后加"},
]


class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: DbKind
    host: str = Field(min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    #: 指标库没有库，可以不登录：这两样留空
    database: str = Field(default="", max_length=128)
    schema_: str | None = Field(default=None, alias="schema", max_length=128)
    ssl_mode: SslMode = SslMode.DISABLE
    account: str = Field(default="", max_length=128)
    #: 改的时候不填 = 不改密码
    password: SecretStr | None = None
    description: str | None = Field(default=None, max_length=500)
    timeout_s: int | None = Field(default=None, ge=1)
    max_concurrent: int | None = Field(default=None, ge=1)
    #: 改的时候带上读到的版本号
    version: int | None = None

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def _filled(self) -> Self:
        if self.kind.sql and not (self.database.strip() and self.account.strip()):
            raise ValueError("要填数据库和账号")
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
    for t, n in used:
        by_table.setdefault(t, []).append(n)
    return [
        {"name": t.name, "comment": t.comment, "rows": t.rows, "datasets": by_table.get(t.name, [])}
        for t in await rp.connections(session).tables(conn_uuid)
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
    #: 出现过的值，最多 5 个
    examples: list[str]


class PromqlOut(TypedDict):
    #: 现在有几条序列
    series: int
    labels: list[PromqlLabel]


@router.post("/connections/{conn_uuid}/promql")
async def try_promql(
    conn_uuid: UUID, body: PromqlIn, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> PromqlOut:
    """建数据集、写指标时先看一眼：写得对不对、结果带哪些标签（它们会成为字段）。"""
    connections = rp.connections(session)
    conn = await connections.get(conn_uuid)
    try:
        found = await connections.sample(conn, body.expr)
    except DbError as exc:
        if exc.kind is DbErrorKind.BAD_QUERY:
            raise Invalid("EXPR_INVALID", f"PromQL 不对：{exc.message}", pos=0) from exc
        raise SourceUnreachable(conn.name, exc.message) from exc
    return {
        "series": len(found),
        "labels": [
            {"name": n, "examples": sorted({s.labels[n] for s in found if n in s.labels})[:5]}
            for n in labels_of(found)
        ],
    }
