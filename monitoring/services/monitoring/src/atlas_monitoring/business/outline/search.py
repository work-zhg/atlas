from __future__ import annotations

from typing import NotRequired, TypedDict

from atlas_base import SOURCE_LOCALE, localize

from ...errors import Invalid
from ...i18n import t
from ...notify import ChannelKind
from ..access import Member
from ..catalog import Catalog, Found, spoken
from ..channels import ChannelView
from ..definition import condition_text
from ..freshness import DataState
from ..message import watching
from ..model import RuleState
from ..numbers import Numbers
from ..rules import RuleView
from ..service import Business
from .links import Links
from .names import Names

__all__ = ["FoundOut", "MetricsOut", "OutlineSearch"]

_MOST = 20


class CategoryFoundOut(TypedDict):
    """一类告警：can_edit 是用户能不能建、改、发布这一类的规则，false 是只能看。"""

    name: str
    can_edit: bool


class RuleFoundOut(TypedDict):
    """一条规则。unreachable 为 true 表示选的渠道都用不了，告警了也没有人收到。"""

    name: str
    category: str
    state: RuleState
    unpublished_changes: bool
    watching: list[str]
    conditions: list[str]
    channels: list[str]
    unreachable: bool
    ringing: int
    link: str | None


class ChannelFoundOut(TypedDict):
    """一个通知渠道。kind 是 bot 群机器人、person 发给个人；only_me 是只发给用户本人。"""

    name: str
    kind: ChannelKind
    usable: bool
    only_me: bool


class FoundOut(TypedDict):
    """查找的结果。more 为 true 是规则没列全，换更具体的关键词再找。"""

    categories: list[CategoryFoundOut]
    can_manage_channels: bool
    rules: list[RuleFoundOut]
    channels: list[ChannelFoundOut]
    more: NotRequired[bool]
    alerts_link: str | None
    channels_link: str | None


class MetricFoundOut(TypedDict):
    """一个能盯的数。splits 是能按什么分开看、按什么筛选。"""

    name: str
    category: str
    can_edit: bool
    unit: str
    splits: list[str]


class MetricsOut(TypedDict):
    """能盯哪些数。data_until 是数据截至哪天，late 是到点了还没更新的那一天。

    objects 是写了 metric 和 by 时，那一种分组里有哪几个。
    """

    metrics: list[MetricFoundOut]
    data_until: str | None
    late: NotRequired[str]
    notify_hours: str
    rules: int
    max_rules: int
    max_objects: int
    objects: NotRequired[list[str]]


class OutlineSearch:
    def __init__(self, who: Member, business: Business) -> None:
        self._who = who
        self._b = business
        self._links = Links(business.settings)

    async def search(self, q: str) -> FoundOut:
        source = await self._b.sources.require()
        catalog = await self._b.catalogs.of(source.provider)
        channels = await self._b.channels.all() if self._who.sees or self._who.channels else []
        views, _ = await self._b.rules.page(
            self._who,
            search="",
            category="",
            state=None,
            offset=0,
            limit=self._b.settings.biz_max_rules,
        )
        rows = [self._rule(v, catalog, channels) for v in views]
        words = q.casefold().split()
        hits = [r for r in rows if _matches(r, words)]
        out: FoundOut = {
            "categories": [
                {"name": spoken(c.title), "can_edit": c.key in self._who.manages}
                for c in catalog.categories
                if c.key in self._who.sees
            ],
            "can_manage_channels": self._who.channels,
            "rules": hits[:_MOST],
            "channels": [self._channel(c) for c in channels],
            "alerts_link": self._links.alerts(),
            "channels_link": self._links.channels(),
        }
        if len(hits) > _MOST:
            out["more"] = True
        return out

    def _rule(self, view: RuleView, catalog: Catalog, channels: list[ChannelView]) -> RuleFoundOut:
        rule, d = view.rule, view.shown
        found = catalog.find(d.metric)
        held = [c for c in channels if c.row.channel_uuid in d.channels]
        return {
            "name": rule.name,
            "category": catalog.category_title(rule.category),
            "state": RuleState(rule.state),
            "unpublished_changes": view.live is not None and view.draft is not None,
            "watching": watching(d, found) if found else [],
            "conditions": [condition_text(x, found.metric) for x in d.levels] if found else [],
            "channels": [c.row.name for c in held],
            "unreachable": not any(c.usable for c in held),
            "ringing": view.firing,
            "link": self._links.rule(rule.rule_uuid),
        }

    def _channel(self, view: ChannelView) -> ChannelFoundOut:
        return {
            "name": view.row.name,
            "kind": ChannelKind(view.row.kind),
            "usable": view.usable,
            "only_me": [p["uid"] for p in view.row.people] == [self._who.uid],
        }

    async def metrics(self, metric: str, by: str, q: str) -> MetricsOut:
        source = await self._b.sources.require()
        catalog = await self._b.catalogs.of(source.provider)
        names = Names(self._who, source, catalog, [], self._b.readings)
        settings = self._b.settings
        state = DataState.of(source.data_dates, catalog, self._b.clock())
        out: MetricsOut = {
            "metrics": [self._metric(f, catalog) for f in names.seen],
            "data_until": state.until.isoformat() if state.until else None,
            "notify_hours": settings.notify_hours,
            "rules": await self._b.rules.count(),
            "max_rules": settings.biz_max_rules,
            "max_objects": settings.biz_max_objects,
        }
        if state.late is not None:
            out["late"] = state.late.isoformat()
        if by and not metric:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.byNeedsMetric"))
        if by:
            found = names.metric(metric)
            dimension = names.dimension(found.table, by)
            async with self._b.readings.open(source) as db:
                numbers = Numbers(db, catalog)
                day = await numbers.day(found.table)
                rows = await numbers.choices(found.table, dimension, day, q.strip()) if day else []
            out["objects"] = [p.name for p in rows]
        return out

    def _metric(self, found: Found, catalog: Catalog) -> MetricFoundOut:
        metric = found.metric
        return {
            "name": spoken(metric.title),
            "category": catalog.category_title(metric.category),
            "can_edit": metric.category in self._who.manages,
            "unit": spoken(metric.unit),
            "splits": [spoken(d.title) for d in found.table.dimensions],
        }


def _matches(row: RuleFoundOut, words: list[str]) -> bool:
    parts = [row["name"], row["category"], *row["watching"], *row["channels"]]
    text = " ".join(f"{localize(p, SOURCE_LOCALE)} {localize(p)}" for p in parts).casefold()
    return all(w in text for w in words)
