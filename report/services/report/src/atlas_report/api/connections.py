from __future__ import annotations

from typing import Annotated, Self, TypedDict
from uuid import UUID

from atlas_dataviews.routes import MetricsOut, metrics_like
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, SecretStr, model_validator

from ..connections import (
    DEFAULT_PORT,
    KIND_TEXT,
    ConnectionDraft,
    DbKind,
    SslMode,
    label_from_comment,
)
from ..connections.tester import TestReportOut
from ..datasets import FieldKind, kind_of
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


@router.get("/connection-kinds")
async def kinds(_: ManagerDep) -> list[KindOut]:
    return _KINDS


@router.get("/connections")
async def list_connections(
    _: ManagerDep, rp: ReportDep, session: SessionDep
) -> list[ConnectionOut]:
    used = await rp.datasets(session).per_connection()
    return [
        connection_view(c, used.get(c.conn_uuid, 0)) for c in await rp.connections(session).list()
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
    return connection_view(conn, (await rp.datasets(session).per_connection()).get(conn_uuid, 0))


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
        "connection": connection_view(
            conn, (await rp.datasets(session).per_connection()).get(conn_uuid, 0)
        ),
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
    """正在用它的数据集不会一起删，会取不到数据。"""
    await rp.connections(session).remove(conn_uuid)
    return Response(status_code=204)


class TableRow(TypedDict):
    name: str
    comment: str
    rows: int | None


@router.get("/connections/{conn_uuid}/tables")
async def tables(
    conn_uuid: UUID, _: ManagerDep, rp: ReportDep, session: SessionDep
) -> list[TableRow]:
    return [
        {
            "name": info.name,
            "comment": info.comment,
            "rows": info.rows,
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


@router.get("/connections/{conn_uuid}/metrics")
async def metrics(
    conn_uuid: UUID,
    _: ManagerDep,
    rp: ReportDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)] = "",
) -> MetricsOut:
    """按名称、说明搜一个 Prometheus 数据源里的指标，最多 50 个。"""
    return metrics_like(await rp.connections(session).metrics(conn_uuid), q)
