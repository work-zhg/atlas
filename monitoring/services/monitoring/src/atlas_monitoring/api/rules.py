from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_dataviews import Cell
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..authoring.builtin import shown_name
from ..authoring.service import Change, RuleFilter, RuleView
from ..authoring.trial import Judged, Trial
from ..notify.channels import ChannelView
from ..notify.model import channel_title
from ..rules import (
    Column,
    Engine,
    Level,
    RuleDef,
    RuleState,
    RuleVersion,
    Table,
    condition_text,
    facts_text,
)
from ..sight import ViewTitles
from ..wiring import Monitoring
from .deps import PREFIX, Limit, MemberDep, Offset, Search, SightDep

__all__ = ["RuleRoutes"]

RISING_SHOWN = 10


class RuleIn(BaseModel):
    engine: Engine
    definition: RuleDef
    publish: bool = False


class RuleSaveIn(RuleIn):
    revision: Annotated[int, Field(ge=1)]


class RuleRevisionIn(BaseModel):
    revision: Annotated[int, Field(ge=1)]


class RuleRollbackIn(RuleRevisionIn):
    version: Annotated[int, Field(ge=1)]


class RuleRunIn(BaseModel):
    engine: Engine
    query: Annotated[str, Field(min_length=1, max_length=20_000)]


class RuleJudgeIn(BaseModel):
    """columns、rows、data_until 是刚才运行的结果，原样带回来，不再查一遍。"""

    engine: Engine
    definition: RuleDef
    columns: Annotated[list[Column], Field(max_length=200)]
    rows: Annotated[list[dict[str, Cell]], Field(max_length=2000)]
    more: bool = False
    data_until: datetime | None = None
    rule_uuid: UUID | None = None


class ConditionOut(TypedDict):
    level: Level
    text: str


class RuleRow(TypedDict):
    """views 是用到的数据视图的名称，监控指标的规则是空的。unreachable 是没有一个渠道收得到。

    trouble 是在用的那一版这次没有算成的原因。
    """

    rule_uuid: UUID
    name: str
    engine: Engine
    builtin: bool
    customized: bool
    default_changed: bool
    state: RuleState
    dirty: bool
    views: list[str]
    conditions: list[ConditionOut]
    channels: list[str]
    unreachable: bool
    firing: int
    trouble: str | None
    updated_by: str
    updated_at: str


class RulesOut(TypedDict):
    """used 是已经建了几条，内置规则不算。"""

    data: list[RuleRow]
    total: int
    used: int


class RuleOut(TypedDict):
    """definition 是接着改的那一份：有草稿就是草稿，没有就是正在用的。"""

    rule_uuid: UUID
    name: str
    engine: Engine
    builtin: bool
    customized: bool
    default_changed: bool
    state: RuleState
    dirty: bool
    revision: int
    live_version: int | None
    definition: RuleDef
    release: str | None
    trouble: str | None
    updated_by: str
    updated_at: str


class RuleSavedOut(TypedDict):
    rule_uuid: UUID


class RuleVersionOut(TypedDict):
    version: int
    changes: str
    author: str
    created_at: str


class RuleVersionsOut(TypedDict):
    data: list[RuleVersionOut]
    total: int


class RuleRunOut(TypedDict):
    """executed 是实际执行的语句，没有用到企业视图时是 null。

    unpriced 是有调用、费用却是 0 的模型，还没有设单价。
    """

    columns: list[Column]
    rows: list[dict[str, Cell]]
    more: bool
    ms: int
    data_until: str | None
    executed: str | None
    unpriced: list[str]


class RuleProblemOut(TypedDict):
    field: str
    message: str


class RisingOut(TypedDict):
    object: str
    value: str
    level: Level


class RuleRisingOut(TypedDict):
    """发布以后马上会触发的，已经在触发的不算。"""

    count: int
    data: list[RisingOut]
    channels: list[str]


class RuleNoteOut(TypedDict):
    """第一条通知的样子。现在没有达到条件的，写一个对象当例子。"""

    title: str
    body: str
    channels: list[str]


class RuleJudgeOut(TypedDict):
    """levels 和 rows 一一对应，null 是没有达到任何条件；conditions 是每个条件读出来是什么。"""

    problems: list[RuleProblemOut]
    conditions: list[str]
    levels: list[Level | None]
    rising: RuleRisingOut
    note: RuleNoteOut | None


class RuleRoutes:
    def __init__(self, app: Monitoring) -> None:
        self._app = app
        self.router = APIRouter(prefix=PREFIX, tags=["告警规则"])
        add = self.router.add_api_route
        add("/rules", self.list, methods=["GET"])
        add("/rules", self.create, methods=["POST"], status_code=201)
        add("/rules/run", self.run, methods=["POST"])
        add("/rules/judge", self.judge, methods=["POST"])
        add("/rules/{rule_uuid}", self.get, methods=["GET"])
        add("/rules/{rule_uuid}", self.save, methods=["PUT"])
        add("/rules/{rule_uuid}", self.delete, methods=["DELETE"], status_code=204)
        add("/rules/{rule_uuid}/enable", self.enable, methods=["POST"], status_code=204)
        add("/rules/{rule_uuid}/disable", self.disable, methods=["POST"], status_code=204)
        add("/rules/{rule_uuid}/copy", self.copy, methods=["POST"], status_code=201)
        add("/rules/{rule_uuid}/versions", self.versions, methods=["GET"])
        add("/rules/{rule_uuid}/rollback", self.rollback, methods=["POST"], status_code=204)
        add("/rules/{rule_uuid}/restore", self.restore, methods=["POST"], status_code=204)

    async def list(
        self,
        who: MemberDep,
        sight: SightDep,
        search: Search = "",
        engine: Engine | None = None,
        state: RuleState | None = None,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> RulesOut:
        """用到的视图有一张没有权限，这条规则就不列；监控指标的规则只列给平台告警配置。"""
        wanted = RuleFilter(search.strip(), engine, state)
        views, total = await self._app.rules.page(sight, wanted, offset=offset, limit=limit)
        channels = {c.row.channel_uuid: c for c in await self._app.channels.all()}
        titles = await self._app.sights.titles()
        return {
            "data": [_row(v, channels, titles) for v in views],
            "total": total,
            "used": await self._app.rules.count(),
        }

    async def get(self, who: MemberDep, sight: SightDep, rule_uuid: UUID) -> RuleOut:
        """没有这条规则、是别家的、用到的视图没有权限，都回答不存在。"""
        view = await self._app.rules.get(sight, rule_uuid)
        rule = view.rule
        engine = Engine(rule.engine)
        latest = await self._app.releases.latest([rule_uuid]) if engine is Engine.PROMQL else {}
        release = latest.get(rule_uuid)
        return {
            "rule_uuid": rule.rule_uuid,
            "name": shown_name(rule.builtin_code, rule.name),
            "engine": engine,
            "builtin": rule.builtin_code is not None,
            "customized": view.customized,
            "default_changed": view.default_changed,
            "state": RuleState(rule.state),
            "dirty": view.live is not None and view.draft is not None,
            "revision": rule.revision,
            "live_version": rule.live_version,
            "definition": view.draft or view.shown,
            "release": release.status if release else None,
            "trouble": _trouble(view) or (release.why if release and release.why else None),
            "updated_by": rule.updated_by,
            "updated_at": iso(rule.edited_at),
        }

    async def create(self, who: MemberDep, sight: SightDep, body: RuleIn) -> RuleSavedOut:
        """publish=true 时直接发布：SQL 的马上用现有的数算一遍，PromQL 的写给 Prometheus。"""
        change = Change(body.definition, publish=body.publish, engine=body.engine)
        return {"rule_uuid": await self._app.rules.save(who, sight, None, change)}

    async def save(
        self, who: MemberDep, sight: SightDep, rule_uuid: UUID, body: RuleSaveIn
    ) -> RuleSavedOut:
        """revision 是打开时读到的；中间被别人改过，回 409 RULE_CHANGED，不覆盖。"""
        change = Change(body.definition, body.revision, body.publish, engine=body.engine)
        return {"rule_uuid": await self._app.rules.save(who, sight, rule_uuid, change)}

    async def delete(self, who: MemberDep, sight: SightDep, rule_uuid: UUID) -> None:
        """未恢复的告警一起关闭；告警记录留着。内置规则不能删。"""
        await self._app.rules.delete(who, sight, rule_uuid)

    async def enable(self, who: MemberDep, sight: SightDep, rule_uuid: UUID) -> None:
        await self._app.rules.switch(who, sight, rule_uuid, on=True)

    async def disable(self, who: MemberDep, sight: SightDep, rule_uuid: UUID) -> None:
        """未恢复的告警一起关闭，不发恢复通知。"""
        await self._app.rules.switch(who, sight, rule_uuid, on=False)

    async def copy(self, who: MemberDep, sight: SightDep, rule_uuid: UUID) -> RuleSavedOut:
        return {"rule_uuid": await self._app.rules.copy(who, sight, rule_uuid)}

    async def versions(
        self,
        who: MemberDep,
        sight: SightDep,
        rule_uuid: UUID,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> RuleVersionsOut:
        rows, total = await self._app.rules.versions(sight, rule_uuid, offset=offset, limit=limit)
        return {"data": [_version(v) for v in rows], "total": total}

    async def rollback(
        self, who: MemberDep, sight: SightDep, rule_uuid: UUID, body: RuleRollbackIn
    ) -> None:
        """按那一版的内容再发布一版。"""
        await self._app.rules.rollback(who, sight, rule_uuid, body.version, revision=body.revision)

    async def restore(
        self, who: MemberDep, sight: SightDep, rule_uuid: UUID, body: RuleRevisionIn
    ) -> None:
        """内置规则恢复成当前版本的默认设置，马上生效。"""
        await self._app.rules.restore(who, sight, rule_uuid, revision=body.revision)

    async def run(self, who: MemberDep, body: RuleRunIn) -> RuleRunOut:
        """运行一次，最多回 200 行。SQL 只看得到本企业的行，PromQL 只给平台告警配置。"""
        return self._ran(await self._app.trials.run(who, body.engine, body.query))

    def _ran(self, found: Trial) -> RuleRunOut:
        table = found.table
        tenant = any(v.kind.value == "tenant" for v in table.views)
        return {
            "columns": [*table.columns],
            "rows": [*table.rows],
            "more": table.more,
            "ms": table.ms,
            "data_until": iso(self._app.data.aware(table.until)) if table.until else None,
            "executed": table.sent if tenant else None,
            "unpriced": found.unpriced,
        }

    async def judge(self, who: MemberDep, sight: SightDep, body: RuleJudgeIn) -> RuleJudgeOut:
        """按写好的条件看这份结果：哪几行达到，发布以后会通知谁、消息长什么样。不查数据。"""
        if body.rule_uuid is not None:
            await self._app.rules.get(sight, body.rule_uuid)
        table = Table(body.columns, body.rows, body.more, until=body.data_until)
        d = table.fitted(body.definition)
        judged = await self._app.trials.judge(body.engine, d, table, body.rule_uuid)
        names = {c.row.channel_uuid: c for c in await self._app.channels.all()}
        return _judged(d, judged, names)


def _trouble(view: RuleView) -> str | None:
    return view.rule.problem or view.waiting


def _row(view: RuleView, channels: Mapping[UUID, ChannelView], titles: ViewTitles) -> RuleRow:
    rule, d = view.rule, view.shown
    held = [channels[c] for x in d.conditions for c in x.channels if c in channels]
    return {
        "rule_uuid": rule.rule_uuid,
        "name": shown_name(rule.builtin_code, rule.name),
        "engine": Engine(rule.engine),
        "builtin": rule.builtin_code is not None,
        "customized": view.customized,
        "default_changed": view.default_changed,
        "state": RuleState(rule.state),
        "dirty": view.live is not None and view.draft is not None,
        "views": titles.of(rule.views),
        "conditions": [{"level": c.level, "text": condition_text(d, c)} for c in d.conditions],
        "channels": [*dict.fromkeys(channel_title(c.row.name) for c in held)],
        "unreachable": not any(c.usable for c in held),
        "firing": view.firing,
        "trouble": _trouble(view),
        "updated_by": rule.updated_by,
        "updated_at": iso(rule.edited_at),
    }


def _version(row: RuleVersion) -> RuleVersionOut:
    return {
        "version": row.version,
        "changes": row.changes,
        "author": row.author,
        "created_at": iso(row.created_at),
    }


def _judged(d: RuleDef, found: Judged, channels: Mapping[UUID, ChannelView]) -> RuleJudgeOut:
    return {
        "problems": [{"field": p.field, "message": p.message} for p in found.problems],
        "conditions": found.conditions,
        "levels": found.levels,
        "rising": {
            "count": len(found.rising),
            "data": [
                {
                    "object": r.name,
                    "value": facts_text(d, r.row),
                    "level": d.conditions[d.top(r.hits)].level,
                }
                for r in found.rising[:RISING_SHOWN]
            ],
            "channels": _names(found.channels, channels),
        },
        "note": {
            "title": found.note.words.title,
            "body": found.note.words.body,
            "channels": _names(found.note.channels, channels),
        }
        if found.note
        else None,
    }


def _names(uuids: Iterable[UUID], channels: Mapping[UUID, ChannelView]) -> list[str]:
    return [channel_title(channels[c].row.name) for c in uuids if c in channels]
