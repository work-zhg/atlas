"""/ops/v1/monitoring/configs：告警配置。

看   列表 · 一条（正在用的和草稿） · 每一版 · 基础告警（只读）
做   存草稿 · 试运行 · 发布 · 回滚 · 停用、启用 · 删除

★ 试运行会查到所有企业的数，和改配置要一样的权限（运营中心的 owner_only）。
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..configs import Config, ConfigState, ConfigVersion, Definition, Level, Value, condition_text
from ..metrics import Cell, Metric, Row, Source
from ..release import Release, ReleaseAction, ReleaseStatus
from ..rules import ExpressionError, ValueName, parse, to_text
from ..wiring import Monitoring
from .deps import PREFIX, Limit, Offset, Operator, Search, verified

__all__ = ["ConfigureRoutes"]

WEEK = timedelta(days=7)


class PreviewIn(BaseModel):
    definition: Definition
    #: 用过去 7 天的数重算一遍；只有 PromQL 算得出来
    backtest: bool = False


class ToVersionIn(BaseModel):
    version: Annotated[int, Field(ge=1)]


class CheckIn(BaseModel):
    expression: Annotated[str, Field(max_length=2000)]
    values: Annotated[list[Value], Field(max_length=10)]


class CheckOut(TypedDict):
    """条件翻成的中文；写错了 text 是空的，error 说错在哪。"""

    text: str
    error: str | None


class ReleaseOut(TypedDict):
    action: ReleaseAction
    status: ReleaseStatus
    author: str
    #: 为什么放回了上一版
    reason: str | None
    started_at: str
    finished_at: str | None


class CollectOut(TypedDict):
    """SQL 最近跑得怎么样；PromQL 没有。"""

    last_run_at: str | None
    ok_at: str | None
    data_at: str | None
    elapsed_ms: int | None
    failures: int
    error: str | None
    series: int


class ConfigRow(TypedDict):
    config_uuid: UUID
    name: str
    state: ConfigState
    #: 改了还没发布
    dirty: bool
    source: Source
    dimensions: list[str]
    values: list[str]
    #: 每条规则翻成的中文
    rules: list[str]
    channels: list[str]
    #: 现在有几个对象在触发、近 7 天触发过几次
    firing: int
    week: int
    collect: CollectOut | None
    release: ReleaseOut | None


class ConfigsOut(TypedDict):
    data: list[ConfigRow]
    total: int
    #: 全部 SQL 指标现在占多少条时间序列、最多多少
    series: int
    max_series: int
    #: 有没有分析库；没有就只能写 PromQL
    sql_open: bool


class AlertConfigOut(TypedDict):
    config_uuid: UUID
    name: str
    state: ConfigState
    live_version: int | None
    live: Definition | None
    draft: Definition | None
    updated_by: str
    updated_at: str
    collect: CollectOut | None
    release: ReleaseOut | None
    sql_open: bool


class ConfigCreatedOut(TypedDict):
    config_uuid: UUID


class VersionOut(TypedDict):
    version: int
    summary: str
    author: str
    created_at: str
    definition: Definition


class VersionsOut(TypedDict):
    data: list[VersionOut]
    total: int


class ProblemOut(TypedDict):
    field: str
    message: str


class PreviewColumn(TypedDict):
    name: str
    numeric: bool


class PreviewRule(TypedDict):
    rule_id: str
    text: str
    error: str | None
    firing: list[int]
    past_week: int | None


class PreviewRoute(TypedDict):
    channel_uuid: UUID | None
    level: Level
    objects: int
    title: str
    body: str


class PreviewOut(TypedDict):
    columns: list[PreviewColumn]
    #: 最多给 200 行；total_rows 是一共几行
    rows: list[dict[str, Cell]]
    total_rows: int
    elapsed_ms: int
    data_at: str | None
    problems: list[ProblemOut]
    rules: list[PreviewRule]
    routes: list[PreviewRoute]
    series: int
    series_of_others: int
    max_series: int


class BaseRuleOut(TypedDict):
    name: str
    level: str
    summary: str
    query: str
    hold_seconds: int
    firing: bool
    week: int


class BaseRulesOut(TypedDict):
    data: list[BaseRuleOut]
    total: int


#: 页面上一次最多看这么多行
PREVIEW_ROWS = 200


class ConfigureRoutes:
    def __init__(self, monitoring: Monitoring) -> None:
        self._m = monitoring
        self.router = APIRouter(prefix=PREFIX, dependencies=[verified])
        add = self.router.add_api_route
        add("/configs", self.list, methods=["GET"])
        add("/configs/{config_uuid}", self.get, methods=["GET"])
        add("/configs/{config_uuid}", self.delete, methods=["DELETE"], status_code=204)
        add("/configs/{config_uuid}/versions", self.versions, methods=["GET"])
        add("/base-rules", self.base_rules, methods=["GET"])
        add("/preview", self.preview, methods=["POST"])
        add("/check", self.check, methods=["POST"])
        add("/configs", self.create, methods=["POST"])
        add("/configs/{config_uuid}", self.save, methods=["PUT"], status_code=204)
        add("/configs/{config_uuid}/draft", self.discard, methods=["DELETE"], status_code=204)
        add("/configs/{config_uuid}/publish", self.publish, methods=["POST"])
        add("/configs/{config_uuid}/rollback", self.rollback, methods=["POST"])
        add("/configs/{config_uuid}/enable", self.enable, methods=["POST"])
        add("/configs/{config_uuid}/disable", self.disable, methods=["POST"])

    # ───────────────────────────── 看

    async def list(self, search: Search = "", limit: Limit = 20, offset: Offset = 0) -> ConfigsOut:
        m = self._m
        configs, total = await m.configs.page(search=search.strip(), offset=offset, limit=limit)
        uuids = [c.config_uuid for c in configs]
        live = await m.configs.live(uuids)
        metrics = await m.metrics.of(uuids)
        releases = await m.releases.latest(uuids)
        weekly, _ = await m.alerts.counts(m.clock() - WEEK)
        firing = {g.config_uuid: len(g.alerts) for g in await m.alerts.groups()}
        names = {c.channel_uuid: c.name for c in await m.channels.all()}
        data: list[ConfigRow] = []
        for config in configs:
            uuid = config.config_uuid
            definition = live.get(uuid) or config.draft_definition
            if definition is None:
                continue  # 没发布过的一定有草稿
            channels = [names.get(r.channel_uuid, "") for r in definition.routes if r.channel_uuid]
            data.append(
                {
                    "config_uuid": uuid,
                    "name": config.name,
                    "state": ConfigState(config.state),
                    "dirty": config.draft is not None,
                    "source": definition.source,
                    "dimensions": [d.title for d in definition.dimensions],
                    "values": [v.title for v in definition.values],
                    "rules": _conditions(definition),
                    "channels": [*dict.fromkeys(c for c in channels if c)],
                    "firing": firing.get(uuid, 0),
                    "week": weekly.get(uuid, 0),
                    "collect": _collect(metrics.get(uuid)),
                    "release": _release_or_none(releases.get(uuid)),
                }
            )
        return {
            "data": data,
            "total": total,
            "series": await m.metrics.series_of_others(None),
            "max_series": m.settings.max_series,
            "sql_open": m.settings.sql_open,
        }

    async def get(self, config_uuid: UUID) -> AlertConfigOut:
        m = self._m
        config: Config = await m.configs.get(config_uuid)
        return {
            "config_uuid": config.config_uuid,
            "name": config.name,
            "state": ConfigState(config.state),
            "live_version": config.live_version,
            "live": (await m.configs.live([config_uuid])).get(config_uuid),
            "draft": config.draft_definition,
            "updated_by": config.updated_by,
            "updated_at": iso(config.updated_at),
            "collect": _collect((await m.metrics.of([config_uuid])).get(config_uuid)),
            "release": _release_or_none((await m.releases.latest([config_uuid])).get(config_uuid)),
            "sql_open": m.settings.sql_open,
        }

    async def versions(
        self, config_uuid: UUID, limit: Limit = 20, offset: Offset = 0
    ) -> VersionsOut:
        rows, total = await self._m.configs.versions(config_uuid, offset=offset, limit=limit)
        return {"data": [_version(v) for v in rows], "total": total}

    async def base_rules(self) -> BaseRulesOut:
        """平台自己坏没坏的那些：在代码仓库里、随部署更新，这里问 Prometheus 正在算哪几条。"""
        _, weekly = await self._m.alerts.counts(self._m.clock() - WEEK)
        data: list[BaseRuleOut] = []
        for group in await self._m.prometheus.rule_groups():
            for rule in group.rules:
                labels = rule.get("labels") or {}
                if rule.get("type") != "alerting" or labels.get("origin") == "business":
                    continue
                data.append(
                    {
                        "name": rule["name"],
                        "level": str(labels.get("severity", "")),
                        "summary": str((rule.get("annotations") or {}).get("summary", "")),
                        "query": rule["query"],
                        "hold_seconds": int(rule.get("duration", 0)),
                        "firing": rule.get("state") == "firing",
                        "week": weekly.get(rule["name"], 0),
                    }
                )
        return {"data": data, "total": len(data)}

    # ───────────────────────────── 试

    async def check(self, body: CheckIn) -> CheckOut:
        names = {v.column: ValueName(v.title, v.unit) for v in body.values}
        try:
            return {"text": to_text(parse(body.expression, names), names), "error": None}
        except ExpressionError as exc:
            return {"text": "", "error": str(exc)}

    async def preview(self, body: PreviewIn) -> PreviewOut:
        m = self._m
        found = await m.configs.preview(
            body.definition, await m.channels.ids(), backtest=body.backtest
        )
        result = found.result
        return {
            "columns": [{"name": c.name, "numeric": c.numeric} for c in result.columns],
            "rows": [_printable(r) for r in result.rows[:PREVIEW_ROWS]],
            "total_rows": len(result.rows),
            "elapsed_ms": result.elapsed_ms,
            "data_at": iso(result.data_at) if result.data_at else None,
            "problems": [{"field": p.field, "message": p.message} for p in found.problems],
            "rules": [
                {
                    "rule_id": r.rule_id,
                    "text": r.text,
                    "error": r.error,
                    "firing": r.firing,
                    "past_week": r.past_week,
                }
                for r in found.rules
            ],
            "routes": [
                {
                    "channel_uuid": r.channel_uuid,
                    "level": r.level,
                    "objects": r.objects,
                    "title": r.message.title,
                    "body": r.message.body,
                }
                for r in found.routes
            ],
            "series": found.series,
            "series_of_others": found.series_of_others,
            "max_series": m.settings.max_series,
        }

    # ───────────────────────────── 改

    async def create(self, body: Definition, who: Operator) -> ConfigCreatedOut:
        return {"config_uuid": (await self._m.configs.create(body, who)).config_uuid}

    async def save(self, config_uuid: UUID, body: Definition, who: Operator) -> None:
        await self._m.configs.save(config_uuid, body, who)

    async def discard(self, config_uuid: UUID, who: Operator) -> None:
        await self._m.configs.discard(config_uuid, who)

    async def delete(self, config_uuid: UUID) -> None:
        await self._m.configs.delete(config_uuid)

    async def publish(self, config_uuid: UUID, who: Operator) -> ReleaseOut:
        channels = await self._m.channels.ids()
        return _release(await self._m.releases.publish(config_uuid, channels, who))

    async def rollback(self, config_uuid: UUID, body: ToVersionIn, who: Operator) -> ReleaseOut:
        channels = await self._m.channels.ids()
        return _release(await self._m.releases.rollback(config_uuid, body.version, channels, who))

    async def enable(self, config_uuid: UUID, who: Operator) -> ReleaseOut:
        channels = await self._m.channels.ids()
        return _release(await self._m.releases.enable(config_uuid, channels, who))

    async def disable(self, config_uuid: UUID, who: Operator) -> ReleaseOut:
        return _release(await self._m.releases.disable(config_uuid, who))


# ───────────────────────────── 拼响应


def _printable(row: Row) -> dict[str, Cell]:
    """PromQL 会算出无穷大、NaN，JSON 里写不了。"""
    return {
        k: str(v) if isinstance(v, float) and not math.isfinite(v) else v for k, v in row.items()
    }


def _conditions(definition: Definition) -> list[str]:
    out = []
    for rule in definition.rules:
        try:
            out.append(condition_text(definition, rule))
        except ExpressionError:  # 草稿还没写对
            out.append(rule.expression or "（还没填）")
    return out


def _collect(metric: Metric | None) -> CollectOut | None:
    if metric is None:
        return None
    return {
        "last_run_at": iso(metric.last_run_at) if metric.last_run_at else None,
        "ok_at": iso(metric.ok_at) if metric.ok_at else None,
        "data_at": iso(metric.data_at) if metric.data_at else None,
        "elapsed_ms": metric.elapsed_ms,
        "failures": metric.failures,
        "error": metric.error,
        "series": metric.series,
    }


def _release(release: Release) -> ReleaseOut:
    return {
        "action": ReleaseAction(release.action),
        "status": ReleaseStatus(release.status),
        "author": release.author,
        "reason": release.reason,
        "started_at": iso(release.created_at),
        "finished_at": iso(release.finished_at) if release.finished_at else None,
    }


def _release_or_none(release: Release | None) -> ReleaseOut | None:
    return _release(release) if release else None


def _version(row: ConfigVersion) -> VersionOut:
    return {
        "version": row.version,
        "summary": row.summary,
        "author": row.author,
        "created_at": iso(row.created_at),
        "definition": row.read(),
    }
