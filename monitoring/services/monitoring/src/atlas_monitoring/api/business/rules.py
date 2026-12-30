from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ...business import Business
from ...business.access import Member
from ...business.catalog import Catalog, Found, spoken
from ...business.channels import ChannelView
from ...business.definition import RuleDef, Span, condition_text
from ...business.measuring import Point
from ...business.message import watching
from ...business.model import RuleState, RuleVersion
from ...business.preview import Preview, Reach, Shown
from ...business.rules import RuleView
from ...configs import Level
from ..deps import Limit, Offset, Search
from .deps import PREFIX, CategoryOut, MemberDep, category_of, day_text, figure_of

__all__ = ["ConditionOut", "PointOut", "RuleRoutes", "points"]


class RuleIn(BaseModel):
    definition: RuleDef
    publish: bool = False


class RuleSaveIn(RuleIn):
    revision: Annotated[int, Field(ge=1)]


class RuleRollbackIn(BaseModel):
    version: Annotated[int, Field(ge=1)]
    revision: Annotated[int, Field(ge=1)]


class RulePreviewIn(BaseModel):
    definition: RuleDef
    rule_uuid: UUID | None = None
    chosen: Annotated[str, Field(max_length=200)] = ""
    offset: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=50)] = 6


class ConditionOut(TypedDict):
    level: Level
    text: str


class RuleRow(TypedDict):
    """summary 是盯的什么：指标、时间范围、分组、筛选，一段一段的。"""

    rule_uuid: UUID
    name: str
    state: RuleState
    dirty: bool
    category: CategoryOut
    summary: list[str]
    conditions: list[ConditionOut]
    channels: list[str]
    unreachable: bool
    firing: int
    problem: str | None
    updated_by: str
    updated_at: str


class RulesOut(TypedDict):
    data: list[RuleRow]
    total: int


class RuleOut(TypedDict):
    """definition 是接着改的那一份：有草稿就是草稿，没有就是正在用的。"""

    rule_uuid: UUID
    name: str
    state: RuleState
    dirty: bool
    revision: int
    live_version: int | None
    category: CategoryOut
    definition: RuleDef
    problem: str | None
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


class RuleProblemOut(TypedDict):
    field: str
    message: str


class PointOut(TypedDict):
    day: str
    value: float | None


class ObjectOut(TypedDict):
    key: str
    name: str
    value: str | None
    level: Level | None


class ReachOut(TypedDict):
    """这一档什么时候会达到：this_on 本月、last_on 上月，days 是近 30 天有几天。"""

    this_on: str | None
    last_on: str | None
    days: int


class RisingOut(TypedDict):
    count: int
    objects: list[ObjectOut]
    channels: list[UUID]


class NoteOut(TypedDict):
    level: Level
    title: str
    body: str
    channels: list[UUID]


class GapOut(TypedDict):
    names: list[str]
    count: int
    note: str
    link_text: str
    link: str


class RulePreviewOut(TypedDict):
    """按填的这些算一遍：现在是多少、哪天会达到、发布后马上触发哪些、对方收到什么。"""

    problems: list[RuleProblemOut]
    until: str | None
    late: str | None
    firing: int
    objects: list[ObjectOut]
    count: int
    chosen: ObjectOut | None
    current: list[PointOut]
    previous: list[PointOut]
    reach: list[ReachOut | None]
    rising: RisingOut
    note: NoteOut | None
    gap: GapOut | None


RISING_SHOWN = 5


class RuleRoutes:
    def __init__(self, business: Business) -> None:
        self._b = business
        self.router = APIRouter(prefix=PREFIX, tags=["业务告警"])
        add = self.router.add_api_route
        add("/rules", self.list, methods=["GET"])
        add("/rules", self.create, methods=["POST"], status_code=201)
        add("/rules/preview", self.preview, methods=["POST"])
        add("/rules/{rule_uuid}", self.get, methods=["GET"])
        add("/rules/{rule_uuid}", self.save, methods=["PUT"])
        add("/rules/{rule_uuid}", self.delete, methods=["DELETE"], status_code=204)
        add("/rules/{rule_uuid}/enable", self.enable, methods=["POST"], status_code=204)
        add("/rules/{rule_uuid}/disable", self.disable, methods=["POST"], status_code=204)
        add("/rules/{rule_uuid}/copy", self.copy, methods=["POST"], status_code=201)
        add("/rules/{rule_uuid}/versions", self.versions, methods=["GET"])
        add("/rules/{rule_uuid}/rollback", self.rollback, methods=["POST"], status_code=204)

    async def _catalog(self) -> Catalog:
        return await self._b.catalogs.of((await self._b.sources.require()).provider)

    async def list(
        self,
        who: MemberDep,
        search: Search = "",
        category: Annotated[str, Query(max_length=40)] = "",
        state: RuleState | None = None,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> RulesOut:
        """只列看得到的类别。unreachable 是选的渠道都删了或者停用了，没有人会收到通知。"""
        rows, total = await self._b.rules.page(
            who,
            search=search.strip(),
            category=category,
            state=state,
            offset=offset,
            limit=limit,
        )
        catalog = await self._catalog()
        channels = {c.row.channel_uuid: c for c in await self._b.channels.all()} if rows else {}
        return {"data": [_row(who, x, catalog, channels) for x in rows], "total": total}

    async def get(self, who: MemberDep, rule_uuid: UUID) -> RuleOut:
        """没有这条规则、是别家的、类别没有权限看，都回答不存在。"""
        view = await self._b.rules.get(who, rule_uuid)
        rule = view.rule
        editing = view.draft or view.shown
        return {
            "rule_uuid": rule.rule_uuid,
            "name": rule.name,
            "state": RuleState(rule.state),
            "dirty": view.live is not None and view.draft is not None,
            "revision": rule.revision,
            "live_version": rule.live_version,
            "category": category_of(who, await self._catalog(), rule.category),
            "definition": editing,
            "problem": rule.problem,
            "updated_by": rule.updated_by,
            "updated_at": iso(rule.edited_at),
        }

    async def create(self, who: MemberDep, body: RuleIn) -> RuleSavedOut:
        """publish=true 时直接发布，马上用现有的数算一次。"""
        made = await self._b.rules.create(who, body.definition, publish=body.publish)
        return {"rule_uuid": made}

    async def save(self, who: MemberDep, rule_uuid: UUID, body: RuleSaveIn) -> RuleSavedOut:
        """revision 是打开时读到的；中间被别人改过，回 409 RULE_CHANGED，不覆盖。"""
        saved = await self._b.rules.save(
            who, rule_uuid, body.definition, revision=body.revision, publish=body.publish
        )
        return {"rule_uuid": saved}

    async def delete(self, who: MemberDep, rule_uuid: UUID) -> None:
        """未恢复的告警一起关闭；告警记录留着。"""
        await self._b.rules.delete(who, rule_uuid)

    async def enable(self, who: MemberDep, rule_uuid: UUID) -> None:
        await self._b.rules.switch(who, rule_uuid, on=True)

    async def disable(self, who: MemberDep, rule_uuid: UUID) -> None:
        """未恢复的告警一起关闭，不发恢复通知。"""
        await self._b.rules.switch(who, rule_uuid, on=False)

    async def copy(self, who: MemberDep, rule_uuid: UUID) -> RuleSavedOut:
        return {"rule_uuid": await self._b.rules.copy(who, rule_uuid)}

    async def versions(
        self, who: MemberDep, rule_uuid: UUID, limit: Limit = 20, offset: Offset = 0
    ) -> RuleVersionsOut:
        rows, total = await self._b.rules.versions(who, rule_uuid, offset=offset, limit=limit)
        return {"data": [_version(v) for v in rows], "total": total}

    async def rollback(self, who: MemberDep, rule_uuid: UUID, body: RuleRollbackIn) -> None:
        """按那一版的内容再发布一版。"""
        await self._b.rules.rollback(who, rule_uuid, body.version, revision=body.revision)

    async def preview(self, who: MemberDep, body: RulePreviewIn) -> RulePreviewOut:
        """只用本企业的数。chosen 是看哪个对象的走势，不写就看排在最前的。"""
        found = await self._b.previewer.of(
            who,
            body.definition,
            rule_uuid=body.rule_uuid,
            chosen=body.chosen,
            offset=body.offset,
            limit=body.limit,
        )
        return _preview(body.definition, found)


def points(given: list[Point]) -> list[PointOut]:
    return [{"day": p.day.isoformat(), "value": p.value} for p in given]


def _conditions(d: RuleDef, found: Found) -> list[ConditionOut]:
    return [{"level": x.level, "text": condition_text(x, found.metric)} for x in d.levels]


def _row(
    who: Member, view: RuleView, catalog: Catalog, channels: Mapping[UUID, ChannelView]
) -> RuleRow:
    rule, d = view.rule, view.shown
    found = catalog.find(d.metric)
    held = [channels[c] for level in d.levels for c in level.channels if c in channels]
    return {
        "rule_uuid": rule.rule_uuid,
        "name": rule.name,
        "state": RuleState(rule.state),
        "dirty": view.live is not None and view.draft is not None,
        "category": category_of(who, catalog, rule.category),
        "summary": watching(d, found) if found else [],
        "conditions": _conditions(d, found) if found else [],
        "channels": [*dict.fromkeys(c.row.name for c in held)],
        "unreachable": not any(c.usable for c in held),
        "firing": view.firing,
        "problem": rule.problem,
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


def _reach(given: Reach | None, span: Span) -> ReachOut | None:
    if given is None:
        return None
    monthly = span is Span.MONTH
    return {
        "this_on": day_text(given.this_on if monthly else None),
        "last_on": day_text(given.last_on if monthly else None),
        "days": 0 if monthly else given.days,
    }


def _preview(d: RuleDef, p: Preview) -> RulePreviewOut:
    found = p.found

    def shown(one: Shown) -> ObjectOut:
        reading = one.reading
        value = figure_of(found.metric, reading.value) if found else None
        return {"key": reading.key, "name": reading.name, "value": value, "level": one.level}

    late = p.expected if p.day and p.expected and p.day < p.expected else None
    rising = [Shown(h.reading, h.level.level) for h in p.rising]
    gap = found.metric.gap if found and p.gaps else None
    return {
        "problems": [{"field": x.field, "message": x.message} for x in p.problems],
        "until": day_text(p.day),
        "late": day_text(late),
        "firing": p.firing,
        "objects": [shown(x) for x in p.objects] if d.group else [],
        "count": p.count,
        "chosen": shown(Shown(p.chosen, _level_of(d, p.chosen.value))) if p.chosen else None,
        "current": points(p.series.current) if p.series else [],
        "previous": points(p.series.previous) if p.series else [],
        "reach": [_reach(x, d.span) for x in p.reach],
        "rising": {
            "count": len(rising),
            "objects": [shown(x) for x in rising[:RISING_SHOWN]],
            "channels": [*dict.fromkeys(c for h in p.rising for c in h.level.channels)],
        },
        "note": {
            "level": p.told.level,
            "title": p.told.message.title,
            "body": p.told.message.body,
            "channels": p.told.channels,
        }
        if p.told
        else None,
        "gap": {
            "names": p.gaps,
            "count": p.gap_count,
            "note": spoken(gap.note),
            "link_text": spoken(gap.link_text),
            "link": gap.link,
        }
        if gap
        else None,
    }


def _level_of(d: RuleDef, value: float | None) -> Level | None:
    hit = d.judge(value)
    return hit.level if hit else None
