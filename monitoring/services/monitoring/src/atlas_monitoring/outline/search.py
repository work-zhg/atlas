from __future__ import annotations

from typing import NotRequired, TypedDict

from atlas_base import SOURCE_LOCALE, iso, localize
from atlas_dataviews import SeenView, ViewKind, spoken

from ..access import Member
from ..authoring.builtin import shown_name
from ..authoring.service import RuleFilter, RuleView
from ..notify.channels import ChannelView
from ..notify.model import ChannelKind, channel_title
from ..rules import Engine, RuleState, condition_text
from ..sight import Sight
from ..wiring import Monitoring
from .links import Links
from .names import ChannelNames

__all__ = ["FoundOut", "OutlineSearch", "ViewsFoundOut"]

_MOST = 20


class RuleFoundOut(TypedDict):
    """一条规则。unreachable 为 true 表示选的渠道都用不了，告警了也没有人收到。"""

    name: str
    source: Engine
    builtin: bool
    state: RuleState
    unpublished_changes: bool
    query: str
    conditions: list[str]
    channels: list[str]
    unreachable: bool
    ringing: int
    link: str | None


class ChannelFoundOut(TypedDict):
    """kind 是 bot 群机器人、person 发给个人、mail 邮件；only_me 是只发给用户本人。"""

    name: str
    kind: ChannelKind
    usable: bool
    only_me: bool


class FoundOut(TypedDict):
    """查找的结果。more 为 true 是规则没列全，换更具体的关键词再找。"""

    can_use_metrics: bool
    rules: list[RuleFoundOut]
    channels: list[ChannelFoundOut]
    more: NotRequired[bool]
    alerts_link: str | None
    channels_link: str | None


class ColumnFoundOut(TypedDict):
    name: str
    type: str
    title: str
    unit: str


class ViewFoundOut(TypedDict):
    """readable 为 false 是没有数据权限，不能用在规则里，owners 是找谁授权。

    late 为 true 是到点了数据还没更新；columns 只有按名称看一张视图时才有。
    """

    name: str
    title: str
    about: str
    kind: ViewKind
    readable: bool
    owners: list[str]
    data_until: str | None
    late: bool
    date_column: str
    columns: NotRequired[list[ColumnFoundOut]]


class ViewsFoundOut(TypedDict):
    views: list[ViewFoundOut]
    notify_hours: str
    rules: int
    max_rules: int
    max_objects: int


class OutlineSearch:
    def __init__(self, who: Member, sight: Sight, app: Monitoring, names: ChannelNames) -> None:
        self._who = who
        self._sight = sight
        self._app = app
        self._names = names
        self._links = Links(app.settings)

    async def search(self, q: str) -> FoundOut:
        views, _ = await self._app.rules.page(
            self._sight, RuleFilter(), offset=0, limit=self._app.settings.biz_max_rules + 100
        )
        rows = [self._rule(v) for v in views]
        words = q.casefold().split()
        hits = [r for r in rows if _matches(r, words)]
        out: FoundOut = {
            "can_use_metrics": self._who.platform,
            "rules": hits[:_MOST],
            "channels": [self._channel(c) for c in self._names.channels.values()],
            "alerts_link": self._links.alerts(),
            "channels_link": self._links.channels(),
        }
        if len(hits) > _MOST:
            out["more"] = True
        return out

    def _rule(self, view: RuleView) -> RuleFoundOut:
        rule, d = view.rule, view.shown
        usable = self._names.usable
        return {
            "name": shown_name(rule.builtin_code, rule.name),
            "source": Engine(rule.engine),
            "builtin": rule.builtin_code is not None,
            "state": RuleState(rule.state),
            "unpublished_changes": view.live is not None and view.draft is not None,
            "query": d.query[:1000],
            "conditions": [condition_text(d, c) for c in d.conditions],
            "channels": self._names.names(c for x in d.conditions for c in x.channels),
            "unreachable": not any(usable.get(c) for c in d.channels),
            "ringing": view.firing,
            "link": self._links.rule(rule.rule_uuid),
        }

    def _channel(self, view: ChannelView) -> ChannelFoundOut:
        return {
            "name": channel_title(view.row.name),
            "kind": ChannelKind(view.row.kind),
            "usable": view.usable,
            "only_me": [p["uid"] for p in view.row.people] == [self._who.uid],
        }

    async def views(self, name: str) -> ViewsFoundOut:
        desk, settings = self._app.views, self._app.settings
        if name:
            seen = await desk.get(self._who.asker, await self._view_named(name))
            found = [_view(seen, whole=True)]
        else:
            found = [_view(v, whole=False) for v in await desk.all(self._who.asker)]
        return {
            "views": found,
            "notify_hours": settings.notify_hours,
            "rules": await self._app.rules.count(),
            "max_rules": settings.biz_max_rules,
            "max_objects": settings.biz_max_objects,
        }

    async def _view_named(self, said: str) -> str:
        for seen in await self._app.views.all(self._who.asker):
            if said.strip() in {seen.view.name, *seen.view.title.values()}:
                return seen.view.name
        return said.strip()


def _view(seen: SeenView, *, whole: bool) -> ViewFoundOut:
    view = seen.view
    out: ViewFoundOut = {
        "name": view.name,
        "title": spoken(view.title),
        "about": spoken(view.about),
        "kind": view.kind,
        "readable": seen.readable,
        "owners": seen.owners,
        "data_until": iso(seen.fresh.until) if seen.fresh else None,
        "late": bool(seen.fresh and seen.fresh.late),
        "date_column": view.date_column,
    }
    if whole:
        out["columns"] = [
            {
                "name": c.name,
                "type": c.type.value,
                "title": spoken(c.title),
                "unit": spoken(c.unit),
            }
            for c in view.columns
        ]
    return out


def _matches(row: RuleFoundOut, words: list[str]) -> bool:
    parts = [row["name"], row["query"], *row["conditions"], *row["channels"]]
    text = " ".join(f"{localize(p, SOURCE_LOCALE)} {localize(p)}" for p in parts).casefold()
    return all(w in text for w in words)
