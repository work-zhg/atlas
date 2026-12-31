from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
from atlas_dataplatform.views import Tenant
from atlas_dataplatform.warehouse import (
    LoadState,
    LoadStatus,
    Slice,
    Span,
    Staging,
    TableSpec,
    ViewSpec,
    WarehouseError,
    WarehouseErrorKind,
    Zone,
)
from sqlglot import exp, parse_one

Row = dict[str, Any]


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **delta: float) -> None:
        self.now += timedelta(**delta)


def beijing(text: str) -> datetime:
    return (datetime.fromisoformat(text) - timedelta(hours=8)).replace(tzinfo=UTC)


class FakeWarehouse:
    def __init__(self) -> None:
        self.live: dict[tuple[str, str], list[Row]] = {}
        self.staged: dict[str, dict[str, tuple[date, list[Row]]]] = {}
        self.results: dict[str, Callable[[date], list[Row]]] = {}
        self.sql: dict[str, str] = {}
        self.labels: dict[str, LoadState] = {}
        self.killed: list[str] = []
        self.databases: dict[str, list[ViewSpec]] = {}
        self.dropped: list[str] = []
        self.published: list[str] = []
        self.small: dict[str, dict[str, tuple[object, ...]]] = {}
        self.ensured: set[str] = set()
        self.purged: list[tuple[str, UUID]] = []
        self.errors: dict[str, list[Exception]] = {}
        self.gate: asyncio.Event | None = None

    @staticmethod
    def _part(table: TableSpec, day: date) -> tuple[str, str]:
        return table.name, table.partition(day)

    async def aclose(self) -> None: ...

    async def ensure(self, table: TableSpec) -> None:
        self.ensured.add(table.name)

    async def ensure_freshness(self) -> None:
        self.ensured.add("data_freshness")

    async def add_temp(self, staging: Staging) -> None:
        assert staging.table.name in self.ensured, "先建表，再开块"
        self.staged[staging.table.name] = {staging.name: (staging.biz_date, [])}

    def _temp(self, staging: Staging) -> list[Row]:
        found = self.staged.get(staging.table.name, {}).get(staging.name)
        if found is None:
            raise WarehouseError(WarehouseErrorKind.REJECTED, f"没有临时块 {staging.name}")
        return found[1]

    def load(self, table: str, name: str, rows: Sequence[Row]) -> None:
        self.staged[table][name][1].extend(rows)

    async def replace(self, staging: Staging) -> None:
        rows = self._temp(staging)
        self.live[self._part(staging.table, staging.biz_date)] = rows
        del self.staged[staging.table.name][staging.name]

    async def exists(self, staging: Staging) -> bool:
        return staging.name in self.staged.get(staging.table.name, {})

    async def drop_temp(self, staging: Staging) -> None:
        self.staged.get(staging.table.name, {}).pop(staging.name, None)

    async def temps(self, table: TableSpec) -> list[str]:
        return list(self.staged.get(table.name, {}))

    async def drop_temps(self, table: TableSpec, names: Sequence[str]) -> None:
        for n in names:
            self.staged[table.name].pop(n, None)

    async def drop_dates(self, table: TableSpec, dates: Sequence[date]) -> None:
        for d in dates:
            self.live.pop(self._part(table, d), None)

    def _rows(self, piece: Slice) -> list[Row]:
        if piece.staging is not None:
            return self._temp(Staging(piece.table, piece.biz_date, piece.staging))
        return self.live.get(self._part(piece.table, piece.biz_date), [])

    async def rows(self, piece: Slice) -> int:
        return len(self._rows(piece))

    async def total(self, piece: Slice, column: str) -> Decimal:
        return sum((Decimal(str(r.get(column) or 0)) for r in self._rows(piece)), Decimal(0))

    async def totals(self, piece: Slice, column: str, by: str) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for r in self._rows(piece):
            out[str(r[by])] = out.get(str(r[by]), Decimal(0)) + Decimal(str(r.get(column) or 0))
        return out

    async def missing(self, piece: Slice, columns: Sequence[str]) -> int:
        return sum(any(r.get(c) in (None, "") for c in columns) for r in self._rows(piece))

    async def duplicates(self, piece: Slice, key: Sequence[str]) -> int:
        keys = [tuple(r.get(c) for c in key) for r in self._rows(piece)]
        return len({k for k in keys if keys.count(k) > 1})

    async def _begin(self, staging: Staging, label: str) -> None:
        if label in self.labels:
            raise WarehouseError(WarehouseErrorKind.REJECTED, f"标签 {label} 用过了")
        self.labels[label] = LoadState.RUNNING
        if self.gate is not None:
            await self.gate.wait()
        if self.errors.get(staging.table.name):
            self.labels[label] = LoadState.CANCELLED
            raise self.errors[staging.table.name].pop(0)

    async def insert(self, staging: Staging, select: str, label: str) -> None:
        await self._begin(staging, label)
        self.sql[staging.table.name] = select
        make = self.results.get(staging.table.name, lambda _: [])
        self._temp(staging).extend(make(staging.biz_date))
        self.labels[label] = LoadState.FINISHED

    async def copy(self, source: Slice, target: Staging, label: str) -> None:
        await self._begin(target, label)
        column = target.table.date_column
        self._temp(target).extend({**r, column: target.biz_date} for r in self._rows(source))
        self.labels[label] = LoadState.FINISHED

    async def upsert(
        self, table: str, columns: Sequence[str], rows: Sequence[Sequence[object]]
    ) -> None:
        self.small.setdefault(table, {}).update({str(r[0]): tuple(r) for r in rows})

    async def status(self, label: str) -> LoadStatus:
        return LoadStatus(self.labels.get(label, LoadState.UNKNOWN))

    async def kill(self, zone: Zone, label: str) -> None:
        self.killed.append(label)

    async def create_database(self, database: str) -> None:
        self.databases.setdefault(database, [])

    async def drop_database(self, database: str) -> None:
        self.databases.pop(database, None)

    async def replace_views(self, database: str, views: Sequence[ViewSpec]) -> None:
        assert database in self.databases, "先建库，再建视图"
        self.published.append(database)
        self.databases[database] = list(views)

    async def view_rows(
        self, database: str, view: str, columns: Sequence[str]
    ) -> list[tuple[object, ...]]:
        found = next((v for v in self.databases.get(database, ()) if v.name == view), None)
        if found is None:
            return []
        assert [c.name for c in found.columns] == list(columns)
        tree = parse_one(found.select, read="starrocks")
        return [tuple(e.name for e in s.expressions) for s in tree.find_all(exp.Select)]

    async def drop_reader(self, account: str) -> None:
        self.dropped.append(account)

    async def absorb(
        self, table: TableSpec, tenant_uuid: UUID, identity: Mapping[str, str], label: str
    ) -> None:
        if self.labels.get(label) is LoadState.FINISHED:
            return
        self.labels[label] = LoadState.FINISHED
        for (name, _), rows in self.live.items():
            if name == table.name:
                mine = [r for r in rows if r.get("tenant_uuid") == str(tenant_uuid)]
                rows += [{**r, **identity} for r in mine]

    async def delete_tenant_rows(self, table: TableSpec, tenant_uuid: UUID) -> None:
        self.purged.append((table.name, tenant_uuid))
        for (name, part), rows in self.live.items():
            if name == table.name:
                gone = str(tenant_uuid)
                self.live[name, part] = [r for r in rows if r.get("tenant_uuid") != gone]

    def day(self, table: str, day: date, span: Span = Span.DAILY) -> list[Row]:
        return self.live.get((table, "p_all" if span is Span.WHOLE else f"p{day:%Y%m%d}"), [])


@dataclass
class FakePod:
    name: str
    body: dict[str, Any]
    uid: str = field(default_factory=lambda: str(uuid4()))
    phase: str = "Pending"
    log: str = ""


class FakeKube:
    def __init__(self) -> None:
        self.pods: dict[str, FakePod] = {}
        self.secrets: dict[str, dict[str, Any]] = {}
        self.launched: list[dict[str, Any]] = []
        self.run: Callable[[dict[str, Any]], Awaitable[str]] = self._succeed

    @staticmethod
    async def _succeed(config: dict[str, Any]) -> str:
        return "Succeeded"

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer t"
        m = re.fullmatch(
            r"/api/v1/namespaces/atlas-sync/(pods|secrets)(?:/([^/]+))?(/log)?", request.url.path
        )
        assert m, request.url.path
        kind, name, log = m.groups()
        body = json.loads(request.content) if request.content else {}
        if request.method == "POST":
            return await self._create(kind, body)
        if name is None:
            items = [{"metadata": {"name": p}} for p in self.pods]
            return httpx.Response(200, json={"items": items})
        pod = self.pods.get(name)
        if pod is None:
            return httpx.Response(404, json={"message": "not found"})
        if request.method == "DELETE":
            del self.pods[name]
            self.secrets.pop(name, None)
            return httpx.Response(200, json={})
        if log:
            return httpx.Response(200, text=pod.log)
        return httpx.Response(
            200, json={"metadata": {"uid": pod.uid}, "status": {"phase": pod.phase}}
        )

    async def _create(self, kind: str, body: dict[str, Any]) -> httpx.Response:
        name = body["metadata"]["name"]
        store: dict[str, Any] = self.pods if kind == "pods" else self.secrets
        if name in store:
            return httpx.Response(409, json={"message": "already exists"})
        if kind == "pods":
            pod = self.pods[name] = FakePod(name, body)
            return httpx.Response(201, json={"metadata": {"uid": pod.uid}})
        pod = self.pods[name]
        assert body["metadata"]["ownerReferences"][0]["uid"] == pod.uid
        self.secrets[name] = body
        config = json.loads(body["stringData"]["job.json"])
        self.launched.append(config)
        pod.phase = await self.run(config)
        return httpx.Response(201, json={})


class FakeGrants:
    def __init__(self) -> None:
        self.companies: list[Tenant] = []
        self.registered: dict[tuple[UUID, str], tuple[str, str]] = {}
        self.fail: Exception | None = None

    def add(self, tenant_uuid: UUID, *, platform: bool = False, admin: str | None = "boss") -> None:
        self.companies.append(Tenant(tenant_uuid, platform, admin))

    async def tenants(self) -> list[Tenant]:
        if self.fail is not None:
            raise self.fail
        return list(self.companies)

    async def register(self, tenant: Tenant, views: Mapping[str, str]) -> None:
        if self.fail is not None:
            raise self.fail
        if tenant.admin is None:
            raise RuntimeError("没有超级管理员")
        for name, title in views.items():
            self.registered[tenant.tenant_uuid, name] = (title, tenant.admin)

    def of(self, tenant_uuid: UUID) -> set[str]:
        return {view for tenant, view in self.registered if tenant == tenant_uuid}
