from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

import sqlglot
from atlas_dataviews import (
    PLATFORM_VIEWS,
    TENANT_VIEWS,
    ColumnType,
    DataView,
    Every,
    Limits,
    Rows,
    SqlRefused,
    ViewColumn,
    ViewKind,
)

type _Row = dict[str, Any]

__all__ = ["CALLS", "CLOUD", "NORTH", "PLATFORM", "TENANT_DAY", "UNTIL", "USAGE", "VIEWS", "Lake"]

PLATFORM = UUID(int=0xF0)
NORTH = UUID(int=0xA1)
CLOUD = UUID(int=0xB2)
NAMES = {PLATFORM: "平台企业", NORTH: "北辰制造", CLOUD: "云岭科技"}
UNTIL = datetime(2026, 12, 30, 14, 27)

USAGE, CALLS, TENANT_DAY = "dws_model_usage_day", "dwd_model_call", "dws_tenant_usage_day"

_COLUMNS: Mapping[str, tuple[ColumnType, str, str, str, str]] = {
    "tenant_uuid": (ColumnType.TEXT, "企业编号", "Company ID", "", ""),
    "tenant_name": (ColumnType.TEXT, "企业", "Company", "", ""),
    "biz_date": (ColumnType.DATE, "业务日期", "Date", "", ""),
    "started_at": (ColumnType.TIME, "开始时间", "Started at", "", ""),
    "model": (ColumnType.TEXT, "模型", "Model", "", ""),
    "dept_uuid": (ColumnType.TEXT, "部门编号", "Department ID", "", ""),
    "dept_name": (ColumnType.TEXT, "部门", "Department", "", ""),
    "user_uuid": (ColumnType.TEXT, "人员编号", "Person ID", "", ""),
    "user_name": (ColumnType.TEXT, "姓名", "Name", "", ""),
    "agent_uuid": (ColumnType.TEXT, "智能体编号", "Agent ID", "", ""),
    "agent_name": (ColumnType.TEXT, "智能体", "Agent", "", ""),
    "status": (ColumnType.TEXT, "结果", "Result", "", ""),
    "call_count": (ColumnType.NUMBER, "调用次数", "Calls", "次", "calls"),
    "success_count": (ColumnType.NUMBER, "成功次数", "Successful calls", "次", "calls"),
    "input_tokens": (ColumnType.NUMBER, "输入 token", "Input tokens", "个", "tokens"),
    "output_tokens": (ColumnType.NUMBER, "输出 token", "Output tokens", "个", "tokens"),
    "duration_ms": (ColumnType.NUMBER, "总耗时", "Total duration", "毫秒", "ms"),
    "cost": (ColumnType.NUMBER, "费用", "Cost", "元", "CNY"),
}
_DAY = ("tenant_uuid", "biz_date", "model")
_WHO = ("dept_uuid", "dept_name", "user_uuid", "user_name", "agent_uuid", "agent_name")
_SUMS = ("call_count", "success_count", "input_tokens", "output_tokens", "duration_ms", "cost")


def _view(name: str, kind: ViewKind, title: str, english: str, columns: Sequence[str]) -> DataView:
    return DataView(
        name=name,
        kind=kind,
        title={"zh-CN": title, "en-US": english},
        about={"zh-CN": f"{title}的说明", "en-US": f"About {english}"},
        every=Every.MINUTES,
        date_column="biz_date",
        columns=tuple(
            ViewColumn(
                c,
                _COLUMNS[c][0],
                {"zh-CN": _COLUMNS[c][1], "en-US": _COLUMNS[c][2]},
                {"zh-CN": _COLUMNS[c][3], "en-US": _COLUMNS[c][4]} if _COLUMNS[c][3] else {},
            )
            for c in columns
        ),
    )


VIEWS: Mapping[str, DataView] = {
    v.name: v
    for v in (
        _view(USAGE, ViewKind.TENANT, "模型用量日汇总", "Daily model usage", _DAY + _WHO + _SUMS),
        _view(
            CALLS,
            ViewKind.TENANT,
            "模型调用明细",
            "Model calls",
            ("tenant_uuid", "biz_date", "started_at", "model", *_WHO, "status", *_SUMS),
        ),
        _view(
            TENANT_DAY,
            ViewKind.PLATFORM,
            "各企业用量日汇总",
            "Daily usage by company",
            ("tenant_uuid", "tenant_name", "biz_date", "model", *_SUMS),
        ),
    )
}

_STAFF = {
    NORTH: (("研发部", "顾然", 60), ("研发部", "周也", 30), ("财务部", "林溪", 10)),
    CLOUD: (("产品部", "韩一", 40), ("产品部", "孟二", 5)),
    PLATFORM: (("平台组", "陈默", 7),),
}
_MODELS = ("qwen4-35b", "deepseek-v4")


def _row(tenant: UUID, day: date, i: int, who: tuple[str, str, float], model: str) -> _Row:
    dept, user, cost = who
    return {
        "tenant_uuid": str(tenant),
        "tenant_name": NAMES[tenant],
        "biz_date": day.isoformat(),
        "started_at": f"{day.isoformat()} 09:{i:02d}:00",
        "model": model,
        "dept_uuid": f"{tenant.int:x}-{dept}",
        "dept_name": dept,
        "user_uuid": f"{tenant.int:x}-{user}",
        "user_name": user,
        "agent_uuid": f"{tenant.int:x}-assistant",
        "agent_name": "通用助手",
        "status": "ok",
        "call_count": cost,
        "success_count": cost - i,
        "input_tokens": cost * 1000,
        "output_tokens": cost * 100,
        "duration_ms": cost * 1500,
        "cost": float(cost),
    }


def _rows(days: int) -> list[_Row]:
    return [
        _row(tenant, UNTIL.date() - timedelta(days=back), i, who, _MODELS[(i + back) % 2])
        for back in range(days)
        for tenant, staff in _STAFF.items()
        for i, who in enumerate(staff)
    ]


class Lake:
    def __init__(self, *, days: int = 40, views: Mapping[str, DataView] = VIEWS) -> None:
        self.views = dict(views)
        self.until: dict[str, datetime] = dict.fromkeys(views, UNTIL)
        self.sent: list[str] = []
        self.fails: Exception | None = None
        self.refuses: Exception | None = None
        self._db = sqlite3.connect(":memory:")
        for database in (TENANT_VIEWS, PLATFORM_VIEWS):
            self._db.execute(f"ATTACH ':memory:' AS {database}")
        self._db.create_function("START_OF", 2, _date_trunc)
        self._db.create_function("DATE_FORMAT", 2, lambda d, f: _day(d).strftime(f))
        self.fill(_rows(days))

    def fill(self, rows: Sequence[Mapping[str, Any]]) -> None:
        for view in VIEWS.values():
            table = f"{view.kind.database}.{view.name}"
            self._db.execute(f"DROP TABLE IF EXISTS {table}")
            self._db.execute(f"CREATE TABLE {table} ({', '.join(c.name for c in view.columns)})")
        self._add(rows)

    def _add(self, rows: Sequence[Mapping[str, Any]]) -> None:
        for view in VIEWS.values():
            columns = [c.name for c in view.columns]
            marks = ", ".join("?" * len(columns))
            self._db.executemany(
                f"INSERT INTO {view.kind.database}.{view.name} VALUES ({marks})",
                [[r[c] for c in columns] for r in rows],
            )

    def spend(self, tenant: UUID, day: date, by_dept: Mapping[str, float]) -> None:
        for view in VIEWS.values():
            self._db.execute(
                f"DELETE FROM {view.kind.database}.{view.name} "
                "WHERE tenant_uuid = ? AND biz_date = ?",
                (str(tenant), day.isoformat()),
            )
        self._add(
            [
                _row(tenant, day, i, (dept, f"{dept}的人", cost), _MODELS[0])
                for i, (dept, cost) in enumerate(by_dept.items())
            ]
        )

    def unpriced(self, tenant: UUID, model: str) -> None:
        self._db.execute(
            f"UPDATE {TENANT_VIEWS}.{USAGE} SET cost = 0 WHERE tenant_uuid = ? AND model = ?",
            (str(tenant), model),
        )

    async def rows(self, text: str, limits: Limits) -> Rows:
        if self.fails is not None:
            raise self.fails
        if "view_catalog" in text:
            found = [(v.kind.value, v.name, v.dump()) for v in self.views.values()]
            return Rows([], found)
        if "information_schema" in text:
            return Rows(
                [],
                [(v.kind.database, v.name, c.name) for v in self.views.values() for c in v.columns],
            )
        if "data_freshness" in text:
            return Rows([], [("tenant", n, at, "", 1) for n, at in self.until.items()])
        self.sent.append(text)
        if self.refuses is not None:
            raise self.refuses
        return self.ask(text, limits.rows)

    def ask(self, text: str, limit: int = 10_000) -> Rows:
        plain = sqlglot.transpile(_simple(text), read="starrocks", write="sqlite")[0]
        try:
            cursor = self._db.execute(plain)
            rows = cursor.fetchmany(limit)
        except sqlite3.Error as exc:
            raise SqlRefused(f"{exc}：{plain}") from exc
        names = [d[0] for d in cursor.description]
        return Rows([(n, _type(n, [r[i] for r in rows])) for i, n in enumerate(names)], rows)


def _simple(text: str) -> str:
    text = text.replace("DATE_TRUNC(", "START_OF(")
    text = re.sub(r"CAST\(('[^']*') AS DATE(?:TIME)?\)", r"\1", text)
    text = re.sub(
        r"DATE_SUB\(('[\d-]{10}'), INTERVAL (\d+) DAY\)",
        lambda m: f"'{date.fromisoformat(m[1][1:-1]) - timedelta(days=int(m[2]))}'",
        text,
    )
    return re.sub(
        r"('[\d-]{10}') - INTERVAL (\d+) DAY",
        lambda m: f"'{date.fromisoformat(m[1][1:-1]) - timedelta(days=int(m[2]))}'",
        text,
    )


def _day(value: Any) -> date:
    return date.fromisoformat(str(value)[:10])


def _date_trunc(unit: Any, value: Any) -> str:
    day = _day(value)
    if str(unit).lower() == "month":
        return day.replace(day=1).isoformat()
    if str(unit).lower() == "week":
        return (day - timedelta(days=day.weekday())).isoformat()
    return day.isoformat()


def _type(name: str, values: Sequence[Any]) -> ColumnType:
    known = _COLUMNS.get(name)
    if known is not None and known[0] is not ColumnType.NUMBER:
        return known[0]
    some = [v for v in values if v is not None]
    if some and all(isinstance(v, int | float) for v in some):
        return ColumnType.NUMBER
    return known[0] if known else (ColumnType.TEXT if some else ColumnType.NUMBER)
